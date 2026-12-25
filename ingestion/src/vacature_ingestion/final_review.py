"""Validate the specialist's evidence handoff before the existing engine ranks.

This module never performs semantic assessment or invents score anchors. The
owning vacature-search workflow supplies a private, explicitly selected review
file after reading the employer and CandidateEvidence sources. Feed content can
never supply this handoff. Digests bind it to today's exact policy, evidence,
role and inspected page; changed or missing proof returns to review.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

from vacature_engine.simple import (
    CORE_FIT_ANCHORS, EVIDENCE_FIT_ANCHORS, WORKSTYLE_FIT_ANCHORS,
    VacancyPolicy, eligibility,
)
from vacature_engine.current_search_policy import assessment_fields, revised_policy, remote_general_policy
from .official_page import (
    verified_source_account, verified_direct_page, _DirectEmployerPage,
    exact_official_role_page, official_role_facts, _visible_direct_role,
)
from .requirement_match import has_positive_requirement_claim, valid_library_cv_source
from .adapters.serpapi_google import _safe_candidate_url
from .official_review import _ValidatedRankingInput, geography_signal

REVIEW_DIMENSIONS = frozenset({
    "skills", "experience", "languages", "projects", "responsibilities", "workstyle",
})
_SOURCES = {"canonical_cv", "library_cv", "github", "user_confirmed", "library_portfolio_master"}
_ROLE_FIELDS = (
    "canonical_url", "source_id", "source_instance", "source_job_id", "title",
    "employer", "description", "location", "remote", "published_at", "apply_url",
    "listing_language", "workplace_type", "valid_through", "source_metadata",
)
_PAGE_FIELDS = (
    "status", "job_http_status", "apply_http_status", "page_language", "application_language",
    "application_page_language", "application_form_detected", "structured",
    "visible_text", "application_visible_text",
)


def proof_digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")).hexdigest()


def assessment_context(row: dict[str, Any], page: dict[str, Any],
                       config: dict[str, str], evidence: list[dict[str, str]]) -> dict[str, str]:
    """Stable inputs for a private handoff; no claims or evidence IDs exported."""
    page_fields = {k: page.get(k) for k in _PAGE_FIELDS}
    if isinstance(page, _DirectEmployerPage):
        page_fields.update({k: page.get(k) for k in (
            "direct_binding", "direct_checked_on", "careers_html_sha256",
            "job_html_sha256", "direct_requirement_text", "direct_visible_facts",
        )})
    return {
        "policy_sha256": proof_digest(config),
        "candidate_evidence_sha256": proof_digest(sorted(evidence, key=proof_digest)),
        "observation_sha256": proof_digest({k: row.get(k) for k in _ROLE_FIELDS}),
        # Nonces and hidden anti-CSRF tokens may change on every legitimate
        # fetch. Bind semantic page evidence, not unrelated HTML bytes.
        "official_page_sha256": proof_digest(page_fields),
    }


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _public_url(value: Any) -> bool:
    return _safe_candidate_url(value) is not None


def _evidence_date(raw_date: Any) -> date:
    if not isinstance(raw_date, str):
        raise ValueError("Missing evidence date")
    raw_date = raw_date.strip()
    if len(raw_date) == 10:
        return date.fromisoformat(raw_date)
    if len(raw_date) > 10 and raw_date[10] in {"T", " "}:
        return datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()
    raise ValueError("Invalid evidence date")


def _source_check_current(ref: dict[str, Any], live: dict[str, str], today: date) -> bool:
    """Reuse an unchanged active user confirmation; mutable sources still need a current check."""
    checked_on = ref.get("source_checked_on")
    if checked_on == today.isoformat():
        return True
    if (live.get("source_type") != "user_confirmed"
            or not isinstance(checked_on, str) or len(checked_on) != 10):
        return False
    try:
        return _evidence_date(live.get("verified_at")) <= date.fromisoformat(checked_on) <= today
    except (ValueError, TypeError):
        return False


def _verified_evidence(rows: list[dict[str, str]], today: date,
                       config: dict[str, str]) -> dict[str, dict[str, str]]:
    index: dict[str, dict[str, str]] = {}
    duplicate_ids: set[str] = set()
    seen_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        identity = row.get("evidence_id", "")
        if not isinstance(identity, str) or not identity:
            continue
        if identity in seen_ids:
            duplicate_ids.add(identity)
        seen_ids.add(identity)
        try:
            verified = _evidence_date(row.get("verified_at"))
        except (ValueError, TypeError):
            continue
        if (str(row.get("active", "")).casefold() != "true"
                or not isinstance(row.get("source_type"), str) or row.get("source_type") not in _SOURCES
                or str(row.get("confidence", "")).casefold() not in {"high", "medium"}
                or not identity or verified > today
                or not _text(row.get("source_ref")) or not _text(row.get("source_locator"))
                or not valid_library_cv_source(row)
                # A canonical CV claim must match the live configured ID;
                # a stale 404 pointer never establishes provenance.
                or (row.get("source_type") == "canonical_cv"
                    and row.get("source_ref") != config.get("canonical_cv_file_id"))
                or not has_positive_requirement_claim(row.get("claim"))):
            continue
        index[identity] = row
    for identity in duplicate_ids:
        index.pop(identity, None)
    return index


# An employer's ATS can label a customer deployment role "Remote" while
# requiring substantial in-person travel. This is negative-only evidence.
_SUBSTANTIAL_TRAVEL = re.compile(
    r"\b(?:travelling|traveling|travel)\b[^\n.!?]{0,120}?\b(?P<minimum>\d{1,3})"
    r"\s*(?:[-–—]\s*\d{1,3})?\s*%",
    re.IGNORECASE,
)


def _has_substantial_required_travel(page: dict[str, Any]) -> bool:
    visible = page.get("visible_text")
    if not isinstance(visible, str):
        return False
    for match in _SUBSTANTIAL_TRAVEL.finditer(visible[:25_000]):
        clause = match.group(0).casefold()
        # Upper limits and discounts/reimbursements are NOT mandatory
        # work-travel percentages. A false positive would hide remote roles.
        if "up to" in clause or re.search(
            r"\b(?:optional|costs?|expenses?|reimburs\w*|discounts?|"
            r"subsid\w*|allowances?|benefits?)\b", clause,
        ):
            continue
        if int(match.group("minimum")) >= 20:
            return True
    return False


# Conservative contradiction gate. Employer-visible, exact-role text that
# explicitly limits candidate residence to a non-NL region outranks a generic
# Remote flag or stale positive JobPosting location metadata. Foreign offices,
# clients, benefits and audience mentions are NOT residence requirements.
_FOREIGN_RESIDENCY_REGION = (
    r"(?:north\s+america|united\s+states|u\.s\.a?\.?|usa|canada|"
    r"australia|india|brazil|mexico|philippines|south\s+africa|"
    r"germany|deutschland|france|frankrijk|spain|spanje|italy|italia|"
    r"poland|polen|portugal|austria|belgium|belgie|sweden|denmark|"
    r"norway|finland|ireland|united\s+kingdom|uk|switzerland|"
    r"czechia|croatia|hungary|romania|greece|bulgaria|slovakia|"
    r"slovenia|estonia|latvia|lithuania|luxembourg|malta|iceland)"
)
_EXCLUSIVE_FOREIGN_RESIDENCY = re.compile(
    r"\b(?:only|exclusively)\s+"
    r"(?:consider(?:ing)?|accept(?:ing)?|hir(?:e|ing)|recruit(?:ing)?)\s+"
    r"(?:[\w'-]+\s+){0,4}?"
    r"(?:candidates?|applicants?|people|employees?)\s+"
    r"(?:[\w'-]+\s+){0,4}?"
    r"(?:based|located|residing|living)\s+"
    r"(?:in\s+)?(?:the\s+)?"
    + _FOREIGN_RESIDENCY_REGION + r"\b",
    re.IGNORECASE,
)
_REQUIRED_FOREIGN_RESIDENCY = re.compile(
    r"\b(?:applicants?|candidates?|employees?)\s+must\s+"
    r"(?:currently\s+)?(?:be\s+)?"
    r"(?:based|located|residing|living)\s+"
    r"(?:in\s+)?(?:the\s+)?"
    + _FOREIGN_RESIDENCY_REGION + r"\b",
    re.IGNORECASE,
)


# A broad EU/Europe location tag is not proof of NL hiring if the *visible,
# exact official role* explicitly requires living in one foreign country.
# A workplace/office or customer mention is not a residency requirement.
_ONLY_FOREIGN_RESIDENCY = re.compile(
    r"\b(?:only|exclusively)\s+(?:candidates?|applicants?|employees?|people)\s+"
    r"(?:based|located|residing|living)\s+(?:in\s+)?(?:the\s+)?"
    + _FOREIGN_RESIDENCY_REGION + r"\b",
    re.IGNORECASE,
)
_MUST_RESIDE_FOREIGN = re.compile(
    r"\b(?:candidates?|applicants?|employees?)\s+must\s+"
    r"(?:currently\s+)?reside\s+in\s+(?:the\s+)?"
    + _FOREIGN_RESIDENCY_REGION + r"\b",
    re.IGNORECASE,
)
_OFFICIAL_NL_APPLICANT_EXCLUSION = re.compile(
    r"\b(?:no\s+(?:applicants?|candidates?|applications?)\s+(?:from|in)|"
    r"(?:we\s+)?(?:do\s+not|don't)\s+(?:accept|hire)\s+"
    r"(?:applicants?|candidates?|applications?)\s+(?:from|in)|"
    r"not\s+(?:hiring|accepting)\s+(?:(?:applicants?|candidates?)\s+)?(?:from|in)|"
    r"not\s+available\s+to\s+(?:candidates?|applicants?)\s+in|"
    r"except|excluding)\s+(?:the\s+)?(?:netherlands|nederland|nl)\b",
    re.IGNORECASE,
)


def _has_exclusive_non_nl_residency(page: dict[str, Any]) -> bool:
    visible = page.get("visible_text")
    return isinstance(visible, str) and any(
        pattern.search(visible[:25_000]) is not None
        for pattern in (_EXCLUSIVE_FOREIGN_RESIDENCY,
                        _REQUIRED_FOREIGN_RESIDENCY,
                        _ONLY_FOREIGN_RESIDENCY,
                        _MUST_RESIDE_FOREIGN)
    )


def _has_explicit_nl_applicant_exclusion(page: dict[str, Any]) -> bool:
    visible = page.get("visible_text")
    return (isinstance(visible, str) and
            _OFFICIAL_NL_APPLICANT_EXCLUSION.search(visible[:25_000]) is not None)


# Recognize explicit publication labels conservatively. Do not use a feed
# timestamp, page-modification date, or a generic search-index date as proof.
_PUBLICATION_LABEL = re.compile(
    r"\b(?:original(?:ly)?\s+(?:posted|published)(?:\s+on)?|date\s+posted|"
    r"posted\s+on|publication\s+date|published\s+on|"
    r"oorspronkelijk\s+gepubliceerd(?:\s+op)?|publicatiedatum|"
    r"gepubliceerd\s+op|geplaatst\s+op)\s*[:\-]?\s*", re.I,
)


def _structured_publication_fact(fact: Any, page: dict[str, Any], visible: str) -> bool:
    """Reuse the exact role's normalized original JobPosting date, not a board hint.

    The specialist must inspect the complete official role for any repost or
    conflicting date and affirm that the visible original date is consistent
    or not displayed. Recognizable visible labels must agree with the ISO
    date; ambiguous formats require the existing literal visible proof route.
    """
    if (not isinstance(fact, dict)
            or fact.get("source") != "official_jobposting_datePosted"
            or fact.get("visible_date_review") != "consistent_or_not_displayed"
            or fact.get("quote") not in (None, "")
            or page.get("status") != "matching_first_party_jobposting"
            or page.get("job_http_status") != 200
            or not visible):
        return False
    info = official_role_facts(page)
    posted = info.get("date_posted")
    if (info.get("is_job_posting") is not True
            or info.get("date_posted_valid") is not True
            or not isinstance(posted, str)
            or fact.get("value") != posted):
        return False
    try:
        if date.fromisoformat(posted).isoformat() != posted:
            return False
    except ValueError:
        return False
    for label in _PUBLICATION_LABEL.finditer(visible):
        # A contradictory or non-ISO explicit visible date is not silently
        # ignored. The specialist must use the literal evidence route.
        match = re.match(r"\d{4}-\d{2}-\d{2}(?!\d)", visible[label.end():])
        if match is None or match.group() != posted:
            return False
    return True


def automated_ranking_blockers(candidate: dict[str, Any], page: dict[str, Any],
                              policy: VacancyPolicy, today: date) -> list[str]:
    """Non-overridable machine checks plus the specialist-owned proof gates."""
    missing: list[str] = []
    checks = candidate.get("official_checks") or {}
    direct = (policy.high_income_required and isinstance(page, _DirectEmployerPage)
              and checks.get("official_role") == "confirmed_current_public_direct")
    if checks.get("official_role") != "confirmed_current_public_ats" and not direct:
        missing.append("official_employer_and_exact_role")
    if not exact_official_role_page(page):
        missing.append("matching_visible_first_party_job_page")
    info = official_role_facts(page)
    if _visible_direct_role(page) and info.get("open_status_conflict") is not False:
        missing.append("unambiguous_visible_open_remote_role")
    posted = info.get("date_posted")
    try:
        parsed_date = date.fromisoformat(posted) if isinstance(posted, str) else None
    except ValueError:
        parsed_date = None
    if not policy.v6 and (info.get("date_posted_valid") is not True or parsed_date is None):
        missing.append("original_publication_date")
    elif not policy.v6:
        age = (today - parsed_date).days
        if age < 0 or policy.max_posting_age_days > 0 and age > policy.max_posting_age_days:
            missing.append("valid_original_publication_date")
    if info.get("expired_by_valid_through") is True:
        missing.append("unexpired_official_role")
    if checks.get("remote") != "confirmed" or info.get("remote_signal") is not True:
        missing.append("fully_remote_from_first_party")
    if (exact_official_role_page(page)
            and _has_substantial_required_travel(page)):
        missing.append("substantial_required_travel")
    locations = info.get("applicant_locations")
    if policy.remote_general:
        # The new policy accepts fully remote roles regardless of country.
        # Preserve the exact structured applicant-country list (including an
        # empty list meaning "not stated") for Andrew; do not turn it into a gate.
        if not isinstance(locations, list) or not all(isinstance(x, str) for x in locations):
            missing.append("applicant_restriction_data_invalid")
    else:
        if (exact_official_role_page(page)
                and _has_exclusive_non_nl_residency(page)):
            missing.append("exclusive_non_nl_residence_on_official_page")
        if (exact_official_role_page(page)
                and _has_explicit_nl_applicant_exclusion(page)):
            missing.append("explicit_nl_applicant_exclusion_on_official_page")
        if (checks.get("netherlands") != "allowed" or not isinstance(locations, list)
                or not all(isinstance(x, str) for x in locations)
                or geography_signal(", ".join(locations)) != "allowed"):
            missing.append("netherlands_executable_from_employer")
    if page.get("apply_http_status") != 200 or page.get("application_form_detected") is not True:
        missing.append("verified_application_form_at_exact_route")
    if policy.allowed_listing_languages is not None:
        if not policy.v6 and page.get("page_language") not in policy.allowed_listing_languages:
            missing.append("verified_listing_language")
        if page.get("application_language") not in policy.allowed_listing_languages:
            missing.append("employer_authorized_application_language")
        missing.append("employer_required_work_languages")
    coverage = candidate.get("technical_requirement_review") or {}
    if (coverage.get("status") != "mapped_skills_have_evidence"
            or coverage.get("explicit_technical_requirements", 0) < 1):
        missing.append("complete_candidate_requirement_evidence")
    missing.append("verified_core_duties_and_score_anchors")
    return missing



def _verified_first_party_salary(
    page: dict[str, Any], minimum_eur_monthly: float,
) -> tuple[str, dict[str, float]]:
    """Strict optional shortlist gate. Use only the exact employer JobPosting.

    No guessing salary from a listing snippet, USD -> EUR exchange rate,
    a contractor headline, unproven weekly hours or a missing currency/unit.
    Annual EUR is converted by twelve *only* when the official unit is YEAR.
    A below-floor part-time or unclassified role remains pending until an
    independent, hours-aware review; it must not be auto-discarded or ranked.
    """
    info = page.get("structured")
    if (page.get("status") != "matching_first_party_jobposting"
            or not isinstance(info, dict) or info.get("base_salary_present") is not True
            or str(info.get("base_salary_currency") or "").upper() != "EUR"):
        return "verified_salary_unknown", {}
    unit = str(info.get("base_salary_unit") or "").strip().upper()
    if unit in {"MONTH", "MONTHLY"}:
        divisor = 1.0
    elif unit in {"YEAR", "YEARLY", "ANNUAL", "ANNUALLY"}:
        divisor = 12.0
    else:
        return "verified_salary_unit_or_currency_unknown", {}
    observed: dict[str, float] = {}
    for source, target in (
        ("base_salary_value", "salary_monthly_eur"),
        ("base_salary_min_value", "salary_min_monthly_eur"),
        ("base_salary_max_value", "salary_max_monthly_eur"),
    ):
        value = info.get(source)
        if value is None:
            continue
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value <= 0):
            return "verified_salary_invalid", {}
        observed[target] = float(value) / divisor
    exact = observed.get("salary_monthly_eur")
    low = observed.get("salary_min_monthly_eur")
    high = observed.get("salary_max_monthly_eur")
    if (exact is not None and (low is not None or high is not None)
            or low is not None and high is not None and low > high):
        return "verified_salary_invalid", {}
    if exact is None and low is None and high is None:
        return "verified_salary_unknown", {}
    if exact is not None and exact >= minimum_eur_monthly:
        return "verified", observed
    if low is not None and low >= minimum_eur_monthly:
        return "verified", observed
    # An official salary range spanning the floor is not a promise that the
    # candidate can obtain its higher end.
    if high is None and exact is None:
        return "salary_range_lower_bound_too_low_or_unknown", {}
    if exact is not None and exact < minimum_eur_monthly:
        below = True
    elif high is not None and high < minimum_eur_monthly:
        below = True
    else:
        below = False
    if not below:
        return "salary_range_spans_minimum_or_unknown", {}
    types = info.get("employment_types")
    if not isinstance(types, list) or {
        str(item).strip().upper() for item in types
    } != {"FULL_TIME"}:
        return "salary_below_floor_hours_not_comparable", {}
    return "verified_salary_below_minimum", {}


def validate_assessment(
    row: dict[str, Any], candidate: dict[str, Any], page: dict[str, Any],
    assessment: Any, *, config: dict[str, str], evidence: list[dict[str, str]],
    policy: VacancyPolicy, today: date, missing: list[str], active_ids: set[str],
    source_rows=(),
) -> dict[str, Any]:
    """Return pending/ineligible/verified; only verified has engine_input.

    Requirements and score rationales are private. Public output contains
    requirement counts, source URLs and proof digests only. Absence of candidate
    evidence cannot establish a negative requirement outcome either.
    """
    pending = list(dict.fromkeys([*missing, *automated_ranking_blockers(candidate, page, policy, today)]))
    result: dict[str, Any] = {"status": "pending", "missing": pending, "engine_input": None}
    if not isinstance(assessment, dict):
        pending.append("specialist_evidence_assessment")
        return result
    if (type(assessment.get("schema_version")) is not int or assessment.get("schema_version") != 1
            or assessment.get("reviewer") != "vacature-search"
            or assessment.get("reviewed_on") != today.isoformat()
            or assessment.get("canonical_url") != row.get("canonical_url")):
        pending.append("current_exact_role_assessment")
        return result
    context = assessment_context(row, page, config, evidence)
    if any(assessment.get(k) != v for k, v in context.items()):
        pending.append("assessment_inputs_changed")
        return result
    direct = policy.high_income_required and verified_direct_page(
        row, page, source_rows=source_rows, today=today,
    )
    if isinstance(page, _DirectEmployerPage) and not direct:
        pending.append("register_approved_direct_employer_identity")
        return result
    if not direct and verified_source_account(row, active_ids=active_ids) is None:
        pending.append("register_approved_official_ats_identity")
        return result

    # An independent employer/ATS ownership read remains the specialist's job.
    # An ATS tenant name, search result or JobPosting script cannot attest to it.
    employer = assessment.get("employer_verification")
    if (not isinstance(employer, dict) or employer.get("status") != "verified"
            or employer.get("checked_on") != today.isoformat()
            or not _public_url(employer.get("employer_url"))
            or employer.get("official_role_url") != row.get("canonical_url")
            or not _text(employer.get("ownership_evidence"))
            or (direct and employer["employer_url"] != page["direct_binding"]["employer_url"])
            or (not direct and urlsplit(employer["employer_url"]).hostname
                == urlsplit(row["canonical_url"]).hostname)):
        pending.append("independent_employer_and_ats_ownership_evidence")
        return result

    visible = _text(page.get("visible_text"))
    application_visible = _text(page.get("application_visible_text"))
    facts = assessment.get("facts")
    if not isinstance(facts, dict):
        pending.append("visible_employer_facts")
        return result
    required_fact_keys = ["fully_remote", "original_publication", "application_language", "required_languages"]
    if policy.v6:
        required_fact_keys.remove("original_publication")
    if not policy.remote_general:
        required_fact_keys.insert(1, "netherlands_execution")
    else:
        required_fact_keys.append("applicant_restrictions")
    for key in required_fact_keys:
        fact = facts.get(key)
        if key == "original_publication" and isinstance(fact, dict) and fact.get("source") is not None:
            if not _structured_publication_fact(fact, page, visible):
                pending.append("visible_employer_fact:" + key)
            continue
        allowed_text = visible + " " + application_visible if key == "application_language" else visible
        if (not isinstance(fact, dict) or len(_text(fact.get("quote"))) < 5
                or _text(fact.get("quote")) not in allowed_text):
            pending.append("visible_employer_fact:" + key)
    if any(p.startswith("visible_employer_fact:") for p in pending):
        return result
    info = official_role_facts(page)
    if _visible_direct_role(page):
        visible_fact_pairs = [("fully_remote", "remote_quote")]
        if not policy.v6:
            visible_fact_pairs.append(("original_publication", "date_quote"))
        if not policy.remote_general:
            visible_fact_pairs.insert(1, ("netherlands_execution", "nl_quote"))
        for key, quote_key in visible_fact_pairs:
            if not info.get(quote_key) or _text(facts[key].get("quote")) != info[quote_key]:
                pending.append("explicit_visible_role_fact:" + key)
        if any(p.startswith("explicit_visible_role_fact:") for p in pending):
            return result
    if facts["fully_remote"].get("value") is not True:
        pending.append("employer_fully_remote_confirmation")
        return result
    if policy.remote_general:
        applicant_fact = facts.get("applicant_restrictions")
        applicant_restrictions = applicant_fact.get("value") if isinstance(applicant_fact, dict) else None
        official_restrictions = info.get("applicant_locations")
        if (not isinstance(applicant_restrictions, list)
                or not all(isinstance(x, str) for x in applicant_restrictions)
                or applicant_restrictions != (official_restrictions or [])):
            pending.append("exact_applicant_restrictions_not_reconciled")
            return result
    elif facts["netherlands_execution"].get("value") is not True:
        pending.append("employer_remote_and_netherlands_confirmation")
        return result
    if not policy.v6 and facts["original_publication"].get("value") != info.get("date_posted"):
        pending.append("consistent_original_publication_date")
        return result
    application_language = facts["application_language"].get("value")
    languages = facts["required_languages"].get("value")
    if (not isinstance(languages, list) or not all(isinstance(x, str) for x in languages)
            or len(set(languages)) != len(languages)
            or not isinstance(application_language, str)
            or application_language not in (policy.allowed_listing_languages or set())
            or set(languages) - (policy.allowed_listing_languages or set())):
        pending.append("allowed_employer_languages")
        return result

    if (assessment.get("requirements_complete") is not True
            or not isinstance(assessment.get("reviewed_dimensions"), list)
            or not all(isinstance(x, str) for x in assessment["reviewed_dimensions"])
            or set(assessment["reviewed_dimensions"]) != REVIEW_DIMENSIONS):
        pending.append("all_requirement_dimensions_reviewed")
        return result
    requirements = assessment.get("requirements")
    if not isinstance(requirements, list) or not 1 <= len(requirements) <= 100:
        pending.append("complete_requirement_matrix")
        return result
    evidence_index = _verified_evidence(evidence, today, config)
    requirement_index: dict[str, dict[str, Any]] = {}
    languages_reviewed: set[str] = set()
    negative: list[str] = []
    public_description = visible if direct else visible + " " + _text(row.get("description"))
    for req in requirements:
        if (not isinstance(req, dict) or not isinstance(req.get("id"), str)
                or not req["id"] or req["id"] in requirement_index
                or not isinstance(req.get("kind"), str) or req.get("kind") not in REVIEW_DIMENSIONS
                or type(req.get("mandatory")) is not bool
                or not isinstance(req.get("outcome"), str)
                or req.get("outcome") not in {"met", "not_met", "unknown"}
                or len(_text(req.get("quote"))) < 5
                or _text(req["quote"]) not in public_description):
            pending.append("valid_requirement_matrix")
            continue
        requirement_index[req["id"]] = req
        refs = req.get("candidate_evidence", [])
        supported = isinstance(refs, list) and bool(refs)
        for ref in refs if isinstance(refs, list) else []:
            live = (evidence_index.get(ref["evidence_id"])
                    if isinstance(ref, dict) and isinstance(ref.get("evidence_id"), str) else None)
            if (live is None or ref.get("claim_sha256") != proof_digest(live["claim"])
                    or ref.get("source_ref") != live["source_ref"]
                    or ref.get("source_status") != "verified"
                    or not _source_check_current(ref, live, today)):
                supported = False
        if req["outcome"] != "unknown" and (not supported or not _text(req.get("rationale"))):
            if req["mandatory"]:
                pending.append("verified_candidate_requirement_evidence")
            else:
                # Optional evidence is an upside only. An unsupported assertion
                # cannot exclude a role or contribute points to a fit anchor.
                requirement_index[req["id"]] = {**req, "outcome": "unknown"}
        if req["mandatory"]:
            if req["outcome"] == "unknown":
                pending.append("mandatory_requirement_unknown")
            elif req["outcome"] == "not_met" and supported:
                negative.append(req["id"])
        if req["kind"] == "languages" and req["mandatory"] and req["outcome"] == "met":
            if isinstance(req.get("language"), str):
                languages_reviewed.add(req["language"])
    if set(languages) != languages_reviewed:
        pending.append("candidate_required_language_evidence")

    anchors = assessment.get("anchors")
    values: dict[str, float] = {}
    for key, allowed, dimensions in (
        ("core_fit", CORE_FIT_ANCHORS, {"skills", "responsibilities"}),
        ("evidence_fit", EVIDENCE_FIT_ANCHORS, {"skills", "projects", "experience"}),
        ("workstyle_fit", WORKSTYLE_FIT_ANCHORS, {"workstyle", "responsibilities"}),
    ):
        anchor = anchors.get(key) if isinstance(anchors, dict) else None
        if key == "workstyle_fit" and anchor is None:
            values[key] = 0.0
            continue
        if not isinstance(anchor, dict):
            pending.append("verified_anchor:" + key)
            continue
        value, refs = anchor.get("value"), anchor.get("requirement_ids")
        if key == "workstyle_fit" and type(value) in (int, float) and value == 0 and refs == []:
            values[key] = 0.0
            continue
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or value not in allowed or not _text(anchor.get("rationale"))
                or not isinstance(refs, list) or not refs
                or any(not isinstance(r, str) or r not in requirement_index for r in refs)):
            pending.append("verified_anchor:" + key)
            continue
        if (any(requirement_index[r]["outcome"] != "met" for r in refs)
                or not any(requirement_index[r]["kind"] in dimensions for r in refs)):
            pending.append("verified_anchor:" + key)
            continue
        values[key] = value

    # Remove only specialist-owned blockers after their entire handoff passes.
    owned = {"employer_authorized_application_language", "employer_required_work_languages",
             "complete_candidate_requirement_evidence", "verified_core_duties_and_score_anchors"}
    unresolved = list(dict.fromkeys(p for p in pending if p not in owned))
    result["missing"] = unresolved
    if unresolved:
        return result
    if negative:
        result.update(status="ineligible", reasons=["verified_mandatory_requirement_mismatch"])
        return result
    families = assessment.get("role_families")
    if (not isinstance(families, list) or not families
            or any(not isinstance(x, str) for x in families)
            or not set(families).issubset(set(candidate.get("role_family_hints") or []))):
        result["missing"] = ["verified_material_role_family"]
        return result
    # The user's live Config owns the stricter presentation requirement.
    # Keep backward-compatible scoring for other workflows unless opted in.
    salary_fields: dict[str, Any] = {}
    if policy.high_income_required:
        if _visible_direct_role(page):
            proof = assessment.get("search_policy_evidence")
            proof = proof if isinstance(proof, dict) else {}
            pay = proof.get("salary_evidence")
            pay = pay if isinstance(pay, dict) else {}
            if (_text(proof.get("hiring_market_quote")) != info.get("nl_quote")
                    or (not policy.v6 and (info.get("base_salary_present") is not True
                    or _text(proof.get("salary_quote")) != info.get("salary_quote")
                    or (pay.get("period") == "hour" and (
                        not info.get("guaranteed_hours_quote")
                        or _text(proof.get("guaranteed_hours_quote")) != info["guaranteed_hours_quote"]
                        or pay.get("guaranteed_hours_per_week") != info.get("guaranteed_hours")))))):
                result["missing"] = ["explicit_visible_contract_salary_or_hiring_evidence"]
                return result
        salary_fields, errors = assessment_fields(
            assessment.get("search_policy_evidence"), visible=visible,
            employer_url=employer["employer_url"], role_url=row["canonical_url"],
            structured=info, today=today, floor=policy.min_monthly_salary_eur,
            revised=revised_policy(config),
            remote_general=remote_general_policy(config),
            conditional_salary_exception=policy.conditional_salary_exception,
            require_gross_salary=policy.strict_v2, v6=policy.v6,
        )
        if errors:
            result["missing"] = errors
            return result
    elif not revised_policy(config) and config.get("vacancy_require_verified_salary_for_final", "").strip().upper() == "TRUE":
        salary_status, salary_fields = _verified_first_party_salary(
            page, policy.min_monthly_salary_eur,
        )
        if salary_status == "verified_salary_below_minimum":
            result.update(status="ineligible", missing=[], reasons=[salary_status])
            return result
        if salary_status != "verified":
            result["missing"] = [salary_status]
            return result
    normalized = {
        "title": row["title"], "employer": row["employer"],
        "canonical_url": row["canonical_url"], "posted_date": info.get("date_posted"),
        "fully_remote": True, "geography_compatible": True,
        "employment_type": info.get("employment_types"), "role_families": families,
        "central_hard_mismatch": False, "listing_language": page.get("page_language"),
        "low_wage_targeted_offshore": (salary_fields.get("low_wage_targeted_offshore") if salary_fields else None),
        "clearly_too_low_wage": (assessment.get("search_policy_evidence") or {}).get("clearly_too_low_wage") is True,
        "application_language": application_language, "required_languages": languages,
        "authenticity": "verified", "role_open": True,
        "mandatory_requirements_verified": True, **values,
        # Strictly first-party EUR salary only when the live policy opts in;
        # otherwise preserve the existing optional-salary ranking contract.
        **(salary_fields if salary_fields else {"salary_monthly_eur": None}),
        "verification": {"assessment_sha256": proof_digest(assessment), **context,
                         "reviewed_on": today.isoformat(), "requirements": len(requirements),
                         "mandatory_requirements": sum(r["mandatory"] for r in requirements),
                         "employer_url": employer["employer_url"]},
    }
    gate = eligibility(normalized, today=today, policy=policy)
    if not gate["pass"]:
        result.update(status="ineligible", reasons=gate["reasons"])
        return result
    # Only the complete private specialist gate can create a ranking handoff.
    # The dict subtype remains JSON-serializable for existing test/report callers.
    result.update(status="verified", missing=[], engine_input=_ValidatedRankingInput(normalized))
    return result
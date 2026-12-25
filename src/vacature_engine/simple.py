from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
import math
import re
from typing import Any

from .current_search_policy import (
    current_scope, current_role_errors, revised_policy, remote_general_policy,
    conditional_salary_exception_policy, strict_v2_policy, v4_policy, v6_policy,
)
from .observations import normalize_canonical_url

CORE_FIT_ANCHORS = {0.0, 25.0, 40.0, 50.0}
EVIDENCE_FIT_ANCHORS = {0.0, 10.0, 18.0, 25.0}
WORKSTYLE_FIT_ANCHORS = {0.0, 5.0, 10.0, 15.0}
LOGIC_VERSION = "2026-10-02-hybrid-web-focus-v14"
SUPPORTED_TARGET_ROLE_FAMILIES = frozenset({"wordpress_ecosystem", "ai_workflow_automation", "web_design_development"})
DEFAULT_TARGET_ROLE_FAMILIES = frozenset({"wordpress_ecosystem"})

_LANGUAGE_ALIASES = {
    "dutch": "nl",
    "nederlands": "nl",
    "nl": "nl",
    "english": "en",
    "engels": "en",
    "en": "en",
}


@dataclass(frozen=True, slots=True)
class VacancyPolicy:
    min_monthly_salary_eur: float
    max_posting_age_days: int
    max_output_roles: int
    min_output_score: float
    min_core_fit: float
    min_evidence_fit: float
    allowed_listing_languages: frozenset[str] | None = None
    target_role_families: frozenset[str] = DEFAULT_TARGET_ROLE_FAMILIES
    high_income_required: bool = False
    revised_review_policy: bool = False
    conditional_salary_exception: bool = False
    remote_general: bool = False
    strict_v2: bool = False
    v4: bool = False
    v6: bool = False


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    return None


def _policy_number(config: Mapping[str, Any], key: str, *, integer: bool = False) -> float | int:
    if key not in config:
        raise ValueError(f"policy missing required Config key: {key}")
    value = config[key]
    if isinstance(value, bool) or value is None:
        raise ValueError(f"policy key {key} must be numeric")
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError as exc:
            raise ValueError(f"policy key {key} must be numeric") from exc
    elif isinstance(value, (int, float)):
        number = float(value)
    else:
        raise ValueError(f"policy key {key} must be numeric")
    if not math.isfinite(number):
        raise ValueError(f"policy key {key} must be finite")
    if integer:
        if not number.is_integer():
            raise ValueError(f"policy key {key} must be an integer")
        return int(number)
    return number


def _normalize_language(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower().replace("_", "-")
    if not normalized:
        return None
    normalized = _LANGUAGE_ALIASES.get(normalized, normalized)
    if normalized.startswith("nl-"):
        return "nl"
    if normalized.startswith("en-"):
        return "en"
    return normalized


def _normalize_role_family(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    return normalized or None


def _policy_languages(config: Mapping[str, Any], key: str) -> frozenset[str]:
    value = config[key]
    if isinstance(value, str):
        raw_items = value.split(",")
    elif isinstance(value, (list, tuple, set, frozenset)):
        raw_items = list(value)
    else:
        raise ValueError(f"policy key {key} must be CSV text or a language list")
    languages: set[str] = set()
    for item in raw_items:
        normalized = _normalize_language(item)
        if normalized is None or len(normalized) != 2 or not normalized.isalpha():
            raise ValueError(f"policy key {key} contains an invalid language")
        languages.add(normalized)
    if not languages:
        raise ValueError(f"policy key {key} must contain at least one language")
    return frozenset(languages)


def _policy_role_families(config: Mapping[str, Any], key: str) -> frozenset[str]:
    value = config[key]
    if isinstance(value, str):
        raw_items = value.split(",")
    elif isinstance(value, (list, tuple, set, frozenset)):
        raw_items = list(value)
    else:
        raise ValueError(f"policy key {key} must be CSV text or a role-family list")
    role_families: set[str] = set()
    for item in raw_items:
        normalized = _normalize_role_family(item)
        if normalized is None:
            raise ValueError(f"policy key {key} contains an invalid role family")
        role_families.add(normalized)
    if not role_families:
        raise ValueError(f"policy key {key} must contain at least one role family")
    unknown = role_families - SUPPORTED_TARGET_ROLE_FAMILIES
    if unknown:
        raise ValueError(f"policy key {key} contains unsupported role families: {sorted(unknown)}")
    return frozenset(role_families)


def policy_from_config(config: Mapping[str, Any]) -> VacancyPolicy:
    if "allowed_listing_languages" not in config:
        raise ValueError("policy missing required Config key: allowed_listing_languages")
    target_role_families = (
        _policy_role_families(config, "target_role_families")
        if "target_role_families" in config
        else DEFAULT_TARGET_ROLE_FAMILIES
    )
    policy = VacancyPolicy(
        min_monthly_salary_eur=float(_policy_number(config, "min_monthly_salary_eur")),
        max_posting_age_days=int(_policy_number(config, "max_posting_age_days", integer=True)),
        max_output_roles=int(_policy_number(config, "max_output_roles", integer=True)),
        min_output_score=float(_policy_number(config, "min_output_score")),
        min_core_fit=float(_policy_number(config, "min_core_fit")),
        min_evidence_fit=float(_policy_number(config, "min_evidence_fit")),
        allowed_listing_languages=_policy_languages(config, "allowed_listing_languages"),
        target_role_families=target_role_families,
        high_income_required=current_scope(config),
        revised_review_policy=revised_policy(config),
        conditional_salary_exception=conditional_salary_exception_policy(config),
        remote_general=remote_general_policy(config),
        strict_v2=strict_v2_policy(config),
        v4=v4_policy(config),
        v6=v6_policy(config),
    )
    if policy.v6 and not policy.high_income_required:
        raise ValueError("V6 requires exact geography policy")
    if policy.high_income_required:
        if ((policy.v6 and (policy.min_monthly_salary_eur != 0 or policy.max_posting_age_days != 0 or policy.max_output_roles != 5))
                or (v4_policy(config) and (policy.min_monthly_salary_eur != 2500 or policy.max_posting_age_days != 14 or policy.max_output_roles != 5))
                or (not policy.v6 and not v4_policy(config) and not revised_policy(config) and (policy.min_monthly_salary_eur < 3000 or not 1 <= policy.max_posting_age_days <= 14))
                or (revised_policy(config) and (policy.min_monthly_salary_eur != 0 or policy.max_posting_age_days != 28))
                or policy.max_output_roles < 5):
            raise ValueError("Current policy age/salary revision and five roles mismatch")
        if (policy.target_role_families != DEFAULT_TARGET_ROLE_FAMILIES
                or not policy.allowed_listing_languages
                or not policy.allowed_listing_languages <= {"nl", "en"}):
            raise ValueError("Current policy requires WordPress roles and Dutch or English")
    if policy.min_monthly_salary_eur < 0:
        raise ValueError("min_monthly_salary_eur must be >= 0")
    if policy.max_posting_age_days < 0:
        raise ValueError("max_posting_age_days must be >= 0")
    if policy.max_output_roles < 1:
        raise ValueError("max_output_roles must be >= 1")
    if not 0 <= policy.min_output_score <= 100:
        raise ValueError("min_output_score must be between 0 and 100")
    if not 0 <= policy.min_core_fit <= 50:
        raise ValueError("min_core_fit must be between 0 and 50")
    if not 0 <= policy.min_evidence_fit <= 25:
        raise ValueError("min_evidence_fit must be between 0 and 25")
    return policy


def _coerce_policy(policy: VacancyPolicy | Mapping[str, Any]) -> VacancyPolicy:
    if isinstance(policy, VacancyPolicy):
        return policy
    if isinstance(policy, Mapping):
        return policy_from_config(policy)
    raise TypeError("policy must be VacancyPolicy or a Config mapping")


def _posted_date(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    raw = value.strip()
    # datetime.fromisoformat normalizes offset minutes such as +02:99.
    # Reject invalid ISO timezone fields before parsing employer evidence.
    offset = re.search(r"[+-]([0-9]{2}):([0-9]{2})$", raw)
    if offset and (int(offset.group(1)) > 23 or int(offset.group(2)) > 59):
        return None
    try:
        if len(raw) == 10:
            return date.fromisoformat(raw)
        if raw[10] not in {"T", " "}:
            return None
        return datetime.fromisoformat(raw).date()
    except (ValueError, OverflowError):
        return None


def _salary_status(vacancy: Mapping[str, Any], minimum: float) -> tuple[bool, str | None]:
    exact_raw = vacancy.get("salary_monthly_eur")
    minimum_raw = vacancy.get("salary_min_monthly_eur")
    maximum_raw = vacancy.get("salary_max_monthly_eur")
    exact_present = exact_raw is not None
    range_present = minimum_raw is not None or maximum_raw is not None
    if exact_present and range_present:
        return False, "salary_invalid"
    if exact_present:
        exact = _number(exact_raw)
        if exact is None or exact < 0:
            return False, "salary_invalid"
        return True, "salary_below_preference" if exact < minimum else None
    if range_present:
        low = _number(minimum_raw) if minimum_raw is not None else None
        high = _number(maximum_raw) if maximum_raw is not None else None
        if minimum_raw is not None and (low is None or low < 0):
            return False, "salary_invalid"
        if maximum_raw is not None and (high is None or high < 0):
            return False, "salary_invalid"
        if low is not None and high is not None and low > high:
            return False, "salary_invalid"
        if high is not None and high < minimum:
            return True, "salary_below_preference"
        return True, None
    return False, "salary_unknown"


def _guaranteed_monthly_salary(vacancy: Mapping[str, Any]) -> float | None:
    exact = _number(vacancy.get("salary_monthly_eur"))
    if exact is not None:
        return exact
    minimum_raw = vacancy.get("salary_min_monthly_eur")
    if minimum_raw is None:
        return None
    minimum = _number(minimum_raw)
    return minimum if minimum is not None and minimum >= 0 else None


def _required_languages(value: Any) -> tuple[bool, set[str]]:
    if value is None:
        return False, set()
    if isinstance(value, str):
        if not value.strip():
            return False, set()
        raw_items = [part for part in value.split(",") if part.strip()]
        if not raw_items:
            return False, set()
    elif isinstance(value, (list, tuple, set, frozenset)):
        raw_items = list(value)
    else:
        return False, set()
    languages: set[str] = set()
    for item in raw_items:
        normalized = _normalize_language(item)
        if normalized is None:
            return False, set()
        languages.add(normalized)
    return True, languages


def _vacancy_role_families(vacancy: Mapping[str, Any]) -> set[str]:
    role_families: set[str] = set()
    raw = vacancy.get("role_families")
    if isinstance(raw, str):
        raw_items = raw.split(",")
    elif isinstance(raw, (list, tuple, set, frozenset)):
        raw_items = list(raw)
    else:
        raw_items = []
    for item in raw_items:
        normalized = _normalize_role_family(item)
        if normalized in SUPPORTED_TARGET_ROLE_FAMILIES:
            role_families.add(normalized)
    if vacancy.get("wordpress_related") is True:
        role_families.add("wordpress_ecosystem")
    if vacancy.get("ai_workflow_related") is True:
        role_families.add("ai_workflow_automation")
    if vacancy.get("web_design_related") is True:
        role_families.add("web_design_development")
    return role_families


def _recency_points(age_days: int) -> float:
    if age_days <= 14:
        return 10.0
    if age_days <= 30:
        return 8.0
    if age_days <= 60:
        return 6.0
    if age_days <= 90:
        return 4.0
    return 2.0


def eligibility(
    vacancy: dict[str, Any],
    *,
    today: date,
    policy: VacancyPolicy | Mapping[str, Any],
) -> dict[str, Any]:
    runtime_policy = _coerce_policy(policy)
    reasons: list[str] = []
    warnings: list[str] = []

    posted_raw = vacancy.get("posted_date")
    posted = _posted_date(posted_raw)
    age_days: int | None = None
    if posted_raw is None:
        warnings.append("date_missing")
    elif posted is None:
        (warnings if runtime_policy.v6 else reasons).append("date_invalid")
    else:
        age_days = (today - posted).days
        if age_days < 0:
            (warnings if runtime_policy.v6 else reasons).append("future_date")
        elif runtime_policy.max_posting_age_days > 0 and age_days > runtime_policy.max_posting_age_days:
            reasons.append("older_than_max_age")

    if runtime_policy.v6 and vacancy.get("role_open") is not True:
        reasons.append("official_open_role_required")
    if vacancy.get("fully_remote") is not True:
        reasons.append("not_remote")
    if runtime_policy.remote_general or runtime_policy.v6:
        employment = vacancy.get("employment_type")
        if isinstance(employment, str):
            employment_values = {x.strip().upper().replace("-", "_") for x in re.split(r"[,/|]", employment) if x.strip()}
        elif isinstance(employment, (list, tuple, set, frozenset)):
            employment_values = {str(x).strip().upper().replace("-", "_") for x in employment if str(x).strip()}
        else:
            employment_values = set()
        regular_evidence = employment_values.intersection(
            {"FULL_TIME", "PART_TIME", "PERMANENT", "EMPLOYEE", "REGULAR"}
        )
        non_regular_evidence = employment_values.intersection(
            {"CONTRACTOR", "FREELANCE", "INTERN", "INTERNSHIP"}
        )
        if runtime_policy.v6:
            regular_evidence |= employment_values.intersection({"FIXED_TERM", "FIXED_TERM_EMPLOYEE"})
            non_regular_evidence |= employment_values.intersection({"SELF_EMPLOYED", "INDEPENDENT_CONTRACTOR", "B2B", "CONSULTANT"})
        if not regular_evidence or non_regular_evidence:
            reasons.append("non_regular_employment")
    if not runtime_policy.remote_general and vacancy.get("geography_compatible") is not True:
        reasons.append("country_restriction")
    vacancy_role_families = _vacancy_role_families(vacancy)
    if not vacancy_role_families.intersection(runtime_policy.target_role_families):
        if runtime_policy.target_role_families == DEFAULT_TARGET_ROLE_FAMILIES:
            reasons.append("not_wordpress_related")
        else:
            reasons.append("not_target_role_family")
    if vacancy.get("central_hard_mismatch") is True:
        reasons.append("central_hard_mismatch")

    if runtime_policy.allowed_listing_languages is not None:
        listing_language = _normalize_language(vacancy.get("listing_language"))
        if listing_language is None and not runtime_policy.v6:
            reasons.append("listing_language_missing")
        elif not runtime_policy.v6 and listing_language not in runtime_policy.allowed_listing_languages:
            reasons.append("listing_language_not_allowed")
        application_language = _normalize_language(vacancy.get("application_language"))
        if application_language is None:
            reasons.append("application_language_missing")
        elif application_language not in runtime_policy.allowed_listing_languages:
            reasons.append("application_language_not_allowed")
        required_languages_valid, required_languages = _required_languages(vacancy.get("required_languages"))
        if not required_languages_valid:
            reasons.append("required_languages_invalid")
        elif required_languages - runtime_policy.allowed_listing_languages:
            reasons.append("required_language_not_allowed")

    if runtime_policy.revised_review_policy or runtime_policy.strict_v2 or runtime_policy.v4 or runtime_policy.v6:
        from vacature_ingestion.source_batch import is_marketplace
        if is_marketplace(vacancy.get("canonical_url", "")):
            reasons.append("freelance_marketplace")
        if vacancy.get("clearly_too_low_wage") is True and not runtime_policy.v6:
            reasons.append("clearly_too_low_wage")
        if vacancy.get("low_wage_targeted_offshore") is True:
            reasons.append("low_wage_country_targeted")
        if vacancy.get("already_applied") is True:
            reasons.append("already_applied")
    if runtime_policy.high_income_required:
        if posted is None and not runtime_policy.v6:
            reasons.append("original_publication_date_required")
        reasons.extend(current_role_errors(
            vacancy, today, runtime_policy.min_monthly_salary_eur,
            revised=runtime_policy.revised_review_policy,
            remote_general=runtime_policy.remote_general,
            conditional_salary_exception=runtime_policy.conditional_salary_exception,
            require_gross_salary=runtime_policy.strict_v2 or runtime_policy.v4,
            v4=runtime_policy.v4, v6=runtime_policy.v6,
        ))
        if re.search(r"\bshopify\b", str(vacancy.get("title", "")), re.I):
            reasons.append("excluded_shopify_role")
    salary_known, salary_status = _salary_status(vacancy, runtime_policy.min_monthly_salary_eur)
    if runtime_policy.v6 and vacancy.get("salary_status") == "KNOWN" and isinstance(vacancy.get("official_salary_quote"), str):
        salary_known, salary_status = True, None
    if salary_status == "salary_invalid":
        (warnings if runtime_policy.v6 else reasons).append(salary_status)
    elif salary_status is not None:
        warnings.append(salary_status)
    if runtime_policy.revised_review_policy or runtime_policy.conditional_salary_exception:
        guaranteed_salary = _guaranteed_monthly_salary(vacancy)
        if guaranteed_salary is not None and guaranteed_salary < 2500:
            reasons.append("salary_below_hard_floor")
        elif guaranteed_salary is not None and guaranteed_salary < 3000:
            warnings.append("salary_exception_requires_strong_fit")

    if (runtime_policy.revised_review_policy or runtime_policy.conditional_salary_exception) and not salary_known and salary_status == "salary_unknown":
        warnings.append("SALARY_UNKNOWN")
    return {
        "pass": not reasons,
        "reasons": reasons,
        "warnings": warnings,
        "age_days": age_days,
        "salary_known": salary_known,
        "logic_version": LOGIC_VERSION,
    }


def score(vacancy: dict[str, Any], *, age_days: int) -> float:
    core_fit = _number(vacancy.get("core_fit"))
    evidence_fit = _number(vacancy.get("evidence_fit"))
    workstyle_fit = _number(vacancy.get("workstyle_fit"))
    if core_fit not in CORE_FIT_ANCHORS:
        raise ValueError("core_fit must use 0, 25, 40, or 50")
    if evidence_fit not in EVIDENCE_FIT_ANCHORS:
        raise ValueError("evidence_fit must use 0, 10, 18, or 25")
    if workstyle_fit not in WORKSTYLE_FIT_ANCHORS:
        raise ValueError("workstyle_fit must use 0, 5, 10, or 15")
    return core_fit + evidence_fit + workstyle_fit + _recency_points(age_days)


def top_vacancies(
    vacancies: list[Any],
    *,
    today: date,
    policy: VacancyPolicy | Mapping[str, Any],
) -> list[dict[str, Any]]:
    runtime_policy = _coerce_policy(policy)
    known_salary: list[dict[str, Any]] = []
    unknown_salary: list[dict[str, Any]] = []
    for item in vacancies:
        if not isinstance(item, dict):
            continue
        gate = eligibility(item, today=today, policy=runtime_policy)
        if not gate["pass"] or (gate["age_days"] is None and not runtime_policy.v6):
            continue
        ranked = dict(item)
        ranked["age_days"] = gate["age_days"]
        ranked["salary_known"] = gate["salary_known"]
        ranked["warnings"] = gate["warnings"]
        score_age = gate["age_days"] if gate["age_days"] is not None else 9999
        try:
            ranked["score"] = score(ranked, age_days=0 if runtime_policy.v6 else int(score_age))
            core_fit = float(ranked["core_fit"])
            evidence_fit = float(ranked["evidence_fit"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if ranked["score"] < runtime_policy.min_output_score:
            continue
        if core_fit < runtime_policy.min_core_fit:
            continue
        if evidence_fit < runtime_policy.min_evidence_fit:
            continue
        if runtime_policy.conditional_salary_exception:
            guaranteed_salary = _guaranteed_monthly_salary(item)
            if guaranteed_salary is None:
                ranked["salary_known"] = False
                if "SALARY_UNKNOWN" not in ranked["warnings"]:
                    ranked["warnings"] = [*ranked["warnings"], "SALARY_UNKNOWN"]
                unknown_salary.append(ranked)
                continue
            if guaranteed_salary < 2500:
                continue
            if guaranteed_salary < 3000 and not (
                ranked["score"] >= 75 and core_fit >= 40 and evidence_fit >= 18
                and item.get("mandatory_requirements_verified") is True
            ):
                continue
        elif runtime_policy.revised_review_policy:
            guaranteed_salary = _guaranteed_monthly_salary(item)
            if guaranteed_salary is None:
                ranked["salary_known"] = False
                if "SALARY_UNKNOWN" not in ranked["warnings"]:
                    ranked["warnings"] = [*ranked["warnings"], "SALARY_UNKNOWN"]
                unknown_salary.append(ranked)
                continue
            if guaranteed_salary < 2500:
                continue
            if guaranteed_salary < 3000 and not (
                ranked["score"] >= 75 and core_fit >= 40 and evidence_fit >= 18
            ):
                continue
        (known_salary if gate["salary_known"] else unknown_salary).append(ranked)

    def key(row: dict[str, Any]) -> tuple[float, float, float, int, str, str]:
        age = row["age_days"] if row["age_days"] is not None else 9999
        return (
            float(row["score"]),
            float(row["core_fit"]),
            float(row["evidence_fit"]),
            0 if runtime_policy.v6 else -int(age),
            str(row.get("canonical_url") or row.get("url") or ""),
            str(row.get("title") or ""),
        )

    known_salary.sort(key=key, reverse=True)
    unknown_salary.sort(key=key, reverse=True)
    if runtime_policy.strict_v2 or runtime_policy.v4 or runtime_policy.v6:
        unique = {}
        ranked_rows = sorted(known_salary + unknown_salary, key=key, reverse=True) if runtime_policy.v6 else known_salary + unknown_salary
        for row in ranked_rows:
            key_url = normalize_canonical_url(row.get("canonical_url") or row.get("url"))
            if key_url is not None:
                unique.setdefault(key_url, row)
        return list(unique.values())[: runtime_policy.max_output_roles]
    return (known_salary + unknown_salary)[: runtime_policy.max_output_roles]


def choose_language(
    *,
    explicit_language: str | None = None,
    form_language: str | None = None,
    vacancy_language: str | None = None,
) -> str:
    value = explicit_language or form_language or vacancy_language or "English"
    return _normalize_language(value) or "en"
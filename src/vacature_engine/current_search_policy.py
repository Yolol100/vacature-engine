"""Deterministic current-policy gates. The specialist verifies official facts."""
from datetime import date
from decimal import Decimal, InvalidOperation
from ipaddress import ip_address
import re
from urllib.parse import urlsplit

REVIEW_POLICY_REVISION = "andrew-2026-12-20-v3"
V4_POLICY_REVISION = "andrew-2026-12-23-v4"
V6_POLICY_REVISION = "andrew-2026-12-25-v6"
V6_SALARY_QUALIFICATION = "official_salary_informational_only_no_floor"
V4_SALARY_QUALIFICATION = "verified_guaranteed_actual_contract_gross_monthly_eur_gte_2500_no_OTE_bonus_FTE_or_estimates"
LEGACY_REVIEW_POLICY_REVISIONS = frozenset({"andrew-2026-12-19-v2"})

def v4_policy(config):
    return config.get("policy_version") == V4_POLICY_REVISION and config.get("vacancy_policy_revision") == V4_POLICY_REVISION


def v6_policy(config):
    return config.get("policy_version") == V6_POLICY_REVISION and config.get("vacancy_policy_revision") == V6_POLICY_REVISION


def strict_v2_policy(config):
    """Use the explicitly selected NL / 14 days / EUR 3000 V2 profile."""
    return (
        config.get("policy_version") == "andrew-2026-12-19-v2"
        and config.get("vacancy_policy_revision") in LEGACY_REVIEW_POLICY_REVISIONS
        and config.get("allowed_work_locations") == "NL"
        and str(config.get("max_posting_age_days")) == "14"
        and str(config.get("min_monthly_salary_eur")) == "3000"
        and str(config.get("vacancy_require_verified_salary_for_final", "")).upper() == "TRUE"
    )

def revised_policy(config):
    return (not strict_v2_policy(config)
            and config.get("vacancy_policy_revision") in ({REVIEW_POLICY_REVISION} | LEGACY_REVIEW_POLICY_REVISIONS))

def remote_general_policy(config):
    return config.get("vacancy_policy_revision") in {REVIEW_POLICY_REVISION, V4_POLICY_REVISION}

INCOME_CLASSIFICATION_ID = "world_bank_fy2027"
RICH_AMERICA_CANADA_EUROPE_CODES = frozenset(
    "AD AT BE CA CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LI LT LU "
    "LV MC MT NL NO PL PT RO SE SI SK SM US".split()
)
INCOME_SOURCE_URL = ("https://datahelpdesk.worldbank.org/knowledgebase/articles/"
                     "906519-world-bank-country-and-lending-groups")
HIGH_INCOME_COUNTRY_CODES = frozenset(
    "AD AE AG AS AT AU AW BB BE BG BH BM BN BS CA CH CL CR CW CY CZ DE DK "
    "EE ES FI FO FR GB GG GI GL GR GU GY HK HR HU IE IL IM IS IT JE JP KN "
    "KR KW KY LI LT LU LV MC MF MO MP MT NC NL NO NR NZ OM PA PF PL PR PT "
    "PW QA RO RU SA SC SE SG SI SK SM SX TC TT TW US UY VG VI".split()
)
AMERICAS_COUNTRY_CODES = frozenset(
    "AG AI AN AR AS AW BB BL BM BO BQ BR BS BZ CA CL CO CR CU CW DM DO EC "
    "FK GD GF GL GP GT GY HN HT JM KN KY LC MF MQ MS MX NI PA PE PM PR PY "
    "SX SV TC TT US UY VC VE VG VI".split()
)
V4_HIGH_INCOME_CODES = frozenset(
    RICH_AMERICA_CANADA_EUROPE_CODES | (HIGH_INCOME_COUNTRY_CODES & AMERICAS_COUNTRY_CODES)
)

# European employers (including non-high-income European economies) and
# World Bank FY2027 high-income Americas. Hiring from NL remains mandatory.
EUROPE_COUNTRY_CODES = frozenset(
    "AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GG GI GR "
    "HR HU IE IM IS IT JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU "
    "SE SI SK SM UA VA XK".split()
)
V6_EMPLOYER_CODES = EUROPE_COUNTRY_CODES | (HIGH_INCOME_COUNTRY_CODES & AMERICAS_COUNTRY_CODES)

HIRING_MARKETS = frozenset({
    "nl", "europe_including_nl", "high_income_including_nl", "worldwide_including_nl",
})
GEO_KEYS = ("employer_country_code", "hiring_market", "employer_region_verified",
            "hiring_market_verified", "low_wage_targeted_offshore", "geography_evidence_urls")
CONDITIONAL_SALARY_QUALIFICATION = ("standard_verified_actual_monthly_eur_gte_3000; "
    "conditional_exception_2500_to_2999_only_if_total_fit_score_gte_75_core_fit_gte_40_evidence_fit_gte_18_and_all_mandatory_requirements_verified; "
    "below_2500_exclude; unknown_or_unconfirmed_pending_salary_not_counted; "
    "convert_currency_and_guaranteed_actual_contract_hours; "
    "exclude_OTE_bonus_FTE_inflation_and_estimates")


SUPPORTED_V3_SALARY_QUALIFICATION = (
    "evidence_based_low_wage_exclusion; SALARY_UNKNOWN_separate; "
    "no_undocumented_numeric_floor"
)


def conditional_salary_exception_policy(config):
    """Recognize the v2 exception without rejecting the supported v3 rule."""
    if not isinstance(config, dict) or "vacancy_salary_qualification" not in config:
        return False
    qualification = config.get("vacancy_salary_qualification")
    if v6_policy(config) and qualification == V6_SALARY_QUALIFICATION:
        return False
    if v4_policy(config) and qualification == V4_SALARY_QUALIFICATION:
        return False
    if strict_v2_policy(config) and qualification == CONDITIONAL_SALARY_QUALIFICATION:
        return False  # The explicitly selected strict floor overrides legacy exception metadata.
    if (
        config.get("vacancy_policy_revision") == REVIEW_POLICY_REVISION
        and qualification == SUPPORTED_V3_SALARY_QUALIFICATION
    ):
        return False
    current = (
        qualification == CONDITIONAL_SALARY_QUALIFICATION
        and config.get("policy_version") == "andrew-2026-12-19-v2"
        and config.get("vacancy_policy_revision") == "andrew-2026-12-19-v2"
        and str(config.get("min_monthly_salary_eur")) == "0"
    )
    if not current:
        raise ValueError("Current salary qualification does not match supported Config")
    return True


def _https(value):
    if not isinstance(value, str):
        return False
    try:
        u = urlsplit(value)
        host = (u.hostname or "").lower().rstrip(".")
        if (u.scheme != "https" or "." not in host or u.username or u.password
                or u.port not in (None, 443)
                or host.endswith((".local", ".internal", ".localhost", ".test"))):
            return False
        try:
            return ip_address(host).is_global
        except ValueError:
            return True
    except ValueError:
        return False


def _text(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        n = Decimal(str(value))
        return n if n.is_finite() and n > 0 else None
    except (InvalidOperation, ValueError):
        return None


def current_scope(config):
    scope = config.get("vacancy_allowed_employer_regions")
    classification = config.get("vacancy_income_classification_id")
    version = str(config.get("policy_version", ""))
    v6_requested = V6_POLICY_REVISION in {version, config.get("vacancy_policy_revision")}
    if v6_requested and not v6_policy(config):
        raise ValueError("V6 policy revision mismatch")
    if not v6_requested and scope != "world_bank_high_income" and not classification and "high-income" not in version:
        return False
    expected_scope = ("europe_high_income_americas" if v6_policy(config) else
                      "high_income_europe_americas" if v4_policy(config) else
                      "rich_america_canada_europe" if remote_general_policy(config) else "world_bank_high_income")
    if scope != expected_scope or classification != INCOME_CLASSIFICATION_ID:
        raise ValueError("Current income classification must be reconciled")
    expected_location_scope = "REMOTE_GENERAL" if remote_general_policy(config) else "NL"
    if config.get("allowed_work_locations") != expected_location_scope:
        raise ValueError("Current policy work-location scope does not match its revision")
    if v6_policy(config):
        if (config.get("vacancy_salary_qualification") != V6_SALARY_QUALIFICATION
                or str(config.get("vacancy_require_verified_salary_for_final", "")).upper() != "FALSE"
                or str(config.get("max_posting_age_days")) != "0"
                or str(config.get("min_monthly_salary_eur")) != "0"
                or str(config.get("max_output_roles")) != "5"
                or str(config.get("vacancy_external_browser_fallback_min_verified")) != "5"):
            raise ValueError("V6 salary is informational only")
    elif (v4_policy(config) or not revised_policy(config)) and str(config.get("vacancy_require_verified_salary_for_final", "")).upper() != "TRUE":
        raise ValueError("Current policy requires verified salary")
    if str(config.get("vacancy_browser_fallback_if_under_target", "")).upper() != "TRUE":
        raise ValueError("Current policy requires external browser fallback")
    return True


def geography_errors(job, *, remote_general=False, v4=False, v6=False):
    urls = job.get("geography_evidence_urls")
    allowed_employer_codes = (V6_EMPLOYER_CODES if v6 else V4_HIGH_INCOME_CODES if v4 else RICH_AMERICA_CANADA_EUROPE_CODES if remote_general
                               else HIGH_INCOME_COUNTRY_CODES)
    employer_ok = (isinstance(job.get("employer_country_code"), str)
                   and job["employer_country_code"] in allowed_employer_codes)
    market = job.get("hiring_market")
    market_ok = (isinstance(market, str) and bool(market.strip())
                 and job.get("hiring_market_verified") is True)
    if not employer_ok:
        return ["high_income_employer_unverified"]
    if not remote_general and (not market_ok or market not in HIRING_MARKETS):
        return ["nl_hiring_market_unverified"]
    if remote_general and not market_ok:
        return ["official_applicant_restriction_review_missing"]
    if (job.get("employer_region_verified") is not True
            or job.get("low_wage_targeted_offshore") is not False
            or not isinstance(urls, list) or not urls or not all(_https(x) for x in urls)):
        return ["official_employer_or_low_wage_evidence_missing"]
    return []


def salary_monthly(evidence, today):
    """Recompute guaranteed actual-contract lower bound, never FTE or OTE."""
    if not isinstance(evidence, dict):
        return None
    if (evidence.get("guaranteed_base_pay") is not True
            or evidence.get("amount_is_actual_contract") is not True
            or not _https(evidence.get("source_url"))):
        return None
    amount = _number(evidence.get("lower_bound_amount"))
    rate = _number(evidence.get("eur_per_currency_unit"))
    currency = evidence.get("currency")
    if amount is None or rate is None or not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        return None
    if currency == "EUR":
        if rate != 1:
            return None
    else:
        try:
            checked = date.fromisoformat(evidence.get("fx_checked_on", ""))
        except (ValueError, TypeError):
            return None
        if not 0 <= (today - checked).days <= 7 or not _https(evidence.get("fx_source_url")):
            return None
    period = evidence.get("period")
    if period == "year":
        amount /= 12
    elif period == "week":
        amount *= Decimal(52) / 12
    elif period == "hour":
        hours = _number(evidence.get("guaranteed_hours_per_week"))
        if hours is None or hours > 168:
            return None
        amount *= hours * 52 / 12
    elif period != "month":
        return None
    monthly = amount * rate
    return monthly if monthly.is_finite() else None


_QUOTED_PAY_AMOUNT = (
    r"(?:[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{1,2})?|"
    r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?|"
    r"[0-9]{1,9}(?:[.,][0-9]{1,2})?)"
)
_QUOTED_GROSS_PAY = re.compile(
    r"(?:(?P<prefix>(?:guaranteed )?gross(?: actual contract base pay| base pay|"
    r" base salary(?: for this contract)?)?|(?:gegarandeerd )?bruto"
    r"(?: basissalaris(?: voor dit contract)?)?):?\s+)?"
    r"(?P<currency>[A-Z]{3}|€)\s*(?P<low>" + _QUOTED_PAY_AMOUNT + r")"
    r"(?:\s*[-–]\s*(?P<upper_currency>[A-Z]{3}|€)?\s*(?P<high>" + _QUOTED_PAY_AMOUNT + r"))?"
    r"(?:\s+(?P<suffix>gross(?: base pay| base salary)?|bruto(?: basissalaris)?))?"
    r"\s+per\s+(?P<period>year|month|week|hour|jaar|maand|uur)\.?",
    re.I,
)
_CONTRARY_GROSS_PAY = re.compile(
    r"\b(?:netto|net (?:salary|pay)|take[- ]home|after[- ]tax(?:es)?|"
    r"na (?:aftrek van )?belasting(?:en)?|not gross|niet bruto|"
    r"not guaranteed|non[- ]guaranteed|no guarantee(?:d)?|niet gegarandeerd|zonder garantie)\b",
    re.I,
)
_QUOTED_PAY_PERIODS = {"year": "year", "jaar": "year", "month": "month", "maand": "month",
                       "week": "week", "hour": "hour", "uur": "hour"}


def _quoted_gross_terms(quote):
    """Parse one explicit gross pay clause, not a keyword next to other pay."""
    match = _QUOTED_GROSS_PAY.fullmatch(_text(quote))
    if not match or not (match["prefix"] or match["suffix"]):
        return None

    def amount(text):
        if not text:
            return None
        separator = max(text.rfind("."), text.rfind(","))
        if separator >= 0 and len(text) - separator - 1 <= 2:
            return Decimal(re.sub(r"[.,]", "", text[:separator]) + "." + text[separator + 1:])
        return Decimal(re.sub(r"[.,]", "", text))

    def currency(text):
        return "EUR" if text == "€" else text.upper()

    low, high = amount(match["low"]), amount(match["high"])
    code = currency(match["currency"])
    if (low <= 0 or (high is not None and high < low)
            or (match["upper_currency"] and currency(match["upper_currency"]) != code)):
        return None
    return low, high, code, _QUOTED_PAY_PERIODS[match["period"].lower()]


def _verified_gross_quote(quote, pay, *, visible=None, structured=None):
    terms = _quoted_gross_terms(quote)
    if terms is None:
        return False
    low, high, currency, period = terms
    if (low != _number(pay.get("lower_bound_amount")) or currency != pay.get("currency")
            or period != pay.get("period")):
        return False
    if visible is not None:
        clauses = re.split(r"(?<=[.!?])\s+", _text(visible))
        if (quote not in clauses or _CONTRARY_GROSS_PAY.search(visible)
                or any(other != terms for clause in clauses
                       if (other := _quoted_gross_terms(clause)) is not None)):
            return False
    if structured and structured.get("base_salary_present") is True:
        stated_high = structured.get("base_salary_max_value")
        if (stated_high is not None and _number(stated_high) != high
                or structured.get("base_salary_value") is not None and high is not None):
            return False
    return True


def current_role_errors(job, today, floor, *, revised=False, remote_general=False,
                        conditional_salary_exception=False, require_gross_salary=False, v4=False, v6=False):
    errors = geography_errors(job, remote_general=remote_general, v4=v4, v6=v6)
    if v6:
        return errors
    if revised and not conditional_salary_exception:
        if job.get("clearly_too_low_wage") is True: errors.append("clearly_too_low_wage")
        if job.get("low_wage_targeted_offshore") is True: errors.append("low_wage_country_targeted")
        return errors
    evidence = job.get("salary_evidence")
    if require_gross_salary and (not isinstance(evidence, dict)
                                 or not _verified_gross_quote(evidence.get("gross_salary_quote"), evidence)):
        errors.append("verified_gross_salary_basis_required")
    monthly = salary_monthly(evidence, today)
    claimed = _number(job.get("salary_floor_monthly_eur"))
    if monthly is None or claimed is None or abs(monthly - claimed) > Decimal("0.01"):
        errors.append("verified_actual_monthly_salary_required")
    else:
        minimum = Decimal("2500") if conditional_salary_exception else Decimal(str(floor))
        if monthly < minimum:
            errors.append("verified_actual_salary_lower_bound_below_minimum")
    return errors


def assessment_fields(proof, *, visible, employer_url, role_url, structured, today, floor,
                      revised=False, remote_general=False, conditional_salary_exception=False,
                      require_gross_salary=False, v4=False, v6=False):
    """Bind new specialist facts to the existing exact-role assessment."""
    if not isinstance(proof, dict):
        return {}, ["current_high_income_salary_assessment_required"]
    fields = {k: proof.get(k) for k in GEO_KEYS}
    errors = geography_errors(fields, remote_general=remote_general, v4=v4, v6=v6)
    urls = fields.get("geography_evidence_urls")
    if (not isinstance(urls, list) or employer_url not in urls or role_url not in urls
            or len(_text(proof.get("contracting_employer_evidence"))) < 5
            or len(_text(proof.get("offshore_review"))) < 5):
        errors.append("independent_contracting_employer_and_hiring_review_required")
    quote = _text(proof.get("hiring_market_quote"))
    if remote_general:
        review = _text(proof.get("applicant_restriction_review"))
        if len(review) < 20:
            errors.append("official_applicant_restriction_review_required")
        if fields.get("hiring_market") != "not_stated" and (len(quote) < 5 or quote not in visible):
            errors.append("visible_applicant_restriction_quote_required")
    elif len(quote) < 5 or quote not in visible:
        errors.append("visible_nl_hiring_market_evidence_required")
    if v6:
        if errors:
            return {}, list(dict.fromkeys(errors))
        # Never infer a number: quote only text actually visible on the exact
        # role page. Unproven/missing pay is informative, never a gate.
        quote = _text(proof.get("salary_quote"))
        fields["salary_status"] = "KNOWN" if (len(quote) >= 5 and quote in visible and re.search(r"\b(?:salary|base pay|compensation|remuneration|salaris|basissalaris|loon)\b", quote, re.I) and re.search(r"(?:[€$£]|\b[A-Z]{3}\b)\s*\d|\d[\d,. ]+\s*(?:[€$£]|\b[A-Z]{3}\b)", quote)) else "SALARY_UNKNOWN"
        if fields["salary_status"] == "KNOWN":
            fields["official_salary_quote"] = quote
        return fields, []
    pay = proof.get("salary_evidence")
    quote = _text(proof.get("salary_quote"))
    if revised and not conditional_salary_exception and not v4 and pay is None:
        if errors: return {}, list(dict.fromkeys(errors))
        fields["salary_status"] = "SALARY_UNKNOWN"
        return fields, []
    if (not isinstance(pay, dict) or pay.get("source_url") != role_url
            or len(quote) < 5 or quote not in visible):
        errors.append("visible_official_actual_contract_salary_required")
        return {}, errors
    if require_gross_salary and not _verified_gross_quote(quote, pay, visible=visible, structured=structured):
        errors.append("verified_gross_salary_basis_required")
    if pay.get("period") == "hour":
        hours_quote = _text(proof.get("guaranteed_hours_quote"))
        if len(hours_quote) < 5 or hours_quote not in visible:
            errors.append("visible_guaranteed_contract_hours_required")
    if structured.get("base_salary_present") is True:
        units = {"HOUR": "hour", "HOURLY": "hour", "WEEK": "week",
                 "WEEKLY": "week", "MONTH": "month", "MONTHLY": "month",
                 "YEAR": "year", "YEARLY": "year", "ANNUAL": "year", "ANNUALLY": "year"}
        exact = structured.get("base_salary_value")
        low = structured.get("base_salary_min_value")
        high = structured.get("base_salary_max_value")
        expected = _number(exact if exact is not None else low)
        if (expected is None or _number(pay.get("lower_bound_amount")) != expected
                or (exact is not None and (low is not None or high is not None))
                or (high is not None and (_number(high) is None or _number(high) < expected))
                or pay.get("currency") != str(structured.get("base_salary_currency") or "").upper()
                or pay.get("period") != units.get(str(structured.get("base_salary_unit") or "").upper())):
            errors.append("conflicting_official_salary_evidence")
    monthly = salary_monthly(pay, today)
    if monthly is None:
        errors.append("verified_actual_monthly_salary_required")
    elif not revised or conditional_salary_exception or v4:
        minimum = Decimal("2500") if conditional_salary_exception else Decimal(str(floor))
        if monthly < minimum:
            errors.append("verified_actual_salary_lower_bound_below_minimum")
    if errors:
        return {}, list(dict.fromkeys(errors))
    allowed = {"guaranteed_base_pay", "amount_is_actual_contract", "source_url",
               "lower_bound_amount", "currency", "period", "eur_per_currency_unit",
               "guaranteed_hours_per_week", "fx_checked_on", "fx_source_url"}
    fields["salary_evidence"] = {k: v for k, v in pay.items() if k in allowed}
    if require_gross_salary:
        fields["salary_evidence"]["gross_salary_quote"] = quote
    fields["salary_floor_monthly_eur"] = float(monthly)
    fields["salary_min_monthly_eur"] = float(monthly)
    return fields, []


def external_browser_handoff(verified_rows, target, *, all_active_attempted):
    """A controller action request, never evidence that a search ran."""
    if type(target) is not int or target < 5 or type(all_active_attempted) is not bool:
        raise ValueError("Current policy requires five roles and source attempt status")
    ids = {r["canonical_url"] for r in verified_rows if isinstance(r, dict)
           and _https(r.get("canonical_url"))}
    required = len(ids) < target
    return {
        "registered_verified_count": len(ids), "target_count": target,
        "external_browser_required": required, "provider": "chatgpt_web_browser",
        "status": "required_not_run" if required else "target_already_verified",
        "all_active_sources_attempted": all_active_attempted,
        "registered_pagination_and_external_evidence_required": True,
        "next_action": (
            "Finish or document blocked registered coverage, then search outside "
            "the register until the verified target or evidenced limit. Validate the "
            "current skill report; no Google or retired route."
            if required else "Finish or document blocked registered pagination; validate final report."
        ),
    }
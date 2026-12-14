"""Shared WordPress role hints and conservative imported-text triage."""
from __future__ import annotations

import re
from typing import Any

# A product name (e.g. "WordPress VIP") is not proof of a technical job.
# Exclude clear sales, recruiting and nontechnical management titles only.
_NON_TECH_BUSINESS_TITLE = re.compile(
    r"^business developer$|\b(?:account executive|sales development|business development|"
    r"director of professional services|customer success manager|"
    r"marketing manager|talent acquisition|recruiter|"
    r"finance manager|sales support specialist)\b", re.I,
)


# Current WordPress scope uses the same provisional evidence threshold for
# exact ATS and direct employer observations. A title can be generic; a brand
# mention or optional skill alone is not a material role signal.
_WP_DOMAIN = re.compile(
    r"\b(?:word\s?press|woocommerce|elementor|gutenberg|acf|advanced custom fields|block editor)\b", re.I)
_WP_TECH_TITLE = re.compile(
    r"\b(?:developers?|engineers?|programmers?|entwickler|ontwikkelaars?|"
    r"web\s*designers?|technical support|support (?:wizard|specialist)|"
    r"qa|quality assurance|(?:front[- ]?end|frontend|web|technical) (?:team )?lead)\b", re.I)
_WP_OPTIONAL = re.compile(
    r"\b(?:optional|nice[- ]to[- ]have|bonus(?:es)?|desirable|preferred|"
    r"(?:a|an|great|huge|additional) (?:plus|advantage|benefit)|"
    r"not required|not mandatory|will be a plus|would be a plus|"
    r"preference|pr[eé]|niet vereist)\b", re.I)
_WP_BOILERPLATE = re.compile(
    r"\b(?:customers? include|partners? include|clients? include|"
    r"people behind|makes and maintains|products are used by|ran wordpress|"
    r"acquisition by|installed on|our products include)\b", re.I)

# If a listing has an explicit role section, employer-profile copy before that
# section is not evidence of the job's duties.
_ROLE_SECTION_START = re.compile(
    r"^(?:what[’']s cool about this job|about (?:the )?(?:role|job)|the role|"
    r"job description|position overview|role overview|key responsibilities|"
    r"responsibilities|duties|required skills|requirements|qualifications|"
    r"what (?:we|you) (?:need|bring|do|will do)|what you[’']ll do|"
    r"what you will do|what you[’']ll be doing|your (?:tasks|responsibilities)|"
    r"what we[’']re looking for|who you are|the opportunity|your impact|"
    r"wat ga je doen|jouw taken|vereisten|functie-eisen|taken|verantwoordelijkheden)\b", re.I)
_WP_MATERIAL = re.compile(
    r"\b(?:develop(?:ment|ing|ers?)?|build(?:ing)?|maintain(?:ing|ance)?|"
    r"customi[sz](?:e|ing|ation)|implement(?:ation|ing)?|design(?:ing)?|"
    r"troubleshoot(?:ing)?|test(?:ing|s)?|support(?:ing)?|"
    r"themes?|plugins?|blocks?|websites?|storefront|infrastructure|"
    r"platform|products?|core|api|integrations?|"
    r"experience|expertise|knowledge|proficien(?:t|cy)|skills?|stack)\b", re.I)


def current_wordpress_review_hint(row: dict[str, Any]) -> bool:
    title = str(row.get("title") or "")
    if re.search(r"\bshopify\b", title, re.I):
        return False
    if _WP_DOMAIN.search(title):
        return True
    if row.get("source_type") not in {"ats", "employer_direct"} or not _WP_TECH_TITLE.search(title):
        return False
    description = str(row.get("description") or "")
    return any(_WP_DOMAIN.search(clause) and _WP_MATERIAL.search(clause)
               for clause in _scope_clauses(description))


def _scope_clauses(description, *, imported=False):
    description = description[:40000]
    # Preserve headings/bullets but reconnect common soft-wrapped prose.
    description = re.sub(r"(?<=[\w)])\r?\n(?=[a-z])", " ", description)
    raw_clauses = []
    for clause in re.split(r"[\n;•●▪]+|(?<=[.!?])\s+|(?:^|\s)[-–]\s+", description):
        clause = " ".join(clause.split()).strip(" *#:")
        if clause:
            raw_clauses.append(clause)
    has_role_heading = any(_ROLE_SECTION_START.match(clause) for clause in raw_clauses)
    seen_role_section = not has_role_heading
    optional_section = False
    unrelated_section = False
    # If the employer supplies explicit role headings, ignore the introductory
    # company profile before the first one. It often mentions the product but
    # says nothing about the advertised job.
    for clause in raw_clauses:
        if _ROLE_SECTION_START.match(clause):
            seen_role_section = True
            optional_section = False
            unrelated_section = False
            continue
        if imported and has_role_heading and not seen_role_section:
            continue
        if re.match(r"^(?:requirements?|qualifications?|responsibilities|duties|"
                    r"required skills|what (?:we|you) (?:need|bring|do|will do)|what you[’']ll do|"
                    r"your (?:tasks|responsibilities)|wat ga je doen|jouw taken|"
                    r"vereisten|functie-eisen|taken|verantwoordelijkheden)\b", clause, re.I):
            optional_section = False
            unrelated_section = False
        if imported and re.fullmatch(
                r'(?:about (?:us|the company)|company overview|who we are|benefits|perks|over ons|wat bieden wij)',
                clause, re.I):
            unrelated_section = True
        if re.match(r"^(?:nice[- ]to[- ]have|bonus(?:es)?(?: experience)?|"
                    r"preferred(?: skills| qualifications)?|desirable(?: skills| qualifications)?|optional|"
                    r"will be a plus|would be a plus)\b", clause, re.I):
            optional_section = True
        if (optional_section or unrelated_section or _WP_OPTIONAL.search(clause)
                or _WP_BOILERPLATE.search(clause)):
            continue
        yield clause


def imported_role_text(description):
    """Return bounded role-section text, excluding an explicit company intro."""
    return "\n".join(_scope_clauses(description, imported=True))


# Imported descriptions are often summaries or board copies. Only positive
# material-task hints justify an automatic detail-review callback. Missing
# or ambiguous evidence is held, not converted into a definitive rejection.
_WP_COMPETING_PLATFORM = re.compile(
    r"\b(?:shopify|drupal|typo3|magento|webflow|framer|wix|squarespace|"
    r"sitefinity|aem|contentful|hubspot|moodle|articulate|genially)\b", re.I)
_WP_ALTERNATIVE = re.compile(
    r"\b(?:or|and/or|such as|for example|like|similar|including|"
    r"ofwel|zoals|vergelijkbaar|oder|beispielsweise|ähnlich)\b|(?:\be\.g\.|\bi\.e\.)", re.I)
_WP_WORK_ACTION = (
    r"(?:develop(?:ing|ment)?|build(?:ing)?|maintain(?:ing|enance)?|"
    r"customi[sz](?:e|ing|ation)|implement(?:ing|ation)?|design(?:ing)?|"
    r"troubleshoot(?:ing)?|test(?:ing)?|support(?:ing)?|"
    r"migrat(?:e|ing|ion)|secur(?:e|ing)|harden(?:ing)?|"
    r"optimi[sz](?:e|ing|ation)|run(?:ning)?|manage(?:ment|ing)?|"
    r"ontwikkel(?:en|ing)?|bouw(?:en)?|onderhoud(?:en)?|"
    r"testen|beheren|optimaliseren|entwickeln|entwicklung|warten|betreuen)"
)
_WP_WORK_OBJECT = (
    r"(?:word\s?press|woocommerce|elementor|gutenberg|acf|advanced custom fields|block editor)"
)
# Require action directly tied to the ecosystem, not a bare skill in a list
# or 'develop software' and WordPress somewhere in the same long sentence.
_WP_TASK = re.compile(
    r"\b(?:" + _WP_WORK_ACTION + r")\b(?:\s+[\w/-]+){0,5}\s+" + _WP_WORK_OBJECT
    + r"\b|\b" + _WP_WORK_OBJECT
    + r"\b(?:\s+[\w/-]+){0,4}\s+(?:" + _WP_WORK_ACTION + r")\b", re.I)
_WP_SPECIFIC = re.compile(
    r"\b" + _WP_WORK_OBJECT + r"\s+(?:themes?|plugins?|blocks?|core updates?|"
    r"websites?|sites?|storefronts?|hosting|integrations?|thema(?:s|'s)?|"
    r"webshops?)\b", re.I)
_WP_REQUIRED_PRODUCTION = re.compile(
    r"\b(?:hands[- ]on|production|in production|required|must have|"
    r"vereist|aantoonbaar|berufserfahrung)\b", re.I)
_NEGATED_WORK = re.compile(
    r"\b(?:not (?:a |an )?wordpress (?:role|position|job)|"
    r"no wordpress work|geen wordpress[- ]werk|"
    r"(?:do not|don't|does not|never)\s+(?:develop|build|maintain|support|use))\b", re.I)


def imported_scope_review(title, description, text_status):
    """One bounded pre-detail triage; not verified scope or a final rejection.

    Always retain raw discovery records. Held entries can be reviewed locally
    using the same imported text; they do not initiate an automatic detail GET.
    Recompute from the text, never trust a provider-supplied scope verdict.
    """
    title = title if isinstance(title, str) else ""
    description = description if isinstance(description, str) else ""
    def result(disposition, reason):
        return {"disposition": disposition, "reason": reason,
                "automatic_detail_candidate": disposition == "detail_candidate",
                "final_scope_verified": False}
    if re.search(r"\bshopify\b", title, re.I):
        return result("excluded_import_scope", "shopify_title")
    if _NON_TECH_BUSINESS_TITLE.search(title):
        return result("excluded_import_scope", "explicit_nontechnical_business_title")
    # Preserve the established title-positive route even for a short listing.
    # A title hint is not proof that the role has material WordPress duties.
    if current_wordpress_review_hint({"title": title, "source_type": "job_board"}):
        return result("detail_candidate", "wordpress_title_hint")
    if not description or text_status not in {"provided_text", "truncated", "summary_only"}:
        return result("held_scope_review", "missing_or_unusable_role_text")
    for clause in _scope_clauses(description, imported=True):
        if (not _WP_DOMAIN.search(clause) or not _WP_MATERIAL.search(clause)
                or _NEGATED_WORK.search(clause)
                or re.match(r'^(?:our (?:company|products)|we (?:are|build|develop|maintain)|the company)\b', clause, re.I)):
            continue
        if _WP_COMPETING_PLATFORM.search(clause) and _WP_ALTERNATIVE.search(clause):
            # Do not mistake an interchangeable platform skill list for core
            # work. A separate explicit WordPress task can still qualify.
            continue
        if _WP_TASK.search(clause) or (_WP_TECH_TITLE.search(title)
                and _WP_SPECIFIC.search(clause) and _WP_REQUIRED_PRODUCTION.search(clause)):
            return result("detail_candidate", "material_wordpress_task_hint")
    return result("held_scope_review", "no_material_wordpress_task_in_import")
"""Offline interface review; not called by the engine or a sender.

Mirror specialist verification evidence for review without copying private
assessment data. The owning workflow, not this repository, owns initial
coverage/baseline, previously seen roles, notification eligibility, retries,
and delivery state. This helper never stages a notification.
"""
from collections.abc import Mapping


def review_evidence(assessment):
    """Project a validate_assessment result without making any delivery decision."""
    if not isinstance(assessment, Mapping):
        raise ValueError("Expected a specialist verification result")
    status = assessment.get("status")
    if status == "pending" or status == "ineligible":
        return status, None
    if status != "verified":
        raise ValueError("Unknown specialist verification status")
    verified = assessment.get("engine_input")
    url = verified.get("canonical_url") if isinstance(verified, Mapping) else None
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Verified role has no canonical URL")
    return status, url

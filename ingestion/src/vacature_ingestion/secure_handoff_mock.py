"""Offline authentication mock; never publish or contact n8n."""
import hashlib,hmac,re
def verify_mock(headers, body, expected_token):
    supplied=headers.get("X-Vacancy-Review-Token", "")
    if not isinstance(supplied,str) or not hmac.compare_digest(supplied,expected_token):
        return {"status":"rejected","reason":"unauthenticated"}
    run=body.get("run_id")
    digest=body.get("report_sha256")
    if not isinstance(run,str) or re.fullmatch(r"[a-f0-9]{32}",run) is None:
        return {"status":"rejected","reason":"invalid_run_id"}
    if not isinstance(digest,str) or re.fullmatch(r"[a-f0-9]{64}",digest) is None:
        return {"status":"rejected","reason":"invalid_report_hash"}
    if body.get("review_complete") is not True:
        return {"status":"rejected","reason":"unfinished_review"}
    n=body.get("verified_count")
    if type(n) is not int or n<0:
        return {"status":"rejected","reason":"invalid_count"}
    return {"status":"accepted_dry_run","trigger_search":n<5,"send":False}

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]
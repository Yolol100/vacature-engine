"""Offline assessment-to-application handoff. No real applications or writes."""
from .vacancy_review_policy import review_listing
from .joint_intake import dry_run_lifecycle


def prepare(assessment, *, prior_ids=()):
    result = review_listing(assessment, prior_ids=prior_ids)
    if result['status'] != 'verified':
        return {'assessment': result, 'status': 'HOLD', 'register_before': 'unverified',
                'register_after': 'unverified', 'packet': None, 'send_allowed': False,
                'followup': None, 'application_assistant_contract': None}
    lifecycle = dry_run_lifecycle(result)
    # Existing application-assistant only accepts loopback synthetic roles;
    # never convert a real vacancy into an approved sendable role.
    return {'assessment': result, 'status': 'DRAFT_ONLY', **lifecycle,
            'application_assistant_contract': {'schema': 'application-assistant.batch.v2',
                'mode': 'synthetic_pilot', 'requires_loopback_fixture': True,
                'requires_explicit_synthetic_approval': True,
                'real_vacancy_transmission_allowed': False}}

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]
"""Include the review-only alert intent controls in CI; no live delivery."""
from review.fast_path.alert_receipt_review import ReviewControls as TestAlertIntentReview

__all__ = ["TestAlertIntentReview"]

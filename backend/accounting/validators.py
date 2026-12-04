from django.core.exceptions import ValidationError

from .business_defaults import CODES


def known_business(code):
    """Refuse a business code that isn't in the Business table. The four built-in ones always pass
    (their settings fall back to the old defaults if a row is ever missing)."""
    if code in CODES:
        return
    from .models import Business
    if not Business.objects.filter(code=code).exists():
        raise ValidationError(f"Unknown business: {code}")

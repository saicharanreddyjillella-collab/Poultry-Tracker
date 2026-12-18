from django.core.exceptions import ValidationError

from . import registry


def known_business(code):
    """Refuse a business code that isn't in the Business table. The built-in ones (registered by the apps)
    always pass; their settings fall back to the defaults if a row is ever missing."""
    if code in registry.BUSINESS_CODES:
        return
    from .models import Business
    if not Business.objects.filter(code=code).exists():
        raise ValidationError(f"Unknown business: {code}")

from django.core.exceptions import ValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError

from .services.businesses import require


def checked_business(code):
    """The code if it names a business, None when none was given; an unknown one answers 400."""
    if not code:
        return None
    try:
        return require(code)
    except ValidationError as e:
        raise DRFValidationError({'business': e.messages[0]})


def business_param(request):
    """?business= from the address."""
    return checked_business(request.query_params.get('business'))

"""Reading a business's settings (B1). Every reader asks the table each time: it has a handful of
rows, and a remembered copy would go stale on the other server process after the owner edits it."""
from django.core.exceptions import ValidationError

from .. import registry
from ..models import Business
from ..validators import known_business

# Apps that issue numbered documents add a check: fn(business, field, prefix) -> message or None.
# (Accounting never imports invoicing; invoicing registers at start-up.)
PREFIX_CHECKS = []


def require(code):
    """The code, if it names a business; otherwise ValidationError."""
    if not code or not isinstance(code, str):
        raise ValidationError("A business is needed.")
    known_business(code)
    return code


def get(code):
    """The business's settings row (an unsaved one with the old defaults if the row is missing)."""
    return Business.objects.filter(code=code).first() or Business(code=code, **registry.business_defaults(code))


def all_businesses():
    rows = {b.code: b for b in Business.objects.all()}
    for code in registry.BUSINESS_CODES:
        rows.setdefault(code, Business(code=code, **registry.business_defaults(code)))
    return [rows[c] for c in sorted(rows)]


def periodic_codes():
    return [b.code for b in all_businesses() if b.stock_method == 'PERIODIC']


def is_periodic(code):
    return get(code).stock_method == 'PERIODIC'


def fy_of(day, start_month=4):
    """Financial year label of a date: '26-27' (just '26' when the year runs January–December)."""
    start = day.year if day.month >= start_month else day.year - 1
    if start_month == 1:
        return f"{start % 100:02d}"
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def whatsapp_name(code):
    b = get(code)
    return b.whatsapp_name or b.name


def prefix_problem(business, field, prefix):
    """Why this number prefix can't be used, or None. Invoice numbers are unique across all
    businesses, so no two number series may share a prefix."""
    for other in all_businesses():
        for f in ('invoice_prefix', 'bill_prefix'):
            if (other.code, f) != (business.code, field) and getattr(other, f).lower() == prefix.lower():
                what = 'invoices' if f == 'invoice_prefix' else 'bills'
                return f"{prefix} is already used for {other.name}'s {what}."
    for check in PREFIX_CHECKS:
        msg = check(business, field, prefix)
        if msg:
            return msg
    return None

"""GST (C9) — the pure rules: states, the GSTIN check, which tax applies, how a line's tax is split, and the
ledgers it posts to. Nothing here reads an invoice or knows what is being sold; `invoicing` calls it.

Place of supply is by the party's state code against the business's (no ship-to address): the same state gives
CGST + SGST, half each; another state gives IGST."""
import datetime
import re
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError

CENT = Decimal('0.01')
RATES = (0, 5, 12, 18, 28)

STATES = {
    '01': 'Jammu & Kashmir', '02': 'Himachal Pradesh', '03': 'Punjab', '04': 'Chandigarh', '05': 'Uttarakhand',
    '06': 'Haryana', '07': 'Delhi', '08': 'Rajasthan', '09': 'Uttar Pradesh', '10': 'Bihar', '11': 'Sikkim',
    '12': 'Arunachal Pradesh', '13': 'Nagaland', '14': 'Manipur', '15': 'Mizoram', '16': 'Tripura', '17': 'Meghalaya',
    '18': 'Assam', '19': 'West Bengal', '20': 'Jharkhand', '21': 'Odisha', '22': 'Chhattisgarh',
    '23': 'Madhya Pradesh', '24': 'Gujarat', '26': 'Dadra & Nagar Haveli and Daman & Diu', '27': 'Maharashtra',
    '29': 'Karnataka', '30': 'Goa', '31': 'Lakshadweep', '32': 'Kerala', '33': 'Tamil Nadu', '34': 'Puducherry',
    '35': 'Andaman & Nicobar Islands', '36': 'Telangana', '37': 'Andhra Pradesh', '38': 'Ladakh', '97': 'Other Territory',
}

# Ledgers the tax posts to (made on first use). Input tax sits in Duties & Taxes with a debit balance, as Tally keeps it.
OUTPUT = {'cgst': 'GSTOUT_CGST', 'sgst': 'GSTOUT_SGST', 'igst': 'GSTOUT_IGST'}
INPUT = {'cgst': 'GSTIN_CGST', 'sgst': 'GSTIN_SGST', 'igst': 'GSTIN_IGST'}
ROUNDOFF = 'ROUNDOFF'
_NAMES = {'GSTOUT_CGST': 'Output CGST', 'GSTOUT_SGST': 'Output SGST', 'GSTOUT_IGST': 'Output IGST',
          'GSTIN_CGST': 'Input CGST', 'GSTIN_SGST': 'Input SGST', 'GSTIN_IGST': 'Input IGST', ROUNDOFF: 'Round off'}

_GSTIN = re.compile(r'^(\d{2})[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$')
_DIGITS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'


def gstin_check_char(first14):
    """The check character for the first 14 characters of a GSTIN (mod-36 over alternating weights)."""
    total = 0
    for i, ch in enumerate(first14):
        product = _DIGITS.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return _DIGITS[(36 - total % 36) % 36]


def validate_gstin(value):
    """Refuse a GSTIN that is the wrong shape, names no state, or fails the check character. Blank is allowed."""
    gstin = (value or '').strip().upper()
    if not gstin:
        return gstin
    m = _GSTIN.match(gstin)
    if not m:
        raise ValidationError("A GSTIN is 15 characters, like 36ABCDE1234F1Z5.")
    if m.group(1) not in STATES:
        raise ValidationError(f"{m.group(1)} is not a state code.")
    if gstin[14] != gstin_check_char(gstin[:14]):
        raise ValidationError("That GSTIN's check character is wrong. Check it against the certificate.")
    return gstin


def state_code_of(gstin):
    return gstin[:2] if gstin and len(gstin) >= 2 and gstin[:2] in STATES else ''


def money(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def registered_on(business, day):
    """True when `business` (a Business row) was GST-registered on that day."""
    return bool(business.gst_registered and business.gst_registered_from and day >= business.gst_registered_from)


def is_intra(business_state, party_state):
    """Same state, or unknown (an unknown party state is treated as the same state and flagged by the reports)."""
    return not business_state or not party_state or business_state == party_state


def split_tax(taxable, rate, intra):
    """(cgst, sgst, igst) for a taxable amount at a rate. The tax is rounded to the paisa first; CGST takes half
    (rounded) and SGST the rest, so the pair always adds to the tax exactly."""
    tax = money(Decimal(taxable) * Decimal(str(rate)) / 100)
    if tax == 0:
        return Decimal('0'), Decimal('0'), Decimal('0')
    if not intra:
        return Decimal('0'), Decimal('0'), tax
    cgst = money(tax / 2)
    return cgst, tax - cgst, Decimal('0')


def round_to_rupee(amount):
    """(rounded amount, round-off) where round-off is what was added to reach the whole rupee."""
    rounded = Decimal(amount).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    return rounded, rounded - Decimal(amount)


def ensure_ledgers():
    """The seven ledgers GST posts to, made the first time they are needed (shared by every business)."""
    from .group_defaults import create_groups
    from .models import Account, AccountGroup
    groups = create_groups(AccountGroup)
    out = {}
    for code, name in _NAMES.items():
        group = groups['indirect_exp'] if code == ROUNDOFF else groups['duties_taxes']
        out[code], _ = Account.objects.get_or_create(code=code, defaults={'name': name, 'group': group, 'business': 'common'})
    return out


# An inter-state sale to someone with no GSTIN is reported invoice by invoice in GSTR-1 once it is above a limit.
# The law changes the limit, so it is a dated list (first day it applies, limit); each invoice uses the one in force on its date.
B2C_LARGE_LIMITS = [(datetime.date(2000, 1, 1), Decimal('250000')), (datetime.date(2024, 8, 1), Decimal('100000'))]


def b2c_large_limit(on):
    """The B2C-large limit in force on a day: ₹2.5 lakh before 1 Aug 2024, ₹1 lakh from then."""
    return [limit for since, limit in B2C_LARGE_LIMITS if since <= on][-1]

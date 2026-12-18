"""
The posting service — the ONE way money enters the ledger.

Every business module calls post_voucher(). It enforces double-entry balance
and writes atomically, so a voucher posts completely or not at all. Users
never see debit/credit — modules build the lines, this guarantees integrity.

This module is PURE accounting: it knows nothing about stock or items.
When a business event moves both money and stock, the business module makes
two coordinated calls — post_voucher() here and record_movement() in
inventory — passing the voucher to link them.
"""
from decimal import ROUND_HALF_UP, Decimal
from django.db import transaction
from django.core.exceptions import ValidationError
from .. import registry
from ..models import Account, Voucher, Entry, BookLock
from .businesses import require

CENT = Decimal('0.01')


def D(v):
    return Decimal(str(v))


def _check_not_locked(business, vdate):
    """Reject any posting/reversal dated on or before the book-close date."""
    closed = BookLock.closed_date_for(business)
    if closed and vdate <= closed:
        raise ValidationError(
            f"Books for this business are closed through {closed}. "
            f"Cannot post or change anything dated {vdate}. Ask an admin to re-open if needed."
        )


@transaction.atomic
def post_voucher(*, date, vtype, narration, lines, business=None,
                 source_module='', source_ref='', user=None, memo=False):
    """
    Post a balanced voucher.

    lines: list of dicts, each:
        {'account': Account|code, 'party': Party|None, 'debit': x, 'credit': y,
         'cost_centre': CostCentre|None}
      Exactly one of debit/credit non-zero per line. Sum(debit)==sum(credit).

    memo=True: a voucher with no money lines, for an event that moves only stock (e.g. raw
    materials made into feed) — it still gets a date, a book-lock check and can be reversed.

    Returns the created Voucher.
    """
    if not lines and not memo:
        raise ValidationError("A voucher needs at least one line.")

    business = business or registry.DEFAULT_BUSINESS         # callers that name none are in the app's default business
    require(business)
    _check_not_locked(business, date)

    resolved = []
    total_debit = Decimal('0')
    total_credit = Decimal('0')

    for ln in lines:
        acc = ln['account']
        if isinstance(acc, str):
            acc = Account.objects.get(code=acc)
        # Round each line to whole paise BEFORE adding up and checking balance: the database stores
        # 2 decimals per entry, so unrounded lines could pass the check here yet be saved unbalanced.
        debit = D(ln.get('debit', 0) or 0).quantize(CENT, rounding=ROUND_HALF_UP)
        credit = D(ln.get('credit', 0) or 0).quantize(CENT, rounding=ROUND_HALF_UP)
        if debit < 0 or credit < 0:
            raise ValidationError("Debit/credit cannot be negative.")
        if debit > 0 and credit > 0:
            raise ValidationError("A line cannot have both debit and credit.")
        if debit == 0 and credit == 0:
            raise ValidationError("A line must have a debit or a credit.")
        total_debit += debit
        total_credit += credit
        resolved.append((acc, ln.get('party'), debit, credit, ln.get('cost_centre')))

    if total_debit != total_credit:
        raise ValidationError(
            f"Voucher not balanced: debits {total_debit} != credits {total_credit}."
        )

    voucher = Voucher.objects.create(
        date=date, type=vtype, narration=narration, business=business,
        source_module=source_module, source_ref=source_ref, created_by=user,
    )
    for acc, party, debit, credit, centre in resolved:
        Entry.objects.create(voucher=voucher, account=acc, party=party,
                             debit=debit, credit=credit, cost_centre=centre)
    # Audit: the voucher's create is recorded by the shared trail (core/audit.py).
    return voucher


@transaction.atomic
def reverse_voucher(voucher, user=None):
    """Post an equal-and-opposite voucher to cancel one, and flag both.
    Corrections never edit history — they reverse it. Inventory movements
    linked to the voucher are reversed by the inventory service separately."""
    if voucher.is_reversed:
        raise ValidationError("Voucher already reversed.")

    _check_not_locked(voucher.business, voucher.date)

    rev = Voucher.objects.create(
        date=voucher.date, type=voucher.type,
        narration=f"REVERSAL of #{voucher.id}: {voucher.narration}",
        business=voucher.business, source_module=voucher.source_module,
        source_ref=voucher.source_ref, created_by=user, reverses=voucher,
    )
    for e in voucher.entries.all():
        Entry.objects.create(voucher=rev, account=e.account, party=e.party,
                             debit=e.credit, credit=e.debit, cost_centre=e.cost_centre)  # swapped

    voucher.is_reversed = True
    voucher._audit_skip = True                 # recorded as one 'reverse' row below, not as an edit
    voucher.save(update_fields=['is_reversed'])
    from core.audit import record
    record('reverse', voucher, {'reversal_id': rev.id, 'narration': voucher.narration}, user=user)
    return rev


CASH_BANK_GROUPS = ('cash', 'bank')


def in_group(account, codes):
    """True when the ledger sits in one of these groups, or in a sub-group of one."""
    g = account.group
    while g is not None:
        if g.code in codes:
            return True
        g = g.parent
    return False


@transaction.atomic
def post_contra(*, date, from_account, to_account, amount, business=None, narration='', user=None):
    """Move money between two cash/bank ledgers (cash deposited, withdrawn, bank to UPI). One voucher of type
    CONTRA: debit the ledger it goes to, credit the one it leaves. Nothing else is touched."""
    amount = D(amount).quantize(CENT, rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise ValidationError("Amount must be more than zero.")
    accounts = []
    for a in (from_account, to_account):
        acc = Account.objects.filter(code=a).first() if isinstance(a, str) else a
        if acc is None:
            raise ValidationError("Pick the cash or bank ledger.")
        if not in_group(acc, CASH_BANK_GROUPS):
            raise ValidationError(f"{acc.name} is not a cash or bank ledger.")
        accounts.append(acc)
    src, dest = accounts
    if src.pk == dest.pk:
        raise ValidationError("Pick two different ledgers.")
    for acc in accounts:
        if acc.business not in (business or registry.DEFAULT_BUSINESS, 'common'):
            raise ValidationError(f"{acc.name} belongs to another business.")
    return post_voucher(date=date, vtype='CONTRA', business=business,
                        narration=narration or f"Moved ₹{amount:,.2f} from {src.name} to {dest.name}",
                        source_module='accounting.contra', user=user,
                        lines=[{'account': dest, 'debit': amount}, {'account': src, 'credit': amount}])


@transaction.atomic
def set_party_opening(*, party, amount, as_of, user=None):
    """Post a party's opening balance (business-agnostic core helper).
    +ve = party owes us (Dr party control / Cr Opening Balance Equity);
    -ve = we owe them. Returns the voucher, or None if amount is zero."""
    amount = D(amount)
    if amount == 0:
        return None
    obe = Account.objects.get(code='OBE')
    ctrl = party.control_account
    if amount > 0:
        lines = [{'account': ctrl, 'party': party, 'debit': amount},
                 {'account': obe, 'credit': amount}]
    else:
        lines = [{'account': obe, 'debit': -amount},
                 {'account': ctrl, 'party': party, 'credit': -amount}]
    return post_voucher(
        date=as_of, vtype='OPENING', narration=f"Opening balance — {party.name}",
        business=party.business, source_module='accounting.party_opening',
        user=user, lines=lines)

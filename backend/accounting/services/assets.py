"""Fixed assets and their monthly depreciation (G1), for any business.

An asset's cost sits on an asset ledger (in the Fixed Assets group). Each month one journal writes a share of
it off: Dr Depreciation (tagged to the asset's cost centre, or untagged = the business as a whole) / Cr Accumulated
depreciation. Selling an asset takes off its cost and its depreciation and books the difference as gain or loss.
Everything goes through post_voucher / reverse_voucher; nothing is ever edited.

How a year's depreciation is worked out (a share of it is charged for each day the asset is in use):
- straight line: (cost − residual) × rate% every year;
- reducing balance (WDV): book value at the start of the financial year (or the day charging starts) × rate%.
A month's charge is what the year's amount comes to by the end of that month, less what the year has had so far,
so the twelve months always add up to exactly the year's figure, to the paisa. Charging stops at the residual.

Costs left untagged reach cost centres through the ordinary allocation rules (services/allocation.py): give the
Depreciation ledger a rule and month-end sharing does the rest — nothing here knows what a cost centre is."""
import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .. import group_defaults as gd
from ..models import Account, AccountGroup, AllocationRun, DepreciationLine, DepreciationRun, FixedAsset
from .allocation import month_bounds
from .businesses import get as get_business, require
from .posting import post_voucher, reverse_voucher

ZERO = Decimal('0')
CENT = Decimal('0.01')
SOURCE = 'accounting.asset'
DEPRECIATION, ACCUMULATED, GAIN, LOSS = 'DEPRECIATION', 'ACCDEP', 'ASSETGAIN', 'ASSETLOSS'
_LEDGERS = [
    ('FIXEDASSETS', 'Fixed assets', 'fixed_assets'),
    (ACCUMULATED, 'Accumulated depreciation', 'fixed_assets'),
    (DEPRECIATION, 'Depreciation', 'indirect_exp'),
    (GAIN, 'Gain on sale of assets', 'indirect_inc'),
    (LOSS, 'Loss on sale of assets', 'indirect_exp'),
]


def money(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def ensure_ledgers():
    """The four ledgers depreciation and sales post to, made the first time they are needed (shared by every
    business, like the other built-in ledgers)."""
    groups = gd.create_groups(AccountGroup)
    out = {}
    for code, name, group in _LEDGERS:
        out[code], _ = Account.objects.get_or_create(
            code=code, defaults={'name': name, 'group': groups[group], 'business': 'common'})
    return out


def fy_bounds(day, start_month):
    """(first, last) day of the financial year holding `day`."""
    year = day.year if day.month >= start_month else day.year - 1
    first = datetime.date(year, start_month, 1)
    nxt = datetime.date(year + 1, start_month, 1)
    return first, nxt - datetime.timedelta(days=1)


# ───────────────────── what an asset has lost so far ─────────────────────

def live_lines(asset):
    return asset.lines.filter(voucher__is_reversed=False)


def depreciation_to(asset, upto=None):
    """Written off so far: what came with it plus every live monthly charge, to `upto` (a date) if given."""
    qs = live_lines(asset)
    if upto:
        qs = qs.filter(voucher__date__lte=upto)
    return asset.opening_depreciation + (qs.aggregate(t=Sum('amount'))['t'] or ZERO)


def book_value(asset, upto=None):
    return asset.cost - depreciation_to(asset, upto)


def _cumulative(asset, upto, fy_first, fy_last):
    """What the asset's year comes to, at today's rate and method, for the days from the start of the year (or when
    charging began) through `upto`. Not rounded past the paisa; not limited by the residual."""
    start = max(fy_first, asset.charge_from)
    if upto < start:
        return ZERO
    earlier = live_lines(asset).filter(month__lt=start.replace(day=1))
    base = asset.cost - asset.opening_depreciation - (earlier.aggregate(t=Sum('amount'))['t'] or ZERO)
    if asset.method == FixedAsset.SL:
        year = (asset.cost - asset.residual) * asset.rate / 100
    else:
        year = max(base, ZERO) * asset.rate / 100
    days = (upto - start).days + 1
    return money(year * days / ((fy_last - fy_first).days + 1))


def _charge_through(asset, upto, fy_start_month):
    """What to charge for the days of `upto`'s month through `upto`: the year's amount by `upto`, less the year's
    amount by the end of the month before, both at the current rate and method. A change of rate or method
    therefore applies from the first month not yet posted; months already posted are never re-worked. Never
    below zero, and never past the residual."""
    fy_first, fy_last = fy_bounds(upto, fy_start_month)
    before = upto.replace(day=1) - datetime.timedelta(days=1)
    earlier = _cumulative(asset, before, fy_first, fy_last) if before >= fy_first else ZERO
    amount = _cumulative(asset, upto, fy_first, fy_last) - earlier
    room = book_value(asset) - asset.residual
    return max(min(amount, room), ZERO)


# ───────────────────── adding an asset ─────────────────────

def _check_asset_ledger(account, business):
    if account.group is None or account.group.root().code != 'fixed_assets':
        raise ValidationError(f"{account.name} is not in the Fixed Assets group. Pick (or make) an asset ledger there.")
    if account.code == ACCUMULATED:
        raise ValidationError("Accumulated depreciation is not an asset's own ledger.")
    if account.business not in (business, 'common'):
        raise ValidationError(f"{account.name} belongs to another business.")


def create_asset(*, business, name, asset_account, cost, in_use_from, method, rate, charge_from=None,
                 residual=0, opening_depreciation=0, cost_centre=None, notes='', paid_from=None, user=None):
    """Add an asset and book its purchase. `paid_from` is one of:
    {'account': code}  money out of a cash/bank ledger;  {'party': Party}  bought on credit from a supplier;
    {'opening': True}  owned before the books began (against Opening Balance Equity);
    {'existing': True} already booked to the asset ledger (nothing is posted)."""
    require(business)
    cost, rate, residual = money(cost), Decimal(str(rate)), money(residual)
    opening_depreciation = money(opening_depreciation)
    charge_from = charge_from or in_use_from
    if not (name or '').strip():
        raise ValidationError("Give the asset a name.")
    if method not in (FixedAsset.WDV, FixedAsset.SL):
        raise ValidationError("Method must be reducing balance (WDV) or straight line.")
    if cost <= 0:
        raise ValidationError("Cost must be more than zero.")
    if not 0 <= rate <= 100:
        raise ValidationError("The rate is a percentage between 0 and 100.")
    if residual < 0 or residual > cost:
        raise ValidationError("The value left at the end of its life can't be more than the cost.")
    if opening_depreciation < 0 or opening_depreciation > cost - residual:
        raise ValidationError("Depreciation already taken can't be more than the cost less the value left.")
    if charge_from < in_use_from:
        raise ValidationError("Charging can't start before the asset is in use.")
    if isinstance(asset_account, str):
        asset_account = Account.objects.filter(code=asset_account).first()
    if asset_account is None:
        raise ValidationError("Pick the asset's ledger.")
    _check_asset_ledger(asset_account, business)
    if cost_centre is not None and cost_centre.business != business:
        raise ValidationError("That cost centre belongs to another business.")
    paid_from = paid_from or {}
    brought = bool(paid_from.get('opening') or paid_from.get('existing'))
    if opening_depreciation and not brought:
        raise ValidationError("Depreciation already taken applies only to an asset owned before the books began.")
    if not paid_from:
        raise ValidationError("Say how it was paid for.")

    with transaction.atomic():
        ledgers = ensure_ledgers()
        voucher = None
        narration = f"Fixed asset: {name.strip()}"
        if paid_from.get('account'):
            acc = Account.objects.filter(code=paid_from['account']).first()
            if acc is None or acc.type != 'ASSET' or acc.group.root().code == 'fixed_assets':
                raise ValidationError("Pay from a cash or bank ledger.")
            voucher = post_voucher(date=in_use_from, vtype='JOURNAL', narration=narration, business=business,
                                   source_module=SOURCE, user=user,
                                   lines=[{'account': asset_account, 'debit': cost}, {'account': acc, 'credit': cost}])
        elif paid_from.get('party'):
            party = paid_from['party']
            if party.business != business:
                raise ValidationError("That supplier belongs to another business.")
            voucher = post_voucher(date=in_use_from, vtype='PURCHASE', narration=narration, business=business,
                                   source_module=SOURCE, user=user,
                                   lines=[{'account': asset_account, 'debit': cost},
                                          {'account': party.control_account, 'party': party, 'credit': cost}])
        elif paid_from.get('opening'):
            lines = [{'account': asset_account, 'debit': cost}, {'account': 'OBE', 'credit': cost}]
            if opening_depreciation:
                lines += [{'account': 'OBE', 'debit': opening_depreciation},
                          {'account': ledgers[ACCUMULATED], 'credit': opening_depreciation}]
            voucher = post_voucher(date=in_use_from, vtype='JOURNAL', narration=narration + ' (owned before the books)',
                                   business=business, source_module=SOURCE, user=user, lines=lines)
        elif not paid_from.get('existing'):
            raise ValidationError("Say how it was paid for.")
        return FixedAsset.objects.create(
            business=business, name=name.strip(), asset_account=asset_account, cost=cost, in_use_from=in_use_from,
            charge_from=charge_from, method=method, rate=rate, residual=residual,
            opening_depreciation=opening_depreciation, cost_centre=cost_centre, notes=notes,
            purchase_voucher=voucher, created_by=user)


def update_asset(asset, *, name=None, cost_centre=False, rate=None, method=None, residual=None, notes=None):
    """Change what applies from the next month: the name, who carries the cost, rate, method, value left.
    (Cost and dates are what the purchase was; to fix those, undo the purchase while nothing is charged.)"""
    if asset.sold_on:
        raise ValidationError("This asset was sold; nothing about it can change.")
    if name is not None:
        if not name.strip():
            raise ValidationError("Give the asset a name.")
        asset.name = name.strip()
    if cost_centre is not False:
        if cost_centre is not None and cost_centre.business != asset.business:
            raise ValidationError("That cost centre belongs to another business.")
        asset.cost_centre = cost_centre
    if rate is not None:
        rate = Decimal(str(rate))
        if not 0 <= rate <= 100:
            raise ValidationError("The rate is a percentage between 0 and 100.")
        asset.rate = rate
    if method is not None:
        if method not in (FixedAsset.WDV, FixedAsset.SL):
            raise ValidationError("Method must be reducing balance (WDV) or straight line.")
        asset.method = method
    if residual is not None:
        residual = money(residual)
        if residual < 0 or residual > asset.cost:
            raise ValidationError("The value left at the end of its life can't be more than the cost.")
        asset.residual = residual
    if notes is not None:
        asset.notes = notes
    asset.save()
    return asset


def remove_asset(asset, user=None):
    """Take back an asset's purchase while nothing has been charged on it."""
    if asset.sold_on:
        raise ValidationError("Undo its sale first.")
    if live_lines(asset).exists():
        raise ValidationError("Depreciation has been posted on this asset. Undo those months first.")
    with transaction.atomic():
        v = asset.purchase_voucher
        if v and not v.is_reversed:
            reverse_voucher(v, user=user)
        asset.delete()


# ───────────────────── the monthly run ─────────────────────

def _runnable(asset, first, last):
    """In use some day of the month, not sold before it, and not already charged for it."""
    if asset.charge_from > last or (asset.sold_on and asset.sold_on < first):
        return False
    return not live_lines(asset).filter(month=first).exists()


def _previous_month_missing(asset, first):
    prev_last = first - datetime.timedelta(days=1)
    return asset.charge_from <= prev_last and not live_lines(asset).filter(month=prev_last.replace(day=1)).exists()


def _check_month_over(first, last):
    if last >= timezone.localdate():
        raise ValidationError(f"{first:%B %Y} isn't over yet. Post its depreciation after {last:%d %b}.")


def _sharing_ran(business, first):
    return AllocationRun.objects.filter(business=business, account_code=DEPRECIATION, month__gte=first,
                                        voucher__is_reversed=False).exists()


def due(business, first):
    """The assets that still need `first`'s depreciation posted."""
    last = month_bounds(first)[1]
    return [a for a in FixedAsset.objects.filter(business=business) if _runnable(a, first, last)]


def preview(business, month):
    first, last = month_bounds(month)
    _check_month_over(first, last)
    fy_start = get_business(business).fy_start_month
    rows, blocked = [], ''
    for a in due(business, first):
        if _previous_month_missing(a, first):
            prev = first - datetime.timedelta(days=1)
            blocked = f"Post {prev:%B %Y} first ({a.name} has not been charged for it)."
        start = max(a.charge_from, first)
        days = (last - start).days + 1
        rows.append({'asset': a, 'name': a.name, 'days': days, 'amount': _charge_through(a, last, fy_start),
                     'centre': a.cost_centre})
    if not blocked and not rows:
        blocked = f"No asset needs depreciation for {first:%B %Y}."
    if not blocked and _sharing_ran(business, first):
        blocked = f"Depreciation for {first:%B %Y} was already shared. Undo that share first."
    return {'month': str(first), 'rows': rows, 'total': sum((r['amount'] for r in rows), ZERO), 'blocked': blocked}


def run(business, month, user=None):
    first, last = month_bounds(month)
    ledgers = ensure_ledgers()
    with transaction.atomic():
        # Lock the business's assets, then work the month out: two requests arriving together take turns, and
        # the second finds the month already posted and is refused instead of posting it twice.
        list(FixedAsset.objects.select_for_update().filter(business=business).order_by('id'))
        p = preview(business, month)
        if p['blocked']:
            raise ValidationError(p['blocked'])
        by_centre = {}
        for r in p['rows']:
            if r['amount'] > 0:
                key = r['centre'].id if r['centre'] else None
                by_centre.setdefault(key, [r['centre'], ZERO])[1] += r['amount']
        lines = [{'account': ledgers[DEPRECIATION], 'debit': amt, 'cost_centre': centre}
                 for centre, amt in by_centre.values()]
        total = p['total']
        if total > 0:
            lines.append({'account': ledgers[ACCUMULATED], 'credit': total})
        voucher = post_voucher(date=last, vtype='JOURNAL', narration=f"Depreciation for {first:%B %Y}",
                               business=business, source_module=SOURCE, source_ref=str(first), user=user,
                               lines=lines, memo=not lines)
        made = DepreciationRun.objects.create(business=business, month=first, voucher=voucher, created_by=user)
        for r in p['rows']:
            DepreciationLine.objects.create(asset=r['asset'], month=first, amount=r['amount'], voucher=voucher, run=made)
    return made


def undo(depreciation_run, user=None):
    """Take a month's depreciation back. Only the latest month can be undone, so the months stay in order."""
    with transaction.atomic():
        list(FixedAsset.objects.select_for_update().filter(business=depreciation_run.business).order_by('id'))
        depreciation_run.refresh_from_db()
        return _undo(depreciation_run, user)


def _undo(depreciation_run, user):
    v = depreciation_run.voucher
    if not v or v.is_reversed:
        raise ValidationError("This month's depreciation has already been undone.")
    later = DepreciationRun.objects.filter(business=depreciation_run.business, month__gt=depreciation_run.month,
                                           voucher__is_reversed=False)
    if later.exists():
        raise ValidationError("Undo the later months first: depreciation is taken back from the latest month.")
    if _sharing_ran(depreciation_run.business, depreciation_run.month):
        raise ValidationError("This depreciation was shared across cost centres. Undo that share first.")
    return reverse_voucher(v, user=user)


def check_ready_for_sharing(business, first):
    """Called by month-end sharing: if Depreciation is shared, its month must be posted first."""
    from ..models import AllocationRule
    if AllocationRule.objects.filter(business=business, account_code=DEPRECIATION).exists() and due(business, first):
        raise ValidationError(f"Post {first:%B %Y}'s depreciation (Fixed assets) before sharing overheads for the month.")


# ───────────────────── selling or scrapping ─────────────────────

def sale_preview(asset, on, price):
    """What selling on `on` for `price` comes to: the part-month charge, what is written off, the gain or loss."""
    price = money(price)
    if asset.sold_on:
        raise ValidationError("This asset was already sold.")
    if price < 0:
        raise ValidationError("The price can't be negative.")
    if on < asset.charge_from:
        raise ValidationError("It can't be sold before depreciation starts.")
    if on > timezone.localdate():
        raise ValidationError("The sale date can't be in the future.")
    first = on.replace(day=1)
    if live_lines(asset).filter(month=first).exists():
        raise ValidationError(f"{first:%B %Y}'s depreciation is already posted. Undo it first, or sell in a later month.")
    if _previous_month_missing(asset, first):
        prev = first - datetime.timedelta(days=1)
        raise ValidationError(f"Post {prev:%B %Y}'s depreciation before selling.")
    part = _charge_through(asset, on, get_business(asset.business).fy_start_month)
    written_off = depreciation_to(asset) + part
    book = asset.cost - written_off
    return {'part_month': part, 'written_off': written_off, 'book_value': book, 'price': price,
            'result': price - book}          # positive: gain, negative: loss


def sell_asset(asset, *, on, price, received_in=None, party=None, user=None):
    """Book the sale: cost and depreciation come off, money (or the buyer's account) goes on, the difference is
    gain or loss. `received_in` is a cash/bank ledger code, or `party` a customer who owes it."""
    with transaction.atomic():
        FixedAsset.objects.select_for_update().get(pk=asset.pk)       # one sale (or month run) at a time
        return _sell(asset, on, price, received_in, party, user)


def _sell(asset, on, price, received_in, party, user):
    asset.refresh_from_db()
    p = sale_preview(asset, on, price)
    price = p['price']
    if price > 0 and not (received_in or party):
        raise ValidationError("Say where the money went: a cash or bank ledger, or the buyer.")
    ledgers = ensure_ledgers()
    lines = []
    if p['part_month'] > 0:
        lines.append({'account': ledgers[DEPRECIATION], 'debit': p['part_month'], 'cost_centre': asset.cost_centre})
    if price > 0:
        if party:
            if party.business != asset.business:
                raise ValidationError("That customer belongs to another business.")
            lines.append({'account': party.control_account, 'party': party, 'debit': price})
        else:
            acc = Account.objects.filter(code=received_in).first()
            if acc is None or acc.type != 'ASSET' or acc.group.root().code == 'fixed_assets':
                raise ValidationError("Receive the money into a cash or bank ledger.")
            lines.append({'account': acc, 'debit': price})
    prior = depreciation_to(asset)
    if prior > 0:
        lines.append({'account': ledgers[ACCUMULATED], 'debit': prior})
    lines.append({'account': asset.asset_account, 'credit': asset.cost})
    if p['result'] > 0:
        lines.append({'account': ledgers[GAIN], 'credit': p['result']})
    elif p['result'] < 0:
        lines.append({'account': ledgers[LOSS], 'debit': -p['result']})
    with transaction.atomic():
        v = post_voucher(date=on, vtype='JOURNAL', narration=f"Sale of fixed asset: {asset.name}",
                         business=asset.business, source_module=SOURCE, source_ref=str(asset.id), user=user,
                         lines=lines)
        DepreciationLine.objects.create(asset=asset, month=on.replace(day=1), amount=p['part_month'], voucher=v)
        asset.sold_on, asset.sale_price, asset.sale_voucher = on, price, v
        asset.save(update_fields=['sold_on', 'sale_price', 'sale_voucher'])
    return v, p


def undo_sale(asset, user=None):
    if not asset.sold_on:
        raise ValidationError("This asset has not been sold.")
    first = asset.sold_on.replace(day=1)
    if DepreciationRun.objects.filter(business=asset.business, month__gte=first, voucher__is_reversed=False).exists():
        raise ValidationError("Depreciation has been posted since the sale. Undo those months first.")
    with transaction.atomic():
        reverse_voucher(asset.sale_voucher, user=user)
        asset.sold_on = asset.sale_price = asset.sale_voucher = None
        asset.save(update_fields=['sold_on', 'sale_price', 'sale_voucher'])
    return asset


# ───────────────────── the register ─────────────────────

def register(business, as_of=None):
    """Every asset as at a day: cost, written off, book value, and this financial year's depreciation."""
    as_of = as_of or timezone.localdate()
    fy_first, _ = fy_bounds(as_of, get_business(business).fy_start_month)
    rows = []
    for a in FixedAsset.objects.filter(business=business).select_related('asset_account', 'cost_centre'):
        if a.in_use_from > as_of:
            continue
        sold = bool(a.sold_on and a.sold_on <= as_of)
        written = depreciation_to(a, as_of)
        year = live_lines(a).filter(voucher__date__gte=fy_first, voucher__date__lte=as_of).aggregate(
            t=Sum('amount'))['t'] or ZERO
        rows.append({'asset': a, 'sold': sold, 'cost': ZERO if sold else a.cost,
                     'written_off': ZERO if sold else written, 'book_value': ZERO if sold else a.cost - written,
                     'this_year': year})
    return {'as_of': str(as_of), 'rows': rows,
            'totals': {k: sum((r[k] for r in rows), ZERO) for k in ('cost', 'written_off', 'book_value', 'this_year')}}

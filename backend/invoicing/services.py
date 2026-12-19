"""create_invoice / cancel_invoice — the one way apps make a sales invoice or a supplier bill.

    create_invoice(kind='SALE', business='layer', party=trader, date=d, lines=[
        {'description': 'Eggs — 10 trays', 'qty': 10, 'unit_label': 'trays', 'rate': 150,
         'account': 'EGGSALES'},
        {'description': 'Feed', 'item': feed, 'qty': 50, 'unit': kg, 'rate': 32, 'discount': 40,
         'account': 'FEEDSALES'},        # an item line moves stock too (stock=False to skip)
    ])

Sale: Dr the party (its control account) / Cr each line's income account. Bill: Dr each line's
account / Cr the party. Amount per line = qty × rate − discount.
"""
import datetime as dt
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from accounting import gst
from accounting.models import Account
from accounting.services.receivables import allocate
from accounting.services import check_credit, open_items, post_voucher, reverse_voucher
from accounting.services import businesses
from accounting.services.businesses import fy_of, get as get_business
from inventory.models import StockMovement
from inventory.services import record_movement, reverse_movements_for_voucher
from inventory.services.valuation import qty_on_hand

from .models import Invoice, InvoiceCounter, InvoiceLine

CENT = Decimal('0.01')


def D(v):
    return Decimal(str(v if v not in (None, '') else 0))


def _next_number(business, kind, day):
    settings = businesses.get(business)
    fy = fy_of(day, settings.fy_start_month)
    c, _ = InvoiceCounter.objects.select_for_update().get_or_create(business=business, kind=kind, fy=fy)
    c.last += 1
    c.save(update_fields=['last'])
    prefix = {'SALE': settings.invoice_prefix, 'BILL': settings.bill_prefix,
              'CRN': f"{settings.invoice_prefix}-CN", 'DBN': f"{settings.bill_prefix}-DN"}[kind]
    return f"{prefix}/{fy}/{c.last:04d}"


def prefix_in_use(business, field, prefix):
    """A new number prefix must not run into numbers already issued under it by another series."""
    kind = 'SALE' if field == 'invoice_prefix' else 'BILL'
    clash = Invoice.objects.filter(number__istartswith=f'{prefix}/').exclude(business=business.code, kind=kind)
    if clash.exists():
        return f"{prefix} already appears on other numbers (e.g. {clash.first().number})."
    return None


def _acc(a):
    return a if isinstance(a, Account) else Account.objects.get(code=a)


def _build_lines(lines):
    """(lines with their amounts worked out, subtotal, discount), or a plain-words refusal."""
    built, subtotal, discount = [], Decimal('0'), Decimal('0')
    for ln in lines:
        qty, rate, disc = D(ln.get('qty')), D(ln.get('rate')), D(ln.get('discount'))
        # Whole paise only: an unrounded discount made 3-decimal amounts that Postgres (2 decimals per
        # entry) then rounded one by one, which could leave a stored voucher unbalanced.
        disc = disc.quantize(CENT, rounding=ROUND_HALF_UP)
        if qty <= 0 or rate < 0 or disc < 0:
            raise ValidationError("Each line needs a quantity above 0, and a rate and discount of 0 or more.")
        gross = (qty * rate).quantize(CENT, rounding=ROUND_HALF_UP)
        amount = (gross - disc).quantize(CENT, rounding=ROUND_HALF_UP)
        if amount <= 0:
            raise ValidationError(f"{ln.get('description') or 'A line'}: the discount is more than the line.")
        if not (ln.get('description') or ln.get('item')):
            raise ValidationError("Each line needs a description or an item.")
        subtotal += gross
        discount += disc
        built.append({**ln, 'qty': qty, 'rate': rate, 'discount': disc, 'amount': amount, 'account': _acc(ln['account'])})
    return built, subtotal, discount


# Called as fn(invoice, event) with event 'created' or 'cancelled', for an app or plug-in (an e-invoice or e-way bill
# service) that wants to hear about a document. A hook may raise ValidationError on 'cancelled' to refuse the cancel.
DOCUMENT_HOOKS = []


def _tax_lines(*, side, business, party, date, built):
    """Work out GST on lines already built. side='OUT' for a sale, 'IN' for a bill. A sale carries tax only once the
    business is registered; a bill carries whatever the supplier charged, claimed if registered, else part of the cost.
    Returns the facts of the document; each line gets hsn, gst_rate, exempt, cgst, sgst, igst, claimed."""
    biz = get_business(business)
    registered = gst.registered_on(biz, date)
    intra = gst.is_intra(biz.state_code, party.state_code)
    charged = side == 'IN' or registered
    for ln in built:
        item = ln.get('item')
        exempt = ln['exempt'] if ln.get('exempt') is not None else bool(item and item.gst_exempt)
        rate = ln.get('gst_rate')
        if rate in (None, ''):
            # Tax on a bill follows what the supplier charged: a supplier with no GSTIN charges none, so the
            # item's rate is only the starting point for a registered supplier. A rate typed on the line wins.
            rate = item.gst_rate if item and (side == 'OUT' or party.gst_number) else 0
        rate = Decimal(str(rate))
        if rate not in [Decimal(r) for r in gst.RATES]:
            raise ValidationError(f"GST rate must be one of {', '.join(str(r) for r in gst.RATES)}%.")
        taxed = charged and not exempt
        c, sg, ig = gst.split_tax(ln['amount'], rate, intra) if taxed else (Decimal('0'),) * 3
        ln.update(hsn=ln.get('hsn') or (item.hsn if item else ''), gst_rate=rate if taxed else Decimal('0'),
                  exempt=bool(exempt), cgst=c, sgst=sg, igst=ig, claimed=side == 'IN' and registered and (c + sg + ig) > 0)
    return {'registered': registered, 'intra': intra, 'place': party.state_code or biz.state_code}


def _unclaimed(ln):
    """Tax on a bill line that is part of its cost (the business could not claim it)."""
    return Decimal('0') if ln['claimed'] else ln['cgst'] + ln['sgst'] + ln['igst']


def _document_money(built, subtotal, discount):
    """(tax total, the total the party owes or is owed, round-off). A document that carries tax is rounded to the
    whole rupee; one that doesn't is left exactly as it adds up."""
    tax = sum((ln['cgst'] + ln['sgst'] + ln['igst'] for ln in built), Decimal('0'))
    grand = subtotal - discount + tax
    total, ro = gst.round_to_rupee(grand) if tax > 0 else (grand, Decimal('0'))
    return tax, total, ro


def _tax_voucher_lines(kind, built, ro):
    """The extra voucher lines for tax and round-off. kind: SALE, BILL, CRN or DBN."""
    if not any(ln['cgst'] + ln['sgst'] + ln['igst'] for ln in built) and not ro:
        return []
    ledgers = gst.ensure_ledgers()
    out = []
    for head in ('cgst', 'sgst', 'igst'):
        if kind in ('SALE', 'CRN'):
            amount = sum((ln[head] for ln in built), Decimal('0'))
            if amount:
                out.append({'account': ledgers[gst.OUTPUT[head]], 'credit' if kind == 'SALE' else 'debit': amount})
        else:
            amount = sum((ln[head] for ln in built if ln['claimed']), Decimal('0'))
            if amount:
                out.append({'account': ledgers[gst.INPUT[head]], 'debit' if kind == 'BILL' else 'credit': amount})
    if ro:
        # Our side: a sale's party line is a debit, so extra owed (ro > 0) is income; a bill's is a credit, so it is cost.
        credit_side = kind in ('SALE', 'DBN') if ro > 0 else kind in ('BILL', 'CRN')
        out.append({'account': ledgers[gst.ROUNDOFF], 'credit' if credit_side else 'debit': abs(ro)})
    return out


@transaction.atomic
def create_invoice(*, kind, business, party, date, lines, user=None, ref_no='', note='',
                   source_module='', source_ref='', narration='', allow_over_limit=False, check_limit=True, reverse_charge=False):
    if reverse_charge:
        raise ValidationError("Reverse charge isn't supported yet.")
    if kind not in ('SALE', 'BILL'):
        raise ValidationError("Kind is SALE or BILL.")
    businesses.require(business)
    if isinstance(date, str):
        try:
            date = dt.date.fromisoformat(date)
        except ValueError:
            raise ValidationError("Date should be YYYY-MM-DD.")
    if date is None:
        raise ValidationError("A date is needed.")
    if not lines:
        raise ValidationError("An invoice needs at least one line.")
    built, subtotal, discount = _build_lines(lines)
    facts = _tax_lines(side='OUT' if kind == 'SALE' else 'IN', business=business, party=party, date=date, built=built)
    tax_total, total, round_off = _document_money(built, subtotal, discount)
    if kind == 'SALE' and check_limit:
        check_credit(party, total, allow_over=allow_over_limit)

    number = _next_number(business, kind, date)
    by_account = {}                                     # one voucher line per account and cost centre
    for b in built:
        k = (b['account'], b.get('cost_centre'))
        by_account[k] = by_account.get(k, Decimal('0')) + b['amount'] + (_unclaimed(b) if kind == 'BILL' else 0)
    ctrl = party.control_account
    extra = _tax_voucher_lines(kind, built, round_off)
    if kind == 'SALE':
        vlines = [{'account': ctrl, 'party': party, 'debit': total}] + \
                 [{'account': a, 'cost_centre': cc, 'credit': amt} for (a, cc), amt in by_account.items()] + extra
    else:
        vlines = [{'account': a, 'cost_centre': cc, 'debit': amt} for (a, cc), amt in by_account.items()] + extra + \
                 [{'account': ctrl, 'party': party, 'credit': total}]
    v = post_voucher(date=date, vtype='SALE' if kind == 'SALE' else 'PURCHASE',
                     narration=narration or f"{number} {party.name}", lines=vlines, business=business,
                     source_module=source_module or 'invoicing', source_ref=source_ref or number, user=user)
    days = party.credit_days
    inv = Invoice.objects.create(
        kind=kind, number=number, business=business, party=party, date=date,
        due_date=date + timedelta(days=days) if days is not None else None, ref_no=ref_no,
        subtotal=subtotal, discount=discount, total=total, note=note, voucher=v,
        tax_total=tax_total, round_off=round_off, place_of_supply=facts['place'], intra_state=facts['intra'],
        registered=facts['registered'],
        supply=('TAX_INVOICE' if facts['registered'] and any(not b['exempt'] for b in built) else 'BILL_OF_SUPPLY')
        if kind == 'SALE' else '',
        source_module=source_module, source_ref=source_ref, created_by=user)
    for b in built:
        item = b.get('item')
        unit = b.get('unit') or (item.base_unit if item else None)
        InvoiceLine.objects.create(
            invoice=inv, item=item, description=b.get('description') or item.name, qty=b['qty'], unit=unit,
            unit_label=b.get('unit_label') or (unit.symbol if unit else ''), rate=b['rate'],
            discount=b['discount'], amount=b['amount'], account=b['account'], cost_centre=b.get('cost_centre'),
            hsn=b['hsn'], gst_rate=b['gst_rate'], exempt=b['exempt'], cgst=b['cgst'], sgst=b['sgst'], igst=b['igst'],
            claimed=b['claimed'])
        if item and b.get('stock', True):
            record_movement(item=item, mtype='SALE_OUT' if kind == 'SALE' else 'PURCHASE_IN', qty=b['qty'],
                            unit=unit, date=date, business=business, voucher=v,
                            source_module=source_module or 'invoicing', source_ref=number,
                            value=(b['amount'] + _unclaimed(b)) if kind == 'BILL' else None)
    for hook in DOCUMENT_HOOKS:
        hook(inv, 'created')
    return inv


# ───────────────────── credit and debit notes (B3) ─────────────────────

NOTES = {'CRN': {'against_kind': 'SALE', 'vtype': 'CREDIT_NOTE', 'side': 'receivable', 'movement': 'SALE_RETURN',
                 'original': 'SALE_OUT', 'name': 'credit note'},
         'DBN': {'against_kind': 'BILL', 'vtype': 'DEBIT_NOTE', 'side': 'payable', 'movement': 'PURCH_RETURN',
                 'original': 'PURCHASE_IN', 'name': 'debit note'}}


def _already_taken_back(line):
    """(qty, amount, cgst, sgst, igst) of this invoice line already taken back by live notes."""
    rows = list(line.returns.filter(invoice__voucher__is_reversed=False))
    return tuple(sum((getattr(r, f) for r in rows), Decimal('0')) for f in ('qty', 'amount', 'cgst', 'sgst', 'igst'))


def _note_tax(built, origins, side, business, party, date, against):
    """GST on a note's lines. A line against an original line reverses that line's tax in proportion to the amount
    taken back (the note that takes the last of it takes the remainder, so a full return reverses it exactly);
    a free-standing line is taxed as a new one would be."""
    free = [b for b, o in zip(built, origins) if o is None]
    facts = _tax_lines(side=side, business=business, party=party, date=date, built=free) if free else {}
    running = {}
    for b, orig in zip(built, origins):
        if orig is None:
            continue
        _, amt_back, *tax_back = running.get(orig.id) or _already_taken_back(orig)
        shares = []
        last = amt_back + b['amount'] >= orig.amount - gst.CENT
        for field, before in zip(('cgst', 'sgst', 'igst'), tax_back):
            whole = getattr(orig, field)
            shares.append(max(whole - before, Decimal('0')) if last else
                          min(gst.money(whole * b['amount'] / orig.amount), max(whole - before, Decimal('0'))))
        b.update(hsn=orig.hsn, gst_rate=orig.gst_rate, exempt=orig.exempt, cgst=shares[0], sgst=shares[1], igst=shares[2],
                 claimed=orig.claimed)
        running[orig.id] = (Decimal('0'), amt_back + b['amount'], *(t + s_ for t, s_ in zip(tax_back, shares)))
    inv = against
    return {'registered': inv.registered if inv else facts.get('registered', False),
            'intra': inv.intra_state if inv else facts.get('intra', True),
            'place': inv.place_of_supply if inv else facts.get('place', '')}


def _fill_from_original(against, ln):
    """A note line that names a line of the invoice it reduces takes its item, account, cost centre and rate from
    it, and may not take back more than is left of it."""
    orig = InvoiceLine.objects.filter(id=ln['against_line'], invoice=against).first()
    if orig is None:
        raise ValidationError(f"That line isn't on {against.number}.")
    out = {**ln}
    for key, value in (('item', orig.item), ('unit', orig.unit), ('account', orig.account),
                       ('cost_centre', orig.cost_centre), ('description', orig.description),
                       ('unit_label', orig.unit_label)):
        if not out.get(key):
            out[key] = value
    if out.get('rate') in (None, ''):
        out['rate'] = (orig.amount / orig.qty).quantize(Decimal('0.0001'))      # what was really charged per unit
    return out, orig


def _original_unit_cost(against, item, movement_type):
    """Cost per base unit of what moved on the original invoice, or None when it can't be told."""
    rows = StockMovement.objects.filter(voucher=against.voucher, item=item, type=movement_type)
    qty = sum((r.qty_in_base + r.qty_out_base for r in rows), Decimal('0'))
    value = sum((r.value for r in rows), Decimal('0'))
    return value / qty if qty else None


@transaction.atomic
def create_note(*, kind, date, lines, against=None, business=None, party=None, user=None, note='', ref_no=''):
    """A credit note (`kind='CRN'`: a sale is reduced) or a debit note (`'DBN'`: a purchase is reduced).

    With `against` (the invoice or bill), each line may name `against_line` and takes its item, account and cost
    centre from it; what is taken back can't pass what that line holds, notes before this one counted. The note is
    set against that bill, so what is due on it falls. Stock comes back (credit) or goes back to the supplier
    (debit) at what it cost, unless a line says `stock=False` (a money-only allowance)."""
    spec = NOTES.get(kind)
    if spec is None:
        raise ValidationError("Kind is CRN (credit note) or DBN (debit note).")
    if against is not None:
        # Lock the invoice's lines so two notes made at the same moment can't both take back the same goods.
        list(InvoiceLine.objects.select_for_update().filter(invoice=against).order_by('id'))
        if against.kind != spec['against_kind']:
            raise ValidationError(f"A {spec['name']} is made against a {'sales invoice' if kind == 'CRN' else 'supplier bill'}.")
        if against.cancelled:
            raise ValidationError(f"{against.number} is cancelled.")
        if business and business != against.business:
            raise ValidationError(f"{against.number} belongs to another business.")
        business, party = against.business, against.party
    if not business or party is None:
        raise ValidationError("Say which invoice it is against, or the business and party.")
    businesses.require(business)
    if party.business != business:
        raise ValidationError("That party belongs to another business.")
    if isinstance(date, str):
        try:
            date = dt.date.fromisoformat(date)
        except ValueError:
            raise ValidationError("Date should be YYYY-MM-DD.")
    if not lines:
        raise ValidationError(f"A {spec['name']} needs at least one line.")
    if against is not None and date < against.date:
        raise ValidationError(f"A {spec['name']} can't be dated before {against.number} ({against.date:%d %b %Y}).")
    prepared, origins = [], []
    for ln in lines:
        orig = None
        if against is not None and ln.get('against_line'):
            ln, orig = _fill_from_original(against, ln)
        elif not ln.get('account'):
            raise ValidationError("Each line needs the ledger it comes off, or the line of the invoice it takes back.")
        prepared.append(ln)
        origins.append(orig)
    built, subtotal, discount = _build_lines(prepared)
    # What each original line can still give back, with this note's own lines counted together.
    asking = {}
    for b, orig in zip(built, origins):
        if orig is None:
            continue
        q, a = asking.get(orig.id, (Decimal('0'), Decimal('0')))
        asking[orig.id] = (q + b['qty'], a + b['amount'])
    for line_id, (q, a) in asking.items():
        orig = InvoiceLine.objects.get(id=line_id)
        taken_q, taken_a, *_ = _already_taken_back(orig)
        if q + taken_q > orig.qty or a + taken_a > orig.amount + CENT:
            raise ValidationError(f"{orig.description}: only {orig.qty - taken_q:.3f} (₹{orig.amount - taken_a:,.2f}) is left to take back.")
    facts = _note_tax(built, origins, 'OUT' if kind == 'CRN' else 'IN', business, party, date, against)
    tax_total, total, round_off = _document_money(built, subtotal, discount)

    number = _next_number(business, kind, date)
    by_account = {}
    for b in built:
        k = (b['account'], b.get('cost_centre'))
        by_account[k] = by_account.get(k, Decimal('0')) + b['amount'] + (_unclaimed(b) if kind == 'DBN' else 0)
    ctrl = party.control_account
    extra = _tax_voucher_lines(kind, built, round_off)
    if kind == 'CRN':
        vlines = [{'account': a, 'cost_centre': cc, 'debit': amt} for (a, cc), amt in by_account.items()] + extra + \
                 [{'account': ctrl, 'party': party, 'credit': total}]
    else:
        vlines = [{'account': ctrl, 'party': party, 'debit': total}] + \
                 [{'account': a, 'cost_centre': cc, 'credit': amt} for (a, cc), amt in by_account.items()] + extra
    v = post_voucher(date=date, vtype=spec['vtype'], narration=f"{number} {party.name}", lines=vlines,
                     business=business, source_module='invoicing.note', source_ref=number, user=user)
    inv = Invoice.objects.create(
        kind=kind, number=number, business=business, party=party, date=date, ref_no=ref_no, subtotal=subtotal,
        discount=discount, total=total, note=note, voucher=v, against=against, source_module='invoicing.note',
        source_ref=number, created_by=user, tax_total=tax_total, round_off=round_off, registered=facts['registered'],
        intra_state=facts['intra'], place_of_supply=facts['place'])
    for b, orig in zip(built, origins):
        item = b.get('item')
        unit = b.get('unit') or (item.base_unit if item else None)
        InvoiceLine.objects.create(
            invoice=inv, item=item, description=b.get('description') or item.name, qty=b['qty'], unit=unit,
            unit_label=b.get('unit_label') or (unit.symbol if unit else ''), rate=b['rate'], discount=b['discount'],
            amount=b['amount'], account=b['account'], cost_centre=b.get('cost_centre'), against_line=orig,
            hsn=b['hsn'], gst_rate=b['gst_rate'], exempt=b['exempt'], cgst=b['cgst'], sgst=b['sgst'], igst=b['igst'],
            claimed=b['claimed'])
        if item and b.get('stock', True):
            sm = record_movement(item=item, mtype=spec['movement'], qty=b['qty'], unit=unit, date=date,
                                 business=business, voucher=v, source_module='invoicing.note', source_ref=number)
            unit_cost = _original_unit_cost(against, item, spec['original']) if against is not None else None
            if unit_cost is not None:
                sm.value = (unit_cost * (sm.qty_in_base + sm.qty_out_base)).quantize(CENT, rounding=ROUND_HALF_UP)
                sm.save(update_fields=['value'])
            if kind == 'DBN' and qty_on_hand(item, business) < 0:
                raise ValidationError(f"Only {qty_on_hand(item, business) + sm.qty_out_base:.3f} of {item.name} is in stock to send back.")
    if against is not None:
        due = next((x['due'] for x in open_items(party, spec['side'])['bills'] if x['voucher_id'] == against.voucher_id),
                   Decimal('0'))
        if min(total, due) > 0:
            allocate(payment=v, party=party, against=[{'bill': against.voucher_id, 'amount': min(total, due)}],
                     side=spec['side'], user=user)
    return inv


def create_credit_note(**kw):
    return create_note(kind='CRN', **kw)


def create_debit_note(**kw):
    return create_note(kind='DBN', **kw)


# An app whose own records hang off an invoice's voucher registers how to undo them all:
# {source_module prefix: fn(voucher, user)} — e.g. Layer's egg sale (layer_farm/apps.py).
CANCEL_HOOKS = {}


@transaction.atomic
def cancel_invoice(inv, user=None):
    """Reverse the invoice's stock and money (through the app that made it, when it registered a
    hook). The number stays used, shown as cancelled."""
    if inv.cancelled:
        raise ValidationError(f"{inv.number} is already cancelled.")
    for hook in DOCUMENT_HOOKS:
        hook(inv, 'cancelled')
    live = [n.number for n in inv.notes.select_related('voucher') if not n.cancelled]
    if live:
        raise ValidationError(f"{inv.number} has {', '.join(live)} against it. Cancel that first.")
    for prefix, fn in CANCEL_HOOKS.items():
        if inv.source_module.startswith(prefix):
            return fn(inv.voucher, user)
    reverse_movements_for_voucher(inv.voucher)
    return reverse_voucher(inv.voucher, user=user)


def paid_status(invoices):
    """{invoice id: {'due': x, 'status': 'paid'|'part'|'unpaid'|'cancelled'}} for a list of invoices,
    from the party's open bills (C10)."""
    out, cache = {}, {}
    for inv in invoices:
        if inv.cancelled:
            out[inv.id] = {'due': Decimal('0'), 'status': 'cancelled'}
            continue
        if inv.kind in ('CRN', 'DBN'):                    # a note is not a bill: nothing is "due" on it
            out[inv.id] = {'due': Decimal('0'), 'status': 'note'}
            continue
        side = 'receivable' if inv.kind == 'SALE' else 'payable'
        key = (inv.party_id, side)
        if key not in cache:
            cache[key] = {b['voucher_id']: b['due'] for b in open_items(inv.party, side)['bills']}
        due = cache[key].get(inv.voucher_id, Decimal('0'))
        out[inv.id] = {'due': due, 'status': 'paid' if due <= 0 else ('part' if due < inv.total else 'unpaid')}
    return out


def invoice_text(inv, business_name):
    """WhatsApp text of an invoice: number, lines, total and what the party owes in all."""
    head = {'SALE': 'Invoice', 'BILL': 'Bill', 'CRN': 'Credit note', 'DBN': 'Debit note'}[inv.kind]
    lines = [f"*{business_name}*", f"Namaste {inv.party.name},", f"{head} {inv.number} — {inv.date:%d %b %Y}"]
    for ln in inv.lines.all():
        unit = f" {ln.unit_label}" if ln.unit_label else ""
        lines.append(f"• {ln.description}: {ln.qty.normalize():f}{unit} × ₹{ln.rate.normalize():f}"
                     + (f" − ₹{ln.discount:,.0f}" if ln.discount else "") + f" = ₹{ln.amount:,.0f}")
    lines.append(f"*Total: ₹{inv.total:,.0f}*")
    if inv.due_date:
        lines.append(f"Due by {inv.due_date:%d %b %Y}")
    if inv.kind in ('SALE', 'CRN'):
        owes = open_items(inv.party, 'receivable')['total']
        lines.append(f"Total balance with us: ₹{owes:,.0f}")
    lines.append("Thank you!")
    return "\n".join(lines)


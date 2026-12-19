"""GST reports read from the invoice lines (C9). Lives in invoicing because accounting never sees invoices."""
import datetime
from collections import defaultdict
from decimal import Decimal

from .models import Invoice, InvoiceLine

D = Decimal


def purchases_gst(business, date_from=None, date_to=None):
    """GST paid on purchases, by month, supplier and rate: what was claimed (registered) and what went into cost (not).
    Debit notes subtract; cancelled bills and notes are left out."""
    qs = (InvoiceLine.objects.filter(invoice__business=business, invoice__kind__in=('BILL', 'DBN'))
          .select_related('invoice', 'invoice__party', 'invoice__voucher'))
    if date_from:
        qs = qs.filter(invoice__date__gte=date_from)
    if date_to:
        qs = qs.filter(invoice__date__lte=date_to)
    rows = defaultdict(lambda: {'taxable': D('0'), 'cgst': D('0'), 'sgst': D('0'), 'igst': D('0'), 'claimed': D('0'), 'in_cost': D('0')})
    for ln in qs:
        inv = ln.invoice
        if inv.cancelled:
            continue
        sign = -1 if inv.kind == 'DBN' else 1
        tax = ln.cgst + ln.sgst + ln.igst
        if not tax:
            continue
        key = (inv.date.strftime('%Y-%m'), inv.party_id, inv.party.name, ln.gst_rate)
        r = rows[key]
        r['taxable'] += sign * ln.amount
        for h in ('cgst', 'sgst', 'igst'):
            r[h] += sign * getattr(ln, h)
        r['claimed' if ln.claimed else 'in_cost'] += sign * tax
    out = [{'month': k[0], 'party': k[1], 'party_name': k[2], 'rate': k[3], **{h: v for h, v in r.items()}}
           for k, r in sorted(rows.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][3]))]
    totals = {h: sum((r[h] for r in out), D('0')) for h in ('taxable', 'cgst', 'sgst', 'igst', 'claimed', 'in_cost')}
    return {'business': business, 'from': date_from, 'to': date_to, 'rows': out, 'totals': totals}


# ─── GSTR-1 and GSTR-3B summaries ───
# Only documents made under the registered treatment (dated from the day GST was switched on) belong in a return.
# Credit notes count against sales and debit notes against bills. Cancelled documents are left out.

HEADS = ('cgst', 'sgst', 'igst')
LARGE_B2C = D('250000')            # an inter-state sale to someone with no GSTIN is reported invoice by invoice above this


def _lines(business, kinds, date_from, date_to):
    qs = (InvoiceLine.objects.filter(invoice__business=business, invoice__kind__in=kinds, invoice__registered=True)
          .select_related('invoice', 'invoice__party', 'invoice__against'))
    if date_from:
        qs = qs.filter(invoice__date__gte=date_from)
    if date_to:
        qs = qs.filter(invoice__date__lte=date_to)
    return [ln for ln in qs.order_by('invoice__date', 'invoice__id', 'id') if not ln.invoice.cancelled]


def _zero():
    return {'taxable': D('0'), 'cgst': D('0'), 'sgst': D('0'), 'igst': D('0')}


def _add(row, ln, sign=1):
    row['taxable'] += sign * ln.amount
    for h in HEADS:
        row[h] += sign * getattr(ln, h)


def gstr1(business, date_from=None, date_to=None):
    """Outward supplies: B2B by GSTIN, B2C large and small, credit notes, exempt / nil-rated, HSN summary."""
    b2b, b2c_large, small, notes, hsn = {}, {}, {}, {}, {}
    exempt, nil = _zero(), _zero()
    no_state = set()
    for ln in _lines(business, ('SALE', 'CRN'), date_from, date_to):
        inv, p = ln.invoice, ln.invoice.party
        sign = -1 if inv.kind == 'CRN' else 1
        if not p.state_code:
            no_state.add(inv.number)
        if ln.exempt:
            _add(exempt, ln, sign)
        elif ln.gst_rate == 0:
            _add(nil, ln, sign)
        key = (ln.hsn, ln.gst_rate)
        _add(hsn.setdefault(key, {'hsn': ln.hsn, 'rate': ln.gst_rate, 'qty': D('0'), **_zero()}), ln, sign)
        hsn[key]['qty'] += sign * ln.qty
        if inv.kind == 'CRN':
            row = notes.setdefault((inv.number, ln.gst_rate), {
                'number': inv.number, 'date': inv.date, 'against': inv.against.number if inv.against else '',
                'gstin': p.gst_number, 'party': p.name, 'rate': ln.gst_rate, **_zero()})
            _add(row, ln)
        elif p.gst_number:
            row = b2b.setdefault((inv.number, ln.gst_rate), {
                'number': inv.number, 'date': inv.date, 'gstin': p.gst_number, 'party': p.name,
                'place_of_supply': inv.place_of_supply, 'rate': ln.gst_rate, 'invoice_total': inv.total, **_zero()})
            _add(row, ln)
        elif not inv.intra_state and inv.total > LARGE_B2C:
            row = b2c_large.setdefault((inv.number, ln.gst_rate), {
                'number': inv.number, 'date': inv.date, 'place_of_supply': inv.place_of_supply, 'rate': ln.gst_rate,
                'invoice_total': inv.total, **_zero()})
            _add(row, ln)
        else:
            row = small.setdefault((inv.place_of_supply, ln.gst_rate), {
                'place_of_supply': inv.place_of_supply, 'rate': ln.gst_rate, **_zero()})
            _add(row, ln)

    def ordered(d):
        return [r for _, r in sorted(d.items(), key=lambda kv: tuple(str(x) for x in kv[0]))]
    sections = {'b2b': ordered(b2b), 'b2c_large': ordered(b2c_large), 'b2c_small': ordered(small),
                'credit_notes': ordered(notes), 'hsn': ordered(hsn)}
    totals = _zero()
    for r in sections['b2b'] + sections['b2c_large'] + sections['b2c_small'] + sections['credit_notes']:
        sign = -1 if 'against' in r else 1
        for k in totals:
            totals[k] += sign * r[k]
    return {'business': business, 'from': date_from, 'to': date_to, **sections, 'exempt': exempt, 'nil_rated': nil,
            'totals': totals, 'missing_state': sorted(no_state)}


def gstr3b(business, date_from=None, date_to=None):
    """3.1 outward supplies, 4 input tax credit, and the tax payable once credit is set off."""
    from accounting.services import gst_setoff
    out, exempt_out, itc, exempt_in = _zero(), _zero(), _zero(), _zero()
    for ln in _lines(business, ('SALE', 'CRN'), date_from, date_to):
        sign = -1 if ln.invoice.kind == 'CRN' else 1
        _add(exempt_out if (ln.exempt or ln.gst_rate == 0) else out, ln, sign)
    for ln in _lines(business, ('BILL', 'DBN'), date_from, date_to):
        sign = -1 if ln.invoice.kind == 'DBN' else 1
        if ln.claimed:
            _add(itc, ln, sign)
        elif ln.exempt or ln.gst_rate == 0:
            _add(exempt_in, ln, sign)
    # What is owed and in hand when the period starts, from the books; the period's own tax is added on top.
    opening = gst_setoff.balances(business, date_from - datetime.timedelta(days=1)) if date_from else \
        {'out': {h: D('0') for h in HEADS}, 'in': {h: D('0') for h in HEADS}}
    owed = {h: opening['out'][h] + out[h] for h in HEADS}
    credit = {h: opening['in'][h] + itc[h] for h in HEADS}
    moves, to_pay, carried = gst_setoff.plan(owed, credit)
    return {'business': business, 'from': date_from, 'to': date_to,
            'outward_taxable': out, 'outward_exempt_nil': exempt_out, 'inward_exempt_nil': exempt_in, 'itc': itc,
            'opening_owed': opening['out'], 'opening_credit': opening['in'],
            'set_off': [{'from': s, 'to': t, 'amount': a} for s, t, a in moves],
            'tax_payable': to_pay, 'credit_carried_forward': carried}

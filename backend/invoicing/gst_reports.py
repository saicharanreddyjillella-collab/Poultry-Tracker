"""GST reports read from the invoice lines (C9). Lives in invoicing because accounting never sees invoices."""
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

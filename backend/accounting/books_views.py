"""The core reports with drill-down (B6). Anyone with a role in the business may read them: ?business=, dates, and
&download=xlsx for Excel (PDF is the browser's print of the same screen)."""
from datetime import date

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .exports import workbook_response
from .models import Account, Voucher
from .params import business_param
from .services import books


def _need_business(request):
    biz = business_param(request)
    if not biz:
        return None, Response({'detail': 'business is needed.'}, status=400)
    return biz, None


def _day(request, name, default=None):
    v = request.query_params.get(name)
    try:
        return date.fromisoformat(v) if v else default
    except ValueError:
        return default


def _xlsx(request):
    return request.query_params.get('download') == 'xlsx'


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trial_balance(request):
    biz, bad = _need_business(request)
    if bad:
        return bad
    r = books.trial_balance(biz, _day(request, 'from'), _day(request, 'to'))
    if _xlsx(request):
        cols = ('open', 'dr', 'cr', 'close')
        rows = books.flatten(r['nodes'], cols) + [['Total', *[r['total'][c] for c in cols]]]
        return workbook_response(f'Trial balance {biz}.xlsx', [('Trial balance', ['Name', 'Opening', 'Debit', 'Credit', 'Closing'], rows)])
    return Response(r)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def balance_sheet(request):
    biz, bad = _need_business(request)
    if bad:
        return bad
    r = books.balance_sheet(biz, _day(request, 'as_of'))
    if _xlsx(request):
        rows = (books.flatten(r['liabilities'], ('amount',)) + [['Total liabilities', r['total_liabilities']], []]
                + books.flatten(r['assets'], ('amount',)) + [['Total assets', r['total_assets']]])
        return workbook_response(f'Balance sheet {biz}.xlsx', [('Balance sheet', ['Name', 'Amount'], rows)])
    return Response(r)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def pnl(request):
    biz, bad = _need_business(request)
    if bad:
        return bad
    today = timezone.localdate()
    r = books.pnl(biz, _day(request, 'from', today.replace(month=1, day=1)), _day(request, 'to', today))
    if _xlsx(request):
        t, b = r['trading'], r['below']
        rows = ([['Sales and income']] + books.flatten(t['revenue'], ('amount',)) + [['Total', t['revenue_total']],
                ['Opening stock', t['opening_stock']]] + books.flatten(t['purchases'], ('amount',))
                + [['Closing stock', t['closing_stock']], ['Cost of goods sold', t['cogs']], ['Gross profit', t['gross_profit']], [],
                   ['Expenses']] + books.flatten(b['expenses'], ('amount',)) + [['Total expenses', b['expenses_total']], ['Other income']]
                + books.flatten(b['other_income'], ('amount',)) + [['Net profit', r['net_profit']]])
        return workbook_response(f'Profit and loss {biz}.xlsx', [('Profit and loss', ['Name', 'Amount'], rows)])
    return Response(r)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def day_book(request):
    biz, bad = _need_business(request)
    if bad:
        return bad
    today = timezone.localdate()
    r = books.day_book(biz, _day(request, 'from', today), _day(request, 'to', today), request.query_params.get('type') or None,
                       limit=100000 if _xlsx(request) else 1000)
    if _xlsx(request):
        rows = [[v['date'], v['type'], v['narration'], e['account_name'], e['party'] or '', e['debit'], e['credit']]
                for v in r['rows'] for e in v['entries']]
        return workbook_response(f'Day book {biz}.xlsx', [('Day book', ['Date', 'Type', 'Narration', 'Ledger', 'Party', 'Debit', 'Credit'], rows)])
    return Response(r)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def bank_books(request):
    biz, bad = _need_business(request)
    if bad:
        return bad
    today = timezone.localdate()
    r = books.bank_books(biz, _day(request, 'from', today.replace(day=1)), _day(request, 'to', today))
    if _xlsx(request):
        sheets = [(b['name'], ['Date', 'Type', 'Party', 'Narration', 'In', 'Out', 'Balance'],
                   [['', '', '', 'Opening', '', '', b['opening']]] + [[x['date'], x['type'], x['party'] or '', x['narration'],
                                                                        x['debit'], x['credit'], x['balance']] for x in b['rows']])
                  for b in r['books']] or [('Cash and bank', ['Nothing'], [])]
        return workbook_response(f'Cash and bank books {biz}.xlsx', sheets)
    return Response(r)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def ledger(request, account_id):
    biz, bad = _need_business(request)
    if bad:
        return bad
    acc = get_object_or_404(Account, id=account_id)
    if acc.business not in (biz, 'common'):
        return Response({'detail': 'That ledger belongs to another business.'}, status=404)
    r = books.ledger_book(acc, biz, _day(request, 'from'), _day(request, 'to'))
    if _xlsx(request):
        rows = [['', '', '', 'Opening', '', '', r['opening']]] + [[x['date'], x['type'], x['party'] or '', x['narration'], x['debit'],
                                                                   x['credit'], x['balance']] for x in r['rows']]
        return workbook_response(f'{acc.name} {biz}.xlsx', [(acc.name, ['Date', 'Type', 'Party', 'Narration', 'Debit', 'Credit', 'Balance'], rows)])
    return Response(r)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def voucher(request, voucher_id):
    biz, bad = _need_business(request)
    if bad:
        return bad
    v = get_object_or_404(Voucher, id=voucher_id, business=biz)
    return Response(books.voucher_detail(v))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def outstandings(request):
    biz, bad = _need_business(request)
    if bad:
        return bad
    r = books.outstandings(biz, _day(request, 'as_of'))
    if _xlsx(request):
        sheets = []
        for side in ('receivable', 'payable'):
            rows = r[side]['rows']
            keys = [k for k in (rows[0].keys() if rows else []) if not isinstance(rows[0][k], (dict, list))]
            sheets.append((side.title(), keys, [[x[k] for k in keys] for x in rows]))
        return workbook_response(f'Outstandings {biz}.xlsx', [s for s in sheets if s[1]] or [('Outstandings', ['Nothing'], [])])
    return Response(r)

"""Fixed assets and monthly depreciation (G1). Anyone with a role in the business may look; only the owner changes."""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Account, CostCentre, DepreciationRun, FixedAsset, Party
from .params import business_param
from .services import assets
from .views import _owner_only


def _business(request):
    code = business_param(request) or (request.data.get('business') if request.method != 'GET' else None)
    if not code:
        raise DRFValidationError({'business': 'A business is needed.'})
    return code


def _refused(e):
    return Response({'error': ' '.join(e.messages)}, status=400)


def _date(value, what):
    day = parse_date(str(value or ''))
    if not day:
        raise ValidationError(f"Enter {what} as a date (YYYY-MM-DD).")
    return day


def _asset_row(a, row=None):
    row = row or {}
    return {'id': a.id, 'name': a.name, 'asset_account': a.asset_account.code, 'asset_account_name': a.asset_account.name,
            'cost': a.cost, 'in_use_from': a.in_use_from, 'charge_from': a.charge_from, 'method': a.method,
            'rate': a.rate, 'residual': a.residual, 'opening_depreciation': a.opening_depreciation,
            'cost_centre': a.cost_centre_id, 'cost_centre_name': a.cost_centre.name if a.cost_centre else '',
            'notes': a.notes, 'sold_on': a.sold_on, 'sale_price': a.sale_price,
            'written_off': row.get('written_off'), 'book_value': row.get('book_value'), 'this_year': row.get('this_year'),
            'sold': row.get('sold', bool(a.sold_on)), 'can_remove': not a.lines.filter(voucher__is_reversed=False).exists()}


def _register(business, as_of=None):
    reg = assets.register(business, as_of)
    return {'as_of': reg['as_of'], 'assets': [_asset_row(r['asset'], r) for r in reg['rows']], 'totals': reg['totals']}


def _paid_from(business, raw):
    raw = raw or {}
    kind = raw.get('kind')
    if kind == 'account':
        return {'account': raw.get('account')}
    if kind == 'party':
        return {'party': get_object_or_404(Party, id=raw.get('party'), business=business)}
    if kind in ('opening', 'existing'):
        return {kind: True}
    return {}


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def fixed_assets(request):
    business = _business(request)
    if request.method == 'GET':
        as_of = _date(request.query_params['as_of'], 'the date') if request.query_params.get('as_of') else None
        try:
            return Response(_register(business, as_of))
        except ValidationError as e:
            return _refused(e)
    _owner_only(request, 'fixed assets')
    data = request.data
    try:
        centre = get_object_or_404(CostCentre, id=data['cost_centre']) if data.get('cost_centre') else None
        a = assets.create_asset(
            business=business, name=data.get('name', ''), asset_account=data.get('asset_account'),
            cost=data.get('cost') or 0, in_use_from=_date(data.get('in_use_from'), 'the date it went into use'),
            charge_from=_date(data['charge_from'], 'the day charging starts') if data.get('charge_from') else None,
            method=data.get('method'), rate=data.get('rate') or 0, residual=data.get('residual') or 0,
            opening_depreciation=data.get('opening_depreciation') or 0, cost_centre=centre,
            notes=data.get('notes', ''), paid_from=_paid_from(business, data.get('paid_from')), user=request.user)
    except (ValidationError, ArithmeticError) as e:
        return _refused(e) if isinstance(e, ValidationError) else Response({'error': 'Check the amounts.'}, status=400)
    return Response(_asset_row(a, {'written_off': a.opening_depreciation, 'book_value': a.cost - a.opening_depreciation,
                                   'this_year': 0}), status=201)


@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def fixed_asset(request, asset_id):
    asset = get_object_or_404(FixedAsset, id=asset_id)
    _owner_only(request, 'fixed assets')
    try:
        if request.method == 'DELETE':
            assets.remove_asset(asset, user=request.user)
            return Response(status=204)
        data = request.data
        centre = False
        if 'cost_centre' in data:
            centre = get_object_or_404(CostCentre, id=data['cost_centre']) if data['cost_centre'] else None
        assets.update_asset(asset, name=data.get('name'), cost_centre=centre, rate=data.get('rate'),
                            method=data.get('method'), residual=data.get('residual'), notes=data.get('notes'))
    except ValidationError as e:
        return _refused(e)
    return Response(_asset_row(asset))


def _sale_args(request, asset):
    data = request.data
    on = _date(data.get('date'), 'the sale date')
    party = get_object_or_404(Party, id=data['party'], business=asset.business) if data.get('party') else None
    return on, data.get('price') or 0, data.get('received_in') or None, party


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def sell_preview(request, asset_id):
    asset = get_object_or_404(FixedAsset, id=asset_id)
    _owner_only(request, 'fixed assets')
    try:
        on, price, _, _ = _sale_args(request, asset)
        return Response(assets.sale_preview(asset, on, price))
    except ValidationError as e:
        return _refused(e)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def sell(request, asset_id):
    asset = get_object_or_404(FixedAsset, id=asset_id)
    _owner_only(request, 'fixed assets')
    try:
        on, price, received_in, party = _sale_args(request, asset)
        _, p = assets.sell_asset(asset, on=on, price=price, received_in=received_in, party=party, user=request.user)
    except ValidationError as e:
        return _refused(e)
    return Response(p, status=201)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def undo_sale(request, asset_id):
    asset = get_object_or_404(FixedAsset, id=asset_id)
    _owner_only(request, 'fixed assets')
    try:
        assets.undo_sale(asset, user=request.user)
    except ValidationError as e:
        return _refused(e)
    return Response(_asset_row(asset))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def options(request):
    """What the add-asset form offers: asset ledgers, and the cash/bank ledgers money can come from."""
    business = _business(request)
    assets.ensure_ledgers()                       # so there is always an asset ledger to pick
    ours = Account.objects.filter(business__in=[business, 'common'], active=True)
    return Response({
        'asset_ledgers': [{'code': a.code, 'name': a.name} for a in ours.filter(group__code='fixed_assets')
                          .exclude(code=assets.ACCUMULATED)],
        'pay_ledgers': [{'code': a.code, 'name': a.name} for a in ours.filter(group__code__in=['cash', 'bank'])]})


def _preview_row(r):
    return {'asset': r['asset'].id, 'name': r['name'], 'days': r['days'], 'amount': r['amount'],
            'centre': r['centre'].name if r['centre'] else ''}


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def depreciation_preview(request):
    business = _business(request)
    try:
        p = assets.preview(business, request.query_params.get('month', ''))
    except ValidationError as e:
        return _refused(e)
    return Response({'month': p['month'], 'rows': [_preview_row(r) for r in p['rows']], 'total': p['total'],
                     'blocked': p['blocked']})


def _run_row(r):
    v = r.voucher
    return {'id': r.id, 'month': r.month, 'amount': sum(l.amount for l in r.lines.all()),
            'voucher': v.id if v else None, 'undone': bool(v and v.is_reversed), 'created_at': r.created_at}


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def depreciation_run(request):
    business = _business(request)
    _owner_only(request, 'fixed assets')
    try:
        made = assets.run(business, str(request.data.get('month', '')), user=request.user)
    except ValidationError as e:
        return _refused(e)
    return Response(_run_row(made), status=201)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def depreciation_runs(request):
    business = _business(request)
    qs = DepreciationRun.objects.filter(business=business).select_related('voucher').prefetch_related('lines')[:200]
    return Response([_run_row(r) for r in qs])


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def depreciation_undo(request, run_id):
    run = get_object_or_404(DepreciationRun, id=run_id)
    _owner_only(request, 'fixed assets')
    try:
        assets.undo(run, user=request.user)
    except ValidationError as e:
        return _refused(e)
    return Response(_run_row(run))

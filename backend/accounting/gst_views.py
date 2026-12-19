"""GST month end (C9): set-off and paying the tax. Anyone with a role in the business may look; only the owner acts."""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Account, GstSetOff
from .params import business_param
from .services import gst_setoff
from .views import _owner_only


def _business(request):
    code = business_param(request) or (request.data.get('business') if request.method != 'GET' else None)
    if not code:
        raise DRFValidationError({'business': 'A business is needed.'})
    return code


def _refused(e):
    return Response({'error': ' '.join(e.messages)}, status=400)


def _heads(d):
    return {h: str(v) for h, v in d.items()}


def _row(s):
    v = s.voucher
    return {'id': s.id, 'month': s.month, 'figures': s.figures, 'voucher': v.id if v else None,
            'undone': bool(v and v.is_reversed), 'created_at': s.created_at}


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def setoff_preview(request):
    business = _business(request)
    try:
        p = gst_setoff.preview(business, request.query_params.get('month', ''))
    except ValidationError as e:
        return _refused(e)
    return Response({'month': p['month'], 'owed_before': _heads(p['owed_before']), 'credit_before': _heads(p['credit_before']),
                     'moves': [{'from': s, 'to': t, 'amount': a} for s, t, a in p['moves']],
                     'to_pay': _heads(p['to_pay']), 'carried_forward': _heads(p['carried_forward']), 'blocked': p['blocked']})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def setoff_run(request):
    business = _business(request)
    _owner_only(request, 'GST set-off')
    try:
        made = gst_setoff.run(business, str(request.data.get('month', '')), user=request.user)
    except ValidationError as e:
        return _refused(e)
    return Response(_row(made), status=201)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def setoffs(request):
    business = _business(request)
    return Response([_row(s) for s in GstSetOff.objects.filter(business=business).select_related('voucher')[:100]])


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def setoff_undo(request, setoff_id):
    s = get_object_or_404(GstSetOff, id=setoff_id)
    _owner_only(request, 'GST set-off')
    try:
        gst_setoff.undo(s, user=request.user)
    except ValidationError as e:
        return _refused(e)
    return Response(_row(s))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def payable(request):
    """What is owed on each head today, and the cash or bank ledgers it can be paid from."""
    from .services.posting import CASH_BANK_GROUPS, in_group
    business = _business(request)
    owed = gst_setoff.payable(business, parse_date(request.query_params.get('as_of', '') or '') or None)
    ledgers = [{'id': a.id, 'name': a.name} for a in Account.objects.filter(business__in=(business, 'common'), active=True)
               if in_group(a, CASH_BANK_GROUPS)]
    return Response({'owed': _heads(owed), 'total': sum(owed.values()), 'pay_from': ledgers})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def pay(request):
    business = _business(request)
    _owner_only(request, 'GST payments')
    d = request.data
    ledger = Account.objects.filter(id=d.get('paid_from')).first()
    if not ledger:
        return Response({'error': 'Pick the cash or bank ledger it is paid from.'}, status=400)
    try:
        v = gst_setoff.pay(business, paid_from=ledger, on=parse_date(str(d.get('date') or '')) or timezone.localdate(),
                           amounts=d.get('amounts'), user=request.user)
    except (ValidationError, ArithmeticError) as e:
        return _refused(e) if isinstance(e, ValidationError) else Response({'error': 'Enter the amounts as numbers.'}, status=400)
    return Response({'voucher': v.id}, status=201)

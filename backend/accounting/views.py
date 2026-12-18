from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from datetime import date

from . import registry
from .models import Account, AccountGroup, Business, CostCentre, Party, ReportLine, ReportLineAssignment, Voucher
from .params import business_param, checked_business
from .serializers import (AccountGroupSerializer, AccountSerializer, BusinessSerializer, CostCentreSerializer, PartySerializer,
                          ReportLineAssignmentSerializer, ReportLineSerializer, VoucherSerializer)
from .services import post_contra, party_ledger, account_ledger, trial_balance, profit_and_loss, pnl_detailed, cash_book, balance_sheet


def _filter_business(qs, request):
    biz = business_param(request)
    return qs.filter(business=biz) if biz else qs


class BusinessViewSet(viewsets.ModelViewSet):
    """Each business's settings (B1), by code. The owner reads and changes them; someone with a role
    in one app may read that business (to print its invoices) but change nothing."""
    queryset = Business.objects.all()
    serializer_class = BusinessSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = 'code'
    http_method_names = ['get', 'patch', 'head', 'options']
    pagination_class = None

    def get_queryset(self):
        from core.app_access import APPS, is_owner, roles
        qs = super().get_queryset()
        if not is_owner(self.request.user):
            qs = qs.filter(code__in=[APPS[a][1] for a in roles(self.request.user)])
        biz = business_param(self.request)
        return qs.filter(code=biz) if biz else qs

    def perform_update(self, serializer):
        from rest_framework.exceptions import PermissionDenied
        from core.app_access import is_owner
        if not is_owner(self.request.user):
            raise PermissionDenied('Only the owner changes a business\'s settings.')
        serializer.save()


def _owner_only(request, what):
    from rest_framework.exceptions import PermissionDenied
    from core.app_access import is_owner
    if not is_owner(request.user):
        raise PermissionDenied(f'Only the owner changes {what}.')


class AccountGroupViewSet(viewsets.ModelViewSet):
    """The group tree (B2). ?business= gives the shared groups plus that business's own."""
    queryset = AccountGroup.objects.select_related('parent').all()
    serializer_class = AccountGroupSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        from django.db.models import Q
        from core.app_access import APPS, is_owner, roles
        qs = super().get_queryset()
        biz = business_param(self.request)
        if biz:
            return qs.filter(Q(business='') | Q(business=biz))
        if is_owner(self.request.user):
            return qs
        # No business named: a manager still sees only the shared tree and their own businesses'.
        return qs.filter(business__in=['', *(APPS[a][1] for a in roles(self.request.user))])

    def perform_create(self, serializer):
        _owner_only(self.request, 'the chart of accounts')
        serializer.save()

    def perform_update(self, serializer):
        _owner_only(self.request, 'the chart of accounts')
        serializer.save()

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        _owner_only(self.request, 'the chart of accounts')
        if instance.reserved:
            raise DRFValidationError({'detail': f'{instance.name} is a built-in group and cannot be deleted.'})
        if instance.children.exists() or instance.accounts.exists():
            raise DRFValidationError({'detail': f'{instance.name} still has ledgers or groups under it. Move them first.'})
        instance.delete()


class AccountViewSet(viewsets.ModelViewSet):
    queryset = Account.objects.select_related('group').all()
    serializer_class = AccountSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        atype = self.request.query_params.get('type')
        if atype:
            qs = qs.filter(type=atype)
        biz = business_param(self.request)
        if biz and self.request.query_params.get('include_shared'):
            # The chart of accounts screen: this business's ledgers and the shared ones (cash, debtors…),
            # each with this business's balance.
            return qs.filter(business__in=[biz, 'common'])
        return _filter_business(qs, self.request)

    def perform_create(self, serializer):
        _owner_only(self.request, 'the chart of accounts')
        serializer.save()

    def perform_update(self, serializer):
        _owner_only(self.request, 'the chart of accounts')
        serializer.save()

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        from .services.groups import is_builtin
        _owner_only(self.request, 'the chart of accounts')
        if is_builtin(instance) or instance.entries.exists() or instance.parties.exists():
            raise DRFValidationError({'detail': f'{instance.name} is built in or has entries — mark it not in use instead.'})
        instance.delete()


class PartyViewSet(viewsets.ModelViewSet):
    queryset = Party.objects.select_related('control_account').all()
    serializer_class = PartySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        ptype = self.request.query_params.get('party_type')
        if ptype:
            qs = qs.filter(party_type__in=[ptype, 'BOTH'])
        return _filter_business(qs, self.request)

    def perform_create(self, serializer):
        from datetime import date as date_cls
        from .services import set_party_opening
        opening = serializer.validated_data.pop('opening_balance', None)
        as_of = serializer.validated_data.pop('opening_as_of', None)
        self._owner_sets_credit(serializer)
        party = serializer.save()
        if opening:
            set_party_opening(party=party, amount=opening,
                              as_of=as_of or date_cls.today(), user=self.request.user)

    def perform_update(self, serializer):
        # Opening fields are create-only; ignore on update.
        serializer.validated_data.pop('opening_balance', None)
        serializer.validated_data.pop('opening_as_of', None)
        self._owner_sets_credit(serializer)
        serializer.save()

    def _owner_sets_credit(self, serializer):
        """Credit terms (and which control account a party sits under) are the owner's call — on
        create as well as update, otherwise a manager just sets them when making the party. On
        create the comparison is against 'not set' (None)."""
        from rest_framework.exceptions import PermissionDenied
        from core.app_access import is_owner
        inst = serializer.instance
        if is_owner(self.request.user):
            return
        for k in ('credit_limit', 'credit_days'):
            if k in serializer.validated_data and serializer.validated_data[k] != getattr(inst, k, None):
                raise PermissionDenied('Only the owner sets credit limits and days.')
        if inst is not None and 'control_account' in serializer.validated_data \
                and serializer.validated_data['control_account'] != inst.control_account:
            raise PermissionDenied('Only the owner changes a party\'s control account.')

    @action(detail=True, methods=['get'], url_path='open-items')
    def open_items(self, request, pk=None):
        """Bills still open for this party (?side=receivable|payable), oldest first."""
        from .services import open_items
        side = request.query_params.get('side', 'receivable')
        if side not in ('receivable', 'payable'):
            return Response({'side': 'receivable or payable'}, status=400)
        return Response(open_items(self.get_object(), side))

    @action(detail=True, methods=['post'])
    def statement(self, request, pk=None):
        """Send the party their open bills on WhatsApp ({reminder: true} for a payment reminder).
        Returns the text too, so it can be shared by hand while WhatsApp isn't connected."""
        from core import whatsapp as wa
        from .services import statement_text
        party = self.get_object()
        text = statement_text(party, business_name=wa.business_name(party.business),
                              reminder=bool(request.data.get('reminder')))
        res = wa.send_whatsapp(party.phone, text) if party.phone else {'status': 'no_phone'}
        return Response({'status': res['status'], 'text': text, 'phone': party.phone})


class CostCentreViewSet(viewsets.ModelViewSet):
    """Cost centres (C12) — ?business=. Apps make their own for their records; others are added by
    hand (a vehicle, a store). Only the owner adds or changes them."""
    queryset = CostCentre.objects.all()
    serializer_class = CostCentreSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return _filter_business(super().get_queryset(), self.request)

    def _owner(self):
        from rest_framework.exceptions import PermissionDenied
        from core.app_access import is_owner
        if not is_owner(self.request.user):
            raise PermissionDenied('Only the owner sets up cost centres.')

    def perform_create(self, serializer):
        self._owner()
        serializer.save()

    def perform_update(self, serializer):
        self._owner()
        serializer.save()

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        self._owner()
        if instance.entries.exists() or instance.source_module:
            raise DRFValidationError({'detail': f'{instance.name} has money tagged to it — mark it not in use instead.'})
        instance.delete()


class _OwnerSetUp(viewsets.ModelViewSet):
    """Set-up of cost-centre statements: the owner's alone, ?business= to narrow it."""
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _owner_only(request, 'report lines')

    def get_queryset(self):
        return _filter_business(super().get_queryset(), self.request)


class ReportLineViewSet(_OwnerSetUp):
    """The lines of a business's cost-centre statement: rename, reorder or add them."""
    queryset = ReportLine.objects.all()
    serializer_class = ReportLineSerializer

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        if instance.role:
            raise DRFValidationError({'detail': f'The statement needs {instance.name}. You can rename it.'})
        instance.delete()


class ReportLineAssignmentViewSet(_OwnerSetUp):
    """Which ledger, or group of ledgers, goes on which line."""
    queryset = ReportLineAssignment.objects.select_related('line').all()
    serializer_class = ReportLineAssignmentSerializer


class VoucherViewSet(viewsets.ReadOnlyModelViewSet):
    """Vouchers are created via business-module actions (post_voucher), not
    edited directly — so this is read-only. Corrections use reverse."""
    queryset = Voucher.objects.prefetch_related('entries').all()
    serializer_class = VoucherSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        vtype = self.request.query_params.get('type')
        if vtype:
            qs = qs.filter(type=vtype)
        return _filter_business(qs, self.request)


# ─── Reports (read-only, derived) ───

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def party_statement(request, party_id):
    party = get_object_or_404(Party, id=party_id)        # unknown id → 404, not a 500
    df = request.query_params.get('from')
    dt = request.query_params.get('to')
    return Response(party_ledger(party, date_from=df, date_to=dt))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def account_statement(request, account_id):
    account = get_object_or_404(Account, id=account_id)
    df = request.query_params.get('from')
    dt = request.query_params.get('to')
    biz = business_param(request)
    return Response(account_ledger(account, date_from=df, date_to=dt, business=biz))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trial_balance_view(request):
    upto = request.query_params.get('upto')
    biz = business_param(request)
    return Response(trial_balance(upto=upto, business=biz))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def profit_and_loss_view(request):
    df = request.query_params.get('from') or date.today().replace(day=1).isoformat()
    dt = request.query_params.get('to') or date.today().isoformat()
    biz = business_param(request)
    detailed = request.query_params.get('detailed') == '1'
    if detailed:
        return Response(pnl_detailed(df, dt, business=biz))
    return Response(profit_and_loss(df, dt, business=biz))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def cash_book_view(request):
    df = request.query_params.get('from') or date.today().replace(day=1).isoformat()
    dt = request.query_params.get('to') or date.today().isoformat()
    biz = business_param(request)
    return Response(cash_book(df, dt, business=biz))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def outstanding_view(request):
    """Who owes what (and what we owe). Positive = receivable, negative = payable."""
    biz = business_param(request)
    qs = Party.objects.all()
    if biz:
        qs = qs.filter(business=biz)
    rows = []
    for p in qs:
        bal = p.balance()
        if bal == 0:
            continue
        rows.append({'party_id': p.id, 'name': p.name, 'phone': p.phone,
                     'party_type': p.party_type, 'balance': bal})
    receivable = sum(r['balance'] for r in rows if r['balance'] > 0)
    payable = -sum(r['balance'] for r in rows if r['balance'] < 0)
    rows.sort(key=lambda r: r['balance'], reverse=True)
    return Response({'rows': rows, 'total_receivable': receivable,
                     'total_payable': payable})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def ageing_view(request):
    """Who owes what and for how long: ?business=&side=receivable|payable&as_of=YYYY-MM-DD."""
    from .services import ageing
    biz = business_param(request)
    side = request.query_params.get('side', 'receivable')
    if not biz or side not in ('receivable', 'payable'):
        return Response({'detail': 'business and side (receivable or payable) are needed.'}, status=400)
    as_of = request.query_params.get('as_of')
    return Response(ageing(biz, side, date.fromisoformat(as_of) if as_of else None))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def cost_centre_view(request):
    """Profit per cost centre: ?business=&from=&to=."""
    from .services.ledger import cost_centre_report
    biz = business_param(request)
    if not biz:
        return Response({'detail': 'business is needed.'}, status=400)
    df, dt = request.query_params.get('from'), request.query_params.get('to')
    return Response(cost_centre_report(biz, date.fromisoformat(df) if df else None,
                                       date.fromisoformat(dt) if dt else None))


# ─── BOOK LOCK (day-close) ───

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def book_lock(request):
    """GET: current lock date for a business (?business=). POST (admin only):
    set closed_through to lock, or null/empty to re-open. Logged."""
    from .models import BookLock
    biz = checked_business(request.query_params.get('business') or request.data.get('business')) or registry.DEFAULT_BUSINESS

    if request.method == 'GET':
        return Response({'business': biz, 'closed_through': BookLock.closed_date_for(biz)})

    # POST — admin only
    profile = getattr(request.user, 'profile', None)
    if not profile or not profile.is_admin:
        return Response({'error': 'Only an admin can close or re-open the books.'}, status=403)

    closed_through = request.data.get('closed_through') or None
    row, _ = BookLock.objects.get_or_create(business=biz)
    row.closed_through = closed_through
    row.updated_by = request.user
    row.save()                                  # the shared audit trail records the change (core/audit.py)
    return Response({'business': biz, 'closed_through': row.closed_through})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def balance_sheet_view(request):
    upto = request.query_params.get('upto')
    biz = business_param(request)
    return Response(balance_sheet(upto=upto, business=biz))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def contra_view(request):
    """Move money between cash and bank ledgers: {business, date, from_account, to_account, amount, narration?}."""
    from django.core.exceptions import ValidationError
    from django.utils.dateparse import parse_date
    d = request.data
    business = checked_business(d.get('business'))
    if not business:
        return Response({'error': 'A business is needed.'}, status=400)
    day = parse_date(str(d.get('date') or ''))
    if not day:
        return Response({'error': 'Enter the date as YYYY-MM-DD.'}, status=400)
    try:
        v = post_contra(date=day, from_account=d.get('from_account'), to_account=d.get('to_account'),
                        amount=d.get('amount') or 0, business=business, narration=d.get('narration', ''),
                        user=request.user)
    except (ValidationError, ArithmeticError) as e:
        return Response({'error': ' '.join(e.messages) if hasattr(e, 'messages') else 'Check the amount.'}, status=400)
    return Response({'id': v.id, 'date': v.date, 'narration': v.narration}, status=201)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def cash_bank_ledgers(request):
    """The ledgers money can sit in: everything under Cash-in-Hand and Bank Accounts, for ?business=."""
    from .services.posting import CASH_BANK_GROUPS, in_group
    biz = business_param(request)
    qs = Account.objects.filter(active=True, type='ASSET').select_related('group', 'group__parent')
    if biz:
        qs = qs.filter(business__in=[biz, 'common'])
    return Response([{'code': a.code, 'name': a.name, 'group': a.group.name} for a in qs if in_group(a, CASH_BANK_GROUPS)])

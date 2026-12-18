"""Sharing overheads across flocks at month end (G3). Owner only: the app gate refuses /api/layer/overhead… to managers."""
from django.core.exceptions import ValidationError
from rest_framework import serializers, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounting.models import Account, AllocationRule, AllocationRun
from accounting.services import allocation
from ..models import BUSINESS
from ..services import overheads


class OverheadRuleSerializer(serializers.ModelSerializer):
    account_name = serializers.SerializerMethodField()
    method = serializers.ChoiceField(source='base', choices=[])
    method_label = serializers.SerializerMethodField()

    class Meta:
        model = AllocationRule
        fields = ['id', 'account_code', 'account_name', 'method', 'method_label']
        validators = []                     # one rule per ledger is checked below (business isn't a field here)

    def get_fields(self):
        fields = super().get_fields()
        fields['method'] = serializers.ChoiceField(source='base', choices=allocation.base_choices(BUSINESS))
        return fields

    def get_account_name(self, obj):
        return Account.objects.filter(code=obj.account_code).values_list('name', flat=True).first() or obj.account_code

    def get_method_label(self, obj):
        return allocation.base_label(BUSINESS, obj.base)

    def validate_account_code(self, code):
        if not overheads.eligible_heads().filter(code=code).exists():
            raise serializers.ValidationError('Pick a running-cost head (labour, electricity, rent…).')
        others = AllocationRule.objects.filter(business=BUSINESS, account_code=code)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise serializers.ValidationError('overhead rule with this account code already exists.')
        return code


class OverheadRuleViewSet(viewsets.ModelViewSet):
    queryset = AllocationRule.objects.filter(business=BUSINESS)
    serializer_class = OverheadRuleSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save(business=BUSINESS, created_by=self.request.user)

    def perform_destroy(self, instance):
        # Without its rule, money already waiting would never be shared.
        for code, name, amount in overheads.waiting_now():
            if code == instance.account_code:
                raise serializers.ValidationError(
                    {'detail': f'₹{amount:,.2f} of {name} is waiting to be shared. Share it (or undo those bills) first.'})
        instance.delete()


def _refused(e):
    return Response({'error': ' '.join(e.messages)}, status=400)


def _run_row(r):
    return {'id': r.id, 'month': str(r.month), 'code': r.account_code,
            'name': Account.objects.filter(code=r.account_code).values_list('name', flat=True).first() or r.account_code,
            'method_label': allocation.base_label(BUSINESS, r.base), 'amount': r.amount,
            'detail': [{'flock': int(d['ref']), 'name': d['name'], 'base': d['base'], 'amount': d['amount']} for d in r.detail],
            'undone': bool(r.voucher and r.voucher.is_reversed)}


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def overhead_heads(request):
    """The expense heads a rule can be set for."""
    return Response([{'code': a.code, 'name': a.name} for a in overheads.eligible_heads()])


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def overhead_preview(request):
    """What a month-end run would do (?month=YYYY-MM), without doing it."""
    try:
        return Response(overheads.preview(request.query_params.get('month', '')))
    except ValidationError as e:
        return _refused(e)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def overhead_run(request):
    try:
        made, skipped = overheads.run(str(request.data.get('month', '')), user=request.user)
    except ValidationError as e:
        return _refused(e)
    return Response({'runs': [_run_row(r) for r in made], 'skipped': skipped}, status=201 if made else 200)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def overhead_runs(request):
    return Response([_run_row(r) for r in AllocationRun.objects.filter(business=BUSINESS).select_related('voucher')[:200]])

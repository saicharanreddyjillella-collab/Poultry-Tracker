"""Sharing overheads across flocks at month end (G3). Owner only: the app gate refuses /api/layer/overhead… to managers."""
from django.core.exceptions import ValidationError
from rest_framework import serializers, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounting.models import Account
from ..models import OverheadRule, OverheadRun
from ..services import overheads


class OverheadRuleSerializer(serializers.ModelSerializer):
    account_name = serializers.SerializerMethodField()
    method_label = serializers.CharField(source='get_method_display', read_only=True)

    class Meta:
        model = OverheadRule
        fields = ['id', 'account_code', 'account_name', 'method', 'method_label']

    def get_account_name(self, obj):
        return Account.objects.filter(code=obj.account_code).values_list('name', flat=True).first() or obj.account_code

    def validate_account_code(self, code):
        if not overheads.eligible_heads().filter(code=code).exists():
            raise serializers.ValidationError('Pick a running-cost head (labour, electricity, rent…).')
        return code


class OverheadRuleViewSet(viewsets.ModelViewSet):
    queryset = OverheadRule.objects.all()
    serializer_class = OverheadRuleSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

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
            'method_label': r.get_method_display(), 'amount': r.amount, 'detail': r.detail,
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
    return Response([_run_row(r) for r in OverheadRun.objects.select_related('voucher')[:200]])

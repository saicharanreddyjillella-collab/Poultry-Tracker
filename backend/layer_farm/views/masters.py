from rest_framework import viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.db.models import ProtectedError
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.app_access import is_owner
from core.edit_window import EditWindowMixin
from ..models import LayerFarm, Shed, ShedTransfer, LayerFlock, DailyEntry, EggGrade
from ..serializers import (
    LayerFarmSerializer, LayerFlockSerializer,
    DailyEntrySerializer, ShedSerializer, ShedTransferSerializer, EggGradeSerializer,
)


class OwnerWritesMixin:
    """Placing, editing and deleting (flocks, farms) is the owner's; everyone with Layer access can read.
    Enforced here, not in core/app_access.py URL rules, so it holds for any route to the viewset."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if self.action in ('create', 'update', 'partial_update', 'destroy') and not is_owner(request.user):
            raise PermissionDenied('Only the owner can do this.')


class FarmViewSet(OwnerWritesMixin, viewsets.ModelViewSet):
    queryset = LayerFarm.objects.all()
    serializer_class = LayerFarmSerializer
    permission_classes = [IsAuthenticated]

    def perform_destroy(self, instance):
        if instance.flocks.exists() or instance.sheds.exists():
            raise ValidationError({'detail': f'{instance.name} has flocks or sheds — mark it not in use instead.'})
        instance.delete()


class ShedViewSet(viewsets.ModelViewSet):
    """Sheds on the layer farms (admin adds them; used when 'Track flocks by shed' is on)."""
    queryset = Shed.objects.select_related('farm').all()
    serializer_class = ShedSerializer
    permission_classes = [IsAuthenticated]

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError
        if (instance.placements.exists() or instance.daily_entries.exists() or instance.transfers_in.exists()
                or instance.transfers_out.exists() or instance.bird_sales.exists()):
            raise ValidationError({'detail': f'{instance.name} has flocks in its history — mark it not in use instead.'})
        instance.delete()


class EggGradeViewSet(viewsets.ModelViewSet):
    """Egg grades (used when 'Grade eggs' is on). Owner sets them up; retire instead of deleting once used."""
    queryset = EggGrade.objects.all()
    serializer_class = EggGradeSerializer
    permission_classes = [IsAuthenticated]

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError
        if instance.entry_lines.exists() or instance.sales.exists():
            raise ValidationError({'detail': f'{instance.name} is used in entries or sales — mark it not in use instead.'})
        instance.delete()


class ShedTransferViewSet(viewsets.ModelViewSet):
    """Birds of a flock moved between sheds."""
    queryset = ShedTransfer.objects.select_related('from_shed', 'to_shed').all()
    serializer_class = ShedTransferSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'delete']

    def get_queryset(self):
        qs = super().get_queryset()
        flock = self.request.query_params.get('flock')
        return qs.filter(flock_id=flock) if flock else qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        """Undoing a move must not leave the shed it moved birds into with fewer than none."""
        left = instance.flock.shed_birds().get(instance.to_shed_id, 0) - instance.birds
        if left < 0:
            raise ValidationError({'detail': f'{instance.to_shed.name} no longer has those {instance.birds} birds '
                                             '(deaths, sales or later moves) — this move can\'t be undone.'})
        instance.delete()


class FlockViewSet(OwnerWritesMixin, viewsets.ModelViewSet):
    queryset = LayerFlock.objects.select_related('farm').prefetch_related('placements', 'shed_transfers').all()
    serializer_class = LayerFlockSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        farm = self.request.query_params.get('farm')
        status = self.request.query_params.get('status')
        if farm:
            qs = qs.filter(farm_id=farm)
        if status:
            qs = qs.filter(status=status)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        """A flock with any history stays: deleting it would wipe its entries and leave money
        in the books tagged to nothing. (Wrong flock placed by mistake — nothing on it yet — can go.)"""
        from accounting.models import Entry
        c = instance.cost_centre()
        if (instance.daily_entries.exists() or instance.bird_sales.exists() or instance.egg_sales.exists()
                or instance.feed_transfers.exists() or instance.applications.exists()
                or (c is not None and Entry.objects.filter(cost_centre=c).exists())):
            raise ValidationError({'detail': f"{instance.name} has entries, sales or costs recorded — it can't be deleted. "
                                             "Close it instead."})
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({'detail': f"{instance.name} has records tied to it — it can't be deleted."})


class DailyEntryViewSet(EditWindowMixin, viewsets.ModelViewSet):
    """Layer daily entries. Managers add / change / delete within the Layer edit window
    (Settings); older ones go to the owner for approval (core/edit_window.py)."""
    app = 'layer'
    model_label = 'LayerDailyEntry'
    queryset = DailyEntry.objects.select_related('flock', 'shed', 'created_by').prefetch_related('grades').all()
    serializer_class = DailyEntrySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        flock = self.request.query_params.get('flock')
        if flock:
            qs = qs.filter(flock_id=flock)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)      # bird checks are in the serializer (per shed or per flock)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def flock_costs(request, flock_id):
    """Every cost charged to a flock, newest first — the entries tagged to its cost centre."""
    from accounting.models import Entry
    f = LayerFlock.objects.get(id=flock_id)
    c = f.cost_centre()
    qs = (Entry.objects.filter(cost_centre=c, account__type='EXPENSE', voucher__is_reversed=False,
                               voucher__reverses__isnull=True)
          .select_related('voucher', 'account').order_by('-voucher__date', '-id')) if c else []
    return Response([{'date': e.voucher.date, 'category': e.account.name, 'code': e.account.code,
                      'amount': e.debit - e.credit, 'note': e.voucher.narration, 'voucher': e.voucher_id}
                     for e in qs])


def _close_or_reopen(request, flock_id, action):
    """Owner-only (core/app_access.py keeps managers out). Errors come back as 400 {'error': ...}."""
    from django.core.exceptions import ValidationError
    from django.utils.dateparse import parse_date
    from ..services import close_flock, reopen_flock
    from ._helpers import err
    f = LayerFlock.objects.filter(id=flock_id).first()
    if f is None:
        return Response({'error': 'Not found'}, status=404)
    try:
        if action == 'close':
            raw = request.data.get('date')
            day = parse_date(raw) if raw else None
            if raw and day is None:
                return Response({'error': 'Enter the closing date as YYYY-MM-DD.'}, status=400)
            close_flock(f, day, user=request.user)
        else:
            reopen_flock(f, user=request.user)
    except ValidationError as e:
        return err(e)
    f = LayerFlock.objects.select_related('farm').prefetch_related('placements', 'shed_transfers').get(id=f.id)
    return Response(LayerFlockSerializer(f).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def close_flock_view(request, flock_id):
    return _close_or_reopen(request, flock_id, 'close')


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def reopen_flock_view(request, flock_id):
    return _close_or_reopen(request, flock_id, 'reopen')

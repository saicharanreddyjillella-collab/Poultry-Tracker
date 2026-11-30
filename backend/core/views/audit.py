"""Read-only audit trail API (the owner only) — one trail for every app.

Filters: app (feeds/layer/chicken/books), date / date_from / date_to (India dates), model, actor,
action, object_id, q (words in the record's name). Newest first, at most `limit` rows (≤ 1000)."""
from rest_framework import viewsets
from rest_framework.permissions import BasePermission

from ..models import AuditLog
from ..serializers import AuditLogSerializer


class IsAdminProfile(BasePermission):
    def has_permission(self, request, view):
        return (request.user.is_authenticated and hasattr(request.user, 'profile')
                and request.user.profile.is_admin)


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdminProfile]

    def get_queryset(self):
        import datetime
        from django.utils import timezone
        qs = AuditLog.objects.select_related('actor')
        p = self.request.query_params
        if p.get('app'):
            qs = qs.filter(app__in=p['app'].split(','))
        start = p.get('date') or p.get('date_from')
        end = p.get('date') or p.get('date_to')
        tz = timezone.get_current_timezone()
        try:
            if start:
                d = datetime.date.fromisoformat(start)
                qs = qs.filter(timestamp__gte=timezone.make_aware(datetime.datetime.combine(d, datetime.time.min), tz))
            if end:
                d = datetime.date.fromisoformat(end) + datetime.timedelta(days=1)
                qs = qs.filter(timestamp__lt=timezone.make_aware(datetime.datetime.combine(d, datetime.time.min), tz))
        except ValueError:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'date': 'Use a date like 2026-11-30.'})
        if p.get('q'):
            qs = qs.filter(object_repr__icontains=p['q'])
        if p.get('model'):
            qs = qs.filter(model=p['model'])
        if p.get('object_id'):
            qs = qs.filter(object_id=p['object_id'])
        if p.get('actor'):
            qs = qs.filter(actor_username=p['actor'])
        if p.get('action'):
            qs = qs.filter(action=p['action'])
        limit = min(int(p.get('limit', 200)), 1000)
        return qs[:limit]

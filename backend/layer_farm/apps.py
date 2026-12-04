from django.apps import AppConfig


class LayerFarmConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'layer_farm'

    def ready(self):
        from django.db.models.signals import post_save
        # Cancelling a Layer invoice undoes the egg sale / purchase with it (allocations, flock cost).
        from invoicing.services import CANCEL_HOOKS
        from .services import reverse_transaction
        CANCEL_HOOKS['layer.'] = lambda voucher, user: reverse_transaction(voucher, user=user)
        post_save.connect(_flock_centre, sender='layer_farm.LayerFlock', dispatch_uid='layer_flock_centre')


def _flock_centre(sender, instance, raw=False, **kw):
    """Every flock is a cost centre (C12): made with it, renamed with it, closed with it."""
    if raw:
        return
    from .services.core import flock_centre
    c = flock_centre(instance)
    if c.active != (instance.status == 'ACTIVE'):
        c.active = instance.status == 'ACTIVE'
        c.save(update_fields=['active'])

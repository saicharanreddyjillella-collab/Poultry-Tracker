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
        # What this app gives the accounting core: flock statements, and month-end sharing with its bases.
        from accounting.services import statement
        from .flock_report import LayerProvider
        from .services import overheads
        statement.register('layer', LayerProvider())
        overheads.register()
        from core.app_settings import GUARDS
        GUARDS.setdefault('layer_track_by_shed', []).append(_split_flocks_block_shed_off)
        GUARDS.setdefault('layer_overhead_rules', []).append(_waiting_overheads_block_switch_off)


def _waiting_overheads_block_switch_off(old, new):
    """Bills waiting for the month-end run would never be shared if the switch went off (and switching
    it on again starts from that later day)."""
    if old and not new:
        from .services.overheads import waiting_now
        left = waiting_now()
        if left:
            what = ', '.join(f'{name} ₹{amount:,.2f}' for _, name, amount in left)
            return f"Still waiting to be shared: {what}. Share it on Share overheads (or undo those bills) before turning this off."
    return None


def _flock_centre(sender, instance, raw=False, **kw):
    """Every flock is a cost centre (C12): made with it, renamed with it, closed with it."""
    if raw:
        return
    from .services.core import flock_centre
    c = flock_centre(instance)
    if c.active != (instance.status == 'ACTIVE'):
        c.active = instance.status == 'ACTIVE'
        c.save(update_fields=['active'])


def _split_flocks_block_shed_off(old, new):
    """Turning "track by shed" off while a flock is split would leave its sheds' counts stranded
    (later deaths are entered without a shed): bring the flock back to one shed first."""
    if old and not new:
        from .models import LayerFlock
        split = [f.name for f in LayerFlock.objects.filter(status='ACTIVE')
                 if len([n for n in f.shed_birds().values() if n > 0]) > 1]
        if split:
            return (f"{', '.join(split)} {'is' if len(split) == 1 else 'are'} split across sheds. "
                    "Move the birds into one shed (or close the flock) before turning this off.")
    return None

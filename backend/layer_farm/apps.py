from django.apps import AppConfig


class LayerFarmConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'layer_farm'

    def ready(self):
        # Cancelling a Layer invoice undoes the egg sale / purchase with it (allocations, flock cost).
        from invoicing.services import CANCEL_HOOKS
        from .services import reverse_transaction
        CANCEL_HOOKS['layer.'] = lambda voucher, user: reverse_transaction(voucher, user=user)

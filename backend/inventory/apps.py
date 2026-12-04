from django.apps import AppConfig


class InventoryConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'inventory'

    def ready(self):
        # The books ask inventory for closing stock without importing it (accounting stays below).
        from accounting.services import ledger
        from .services.valuation import stock_value_total
        ledger.STOCK_VALUER = stock_value_total

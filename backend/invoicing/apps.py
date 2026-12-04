from django.apps import AppConfig


class InvoicingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'invoicing'
    verbose_name = 'Invoices and bills'

    def ready(self):
        from accounting.services import businesses
        from .services import prefix_in_use
        if prefix_in_use not in businesses.PREFIX_CHECKS:
            businesses.PREFIX_CHECKS.append(prefix_in_use)

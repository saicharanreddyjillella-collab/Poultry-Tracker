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
        from accounting import registry

        def invoice_link(voucher):
            inv = getattr(voucher, 'invoice', None)       # the reverse side of Invoice.voucher; None when there is none
            return {'kind': 'invoice', 'id': inv.id, 'label': inv.number} if inv else None
        if invoice_link.__name__ not in [f.__name__ for f in registry.SOURCE_LINKS]:
            registry.SOURCE_LINKS.append(invoice_link)

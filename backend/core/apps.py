from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        # The accounting core is generic: it learns the built-in businesses, ledgers and groups from here.
        from . import chart_defaults
        chart_defaults.register()
        # Register audit-trail signal handlers.
        from . import audit  # noqa: F401
        # E5: lock settled bills and their inputs.
        from . import billlock  # noqa: F401

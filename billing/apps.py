from django.apps import AppConfig
from django.db.models.signals import pre_migrate


class BillingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'billing'

    def ready(self):
        from .migration_safety import check_before_migrate

        pre_migrate.connect(check_before_migrate, sender=self)

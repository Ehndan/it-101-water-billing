"""Read-only checks for the SQLite billing histories supported by this release."""
from decimal import Decimal

from django.core.management.base import CommandError
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder


INITIAL = "0001_initial"
REMOVAL = "0002_delete_payment"
TARIFFS = "0003_scheduled_tariffs"
RECEIPTS = "0004_receipts"
NOTICES = "0005_notice_outcomes"
CORE_TABLES = {
    "billing_user", "billing_user_groups", "billing_user_user_permissions",
    "billing_consumer", "billing_meterreading", "billing_bill", "billing_notification",
}


def check_before_migrate(sender, using, verbosity, stdout, **kwargs):
    """Stop before Django applies any migration to an unrecognized billing database."""
    connection = connections[using]
    tables = set(connection.introspection.table_names())
    history = []
    if "django_migrations" in tables:
        history = list(
            MigrationRecorder(connection).migration_qs.filter(app="billing")
            .order_by("id").values_list("name", flat=True)
        )
    billing_tables = {name for name in tables if name.startswith("billing_")}
    if not history and not billing_tables:
        return

    supported = [INITIAL, REMOVAL, TARIFFS, RECEIPTS, NOTICES]
    if not history or history != supported[:len(history)]:
        raise CommandError(
            "Unrecognized billing migration history. Preserve this database for manual review."
        )
    expected = CORE_TABLES.copy()
    if history == [INITIAL]:
        expected.add("billing_payment")
    if "billing_notification" in tables:
        with connection.cursor() as cursor:
            columns = connection.introspection.get_table_description(cursor, "billing_notification")
        fields = {"outcome", "initiated_by_id"}
        if fields.intersection(c.name for c in columns) != (fields if NOTICES in history else set()):
            raise CommandError("Notification columns disagree with billing migration history.")
    if RECEIPTS in history:
        expected.update({"billing_receipt", "billing_paymentcorrection"})
    if TARIFFS in history:
        expected.update({"billing_tariff", "billing_billcorrection"})
        with connection.cursor() as cursor:
            if "billing_bill" in tables:
                columns = connection.introspection.get_table_description(cursor, "billing_bill")
                if "tariff_id" not in {column.name for column in columns}:
                    raise CommandError("Billing migration history requires a tariff link on bills.")
    if billing_tables != expected:
        raise CommandError(
            "Billing tables disagree with the recorded migration history. "
            "Verify the snapshot before proceeding."
        )
    reversing = {migration.name for migration, backwards in kwargs.get("plan", ())
                 if backwards and migration.app_label == "billing"}
    if RECEIPTS in reversing and "billing_receipt" in tables:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM billing_receipt LIMIT 1")
            if cursor.fetchone():
                raise CommandError("Cannot reverse receipt migration with recorded payments.")
    if "billing_payment" not in billing_tables:
        return

    # Payment is absent from the current models. Read historical amounts as decimals.
    with connection.cursor() as cursor:
        cursor.execute("SELECT amount_paid FROM billing_payment")
        count = 0
        total = Decimal("0")
        for (amount,) in cursor:
            count += 1
            total += Decimal(str(amount))
    if count:
        raise CommandError(
            f"Upgrade blocked: billing_payment contains {count} payments totaling {total:.2f}. "
            "Retain the original database and reconcile the payment records before upgrading."
        )
    if verbosity:
        stdout.write("Billing preflight: 0 payments, total 0.00.")

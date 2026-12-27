"""P2-04: rehearsal on a disposable SQLite database, including restored snapshots."""
import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder
from django.test import TransactionTestCase

from billing.models import Bill, Receipt, User
from billing.tests.helpers import profile


class MigrationTests(TransactionTestCase):
    initial = [("billing", "0001_initial")]
    previous = [("billing", "0002_delete_payment")]
    current = [("billing", "0005_notice_outcomes")]

    def setUp(self):
        super().setUp()
        self.assertEqual(connection.vendor, "sqlite")
        self.assertTrue(connection.is_in_memory_db())
        # Restore the original test schema even when a blocked upgrade leaves us at 0001.
        baseline = sqlite3.connect(":memory:")
        self.addCleanup(baseline.close)
        connection.connection.backup(baseline)
        self.addCleanup(baseline.backup, connection.connection)

    def migrate(self):
        call_command("migrate", interactive=False, verbosity=0, stdout=StringIO())

    def assert_current(self):
        executor = MigrationExecutor(connection)
        self.assertEqual(executor.migration_plan(self.current), [])
        tables = connection.introspection.table_names()
        self.assertNotIn("billing_payment", tables)
        for table in ("billing_user", "billing_consumer", "billing_meterreading",
                      "billing_bill", "billing_notification", "billing_receipt", "billing_paymentcorrection", "billing_tariff", "billing_billcorrection"):
            self.assertIn(table, tables)
        connection.check_constraints()
        with connection.cursor() as cursor:
            self.assertEqual(cursor.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def restore_initial(self, amounts=()):
        apps = MigrationExecutor(connection).migrate(self.initial).apps
        consumer = apps.get_model("billing", "Consumer").objects.create(**profile())
        payment = apps.get_model("billing", "Payment")
        for month, amount in enumerate(amounts or [None], 1):
            period = date(2026, month, 1)
            reading = apps.get_model("billing", "MeterReading").objects.create(
                consumer=consumer, reading_date=period,
                previous_reading=0, current_reading=11, consumption=11,
            )
            bill = apps.get_model("billing", "Bill").objects.create(
                consumer=consumer, meter_reading=reading, billing_period=period,
                due_date=date(2026, month, 15), status="paid", amount=110,
            )
            if amount is not None:
                payment.objects.create(bill=bill, amount_paid=amount, remarks="Synthetic")

        with closing(sqlite3.connect(":memory:")) as snapshot:
            connection.connection.backup(snapshot)
            payment.objects.all().delete()
            self.assertFalse(payment.objects.exists())
            snapshot.backup(connection.connection)
        self.assertEqual(payment.objects.count(), len(amounts))
        return payment

    def test_fresh_database_and_applied_upgrade(self):
        self.assert_current()
        self.migrate()
        self.assert_current()

    def test_0002_preserves_legacy_amounts_without_assigning_rates(self):
        self.restore_initial()
        apps = MigrationExecutor(connection).migrate(self.previous).apps
        legacy = apps.get_model("billing", "Bill")
        legacy.objects.update(amount=Decimal("312.34"))
        before = legacy.objects.values().get()
        self.migrate()
        self.assert_current()
        self.assertEqual(Bill.objects.values().get(), {**before, "tariff_id": None})
        self.assertIsNone(Bill.objects.get().tariff)

    def test_receipt_upgrade_does_not_invent_payments_and_blocks_loss(self):
        self.restore_initial()
        MigrationExecutor(connection).migrate([("billing", "0003_scheduled_tariffs")])
        self.migrate()
        self.assert_current()
        self.assertFalse(Receipt.objects.exists())
        bill = Bill.objects.get()
        self.assertEqual(bill.status, "paid")
        collector = User.objects.create_user("collector", user_type="staff")
        Receipt.objects.create(bill=bill, amount=bill.amount, original_date=bill.due_date,
                               payment_date=bill.due_date, recorded_by=collector, collector=collector)
        with self.assertRaisesMessage(CommandError, "Cannot reverse receipt"):
            call_command("migrate", "billing", "0003", interactive=False, verbosity=0, stdout=StringIO())
        self.assert_current()
        # Direct executor calls commit each migration separately. Exercise 0004 in isolation.
        MigrationExecutor(connection).migrate([("billing", "0004_receipts")])
        with self.assertRaisesMessage(CommandError, "Cannot reverse receipt"):
            MigrationExecutor(connection).migrate([("billing", "0003_scheduled_tariffs")])
        self.assertEqual(Receipt.objects.get().amount, bill.amount)
        self.migrate()
        self.assert_current()

    def test_notice_upgrade_preserves_ambiguous_flags_and_protects_outcomes(self):
        self.restore_initial()
        previous = [("billing", "0004_receipts")]
        apps = MigrationExecutor(connection).migrate(previous).apps
        legacy = apps.get_model("billing", "Notification").objects.create(
            bill_id=apps.get_model("billing", "Bill").objects.get().pk, notification_type="bill",
            message="Synthetic", sent_successfully=True,
        )
        self.migrate()
        from billing.models import Notification
        notice = Notification.objects.get(pk=legacy.pk)
        self.assertTrue(notice.sent_successfully)
        self.assertEqual(notice.outcome, "legacy")
        self.assertIsNone(notice.initiated_by)
        Notification.objects.create(bill=notice.bill, notification_type="bill", outcome="simulated")
        with self.assertRaisesMessage(CommandError, "Cannot remove recorded notice outcomes"):
            MigrationExecutor(connection).migrate(previous)
        self.assert_current()

    def test_restored_empty_payment_table_upgrades_once(self):
        self.restore_initial()
        self.migrate()
        self.assert_current()
        bill = Bill.objects.get()
        self.assertEqual((bill.status, bill.amount), ("paid", 110))
        self.migrate()
        self.assertEqual(Bill.objects.get().pk, bill.pk)
        self.assert_current()

    def test_p2_04_restored_payments_block_upgrade_before_any_change(self):
        payment = self.restore_initial([Decimal("109.95"), Decimal("110.05")])
        before = list(connection.connection.iterdump())
        with self.assertRaisesMessage(CommandError, "2 payments totaling 220.00"):
            self.migrate()
        self.assertEqual(list(connection.connection.iterdump()), before)
        self.assertEqual(payment.objects.count(), 2)
        self.assertEqual(payment.objects.filter(bill__status="paid").count(), 2)
        connection.check_constraints()

    def test_p2_04_direct_executor_cannot_drop_even_a_zero_value_payment(self):
        payment = self.restore_initial([Decimal("0.00")])
        original = payment.objects.values().get()
        with self.assertRaisesMessage(CommandError, "Cannot remove billing_payment"):
            MigrationExecutor(connection).migrate(self.current)
        self.assertEqual(payment.objects.values().get(), original)
        self.assertNotIn(self.previous[0], MigrationRecorder(connection).applied_migrations())

    def test_unrecognized_legacy_history_is_quarantined(self):
        recorder = MigrationRecorder(connection)
        recorder.record_unapplied(*self.current[0])
        recorder.record_applied("billing", "0002_bill_unique_consumer_billing_period")
        before = list(connection.connection.iterdump())
        with self.assertRaisesMessage(CommandError, "Unrecognized billing migration history"):
            self.migrate()
        self.assertEqual(list(connection.connection.iterdump()), before)

    def test_missing_payment_table_is_not_assumed_empty(self):
        MigrationExecutor(connection).migrate(self.previous)
        MigrationRecorder(connection).record_unapplied(*self.previous[0])
        with self.assertRaisesMessage(CommandError, "Billing tables disagree"):
            self.migrate()
        self.assertNotIn(self.current[0], MigrationRecorder(connection).applied_migrations())

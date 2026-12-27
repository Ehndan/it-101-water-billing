from datetime import date
from decimal import ROUND_HALF_UP
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase

from billing.models import Bill, BillCorrection, Consumer, PaymentCorrection, Receipt, Tariff, User


class DemoTests(TestCase):
    @patch("billing.payments.today", return_value=date(2026, 12, 27))
    def test_seed_and_protect_registers(self, today):
        admin = User.objects.create_superuser("demo_manager", user_type="admin")
        User.objects.create_user("demo_collector", user_type="staff")
        rate = Tariff.objects.create(
            effective_month=date(2026, 12, 1), approved_by=admin, base_charge=100,
            included_volume=10, excess_charge=10, unit_size=1, rounding=ROUND_HALF_UP,
            reason="Existing rate",
        )
        call_command("seed_demo")
        self.assertEqual(Consumer.objects.count(), 16)
        self.assertEqual(Bill.objects.count(), 88)
        self.assertEqual(Receipt.objects.count(), 79)
        self.assertEqual(BillCorrection.objects.count(), 1)
        self.assertEqual(PaymentCorrection.objects.count(), 1)
        self.assertEqual(Tariff.for_period(today()), rate)
        self.assertEqual(User.objects.count(), 2)
        for consumer in Consumer.objects.all():
            previous = 0
            for bill in consumer.bills.select_related("meter_reading", "tariff", "receipt").order_by("billing_period"):
                reading = bill.meter_reading
                self.assertEqual(previous, reading.previous_reading)
                self.assertEqual(bill.amount, bill.tariff.charge(reading.current_reading - previous))
                self.assertEqual(bill.status == "paid", hasattr(bill, "receipt"))
                if bill.status == "paid":
                    self.assertEqual(bill.amount, bill.receipt.amount)
                    self.assertTrue(bill.billing_period <= bill.receipt.payment_date <= today())
                previous = reading.current_reading
        with self.assertRaises(CommandError):
            call_command("seed_demo")
        self.assertEqual(Bill.objects.count(), 88)

"""Populate empty local registers. Never erase data or change accounts."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from billing import payments
from billing.corrections import correct_bill
from billing.generation import generate_bill
from billing.models import Bill, Consumer, MeterReading, Notification, Receipt, Tariff, User


HOUSEHOLDS = (
    "Amihan R Maliksi", "Benjie L Dalisay", "Clarita V Magtubo", "Danilo S Baluyot",
    "Elena M Panganiban", "Felino B Cabatingan", "Gina T Lumantas", "Hernan A Sabado",
    "Irene P Madarang", "Joel D Tinambac", "Katrina C Magbanua", "Lando E Dimaano",
    "Marites J Calumpang", "Nestor F Alon", "Olivia G Mapili", "Pablo N Bayani",
)


def recorded_on(day):
    # Keep automatic creation and audit timestamps on the simulated event date.
    stamp = datetime.combine(day, time.min, ZoneInfo("Asia/Manila"))
    return patch("django.utils.timezone.now", return_value=stamp)


class Command(BaseCommand):
    help = "Seed six months in an empty local demo with existing users and a published rate."

    def add_arguments(self, parser):
        parser.add_argument("--as-of", type=date.fromisoformat, default=payments.today())

    def handle(self, as_of, **options):
        if connection.vendor != "sqlite" or not (connection.is_in_memory_db() or (
            settings.DEBUG and Path(connection.settings_dict["NAME"]).resolve() ==
            settings.BASE_DIR.resolve() / "db.sqlite3"
        )):
            raise CommandError("Only local development SQLite is supported.")
        if as_of > payments.today():
            raise CommandError("Choose today or a past date.")
        self.populate(as_of)
        self.stdout.write(f"{Consumer.objects.count()} consumers, {Bill.objects.count()} bills, "
                          f"{Receipt.objects.count()} payments.")

    @transaction.atomic
    def populate(self, as_of):
        if any(model.objects.exists() for model in (Consumer, MeterReading, Bill, Receipt, Notification)):
            raise CommandError("Demo requires empty billing registers. Nothing replaced.")
        admin = User.objects.filter(is_active=True, is_superuser=True).order_by("pk").first()
        staff = User.objects.filter(is_active=True, user_type="staff", is_superuser=False).order_by("pk").first()
        rate = Tariff.for_period(as_of.replace(day=1))
        if not admin or not staff or not rate:
            raise CommandError("An active superuser, collector and applicable tariff are required.")
        months = [as_of.replace(day=1)]
        for _ in range(5):
            months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
        if not Tariff.for_period(months[0]):
            with recorded_on(months[0] - timedelta(days=1)):
                Tariff.objects.create(
                    effective_month=months[0], approved_by=admin,
                    reason="Demo only: historical baseline copied from the published rate.",
                    base_charge=rate.base_charge, included_volume=rate.included_volume,
                    unit_size=rate.unit_size, excess_charge=rate.excess_charge, rounding=rate.rounding,
                )
        for i, name in enumerate(HOUSEHOLDS, 1):
            first, initial, last = name.split()
            new = i == len(HOUSEHOLDS)
            with recorded_on(as_of if new else months[0] - timedelta(days=i)):
                consumer = Consumer(
                    first_name=first, middle_initial=initial, last_name=last,
                    contact_number=f"000{i:08d}", meter_number=f"MH-DEMO-{i:04d}",
                    address=f"Purok {1 + (i - 1) % 6}, Barangay Mahayahay",
                )
                consumer.full_clean()
                consumer.save()
            if new:
                continue
            previous = Decimal("0.0")
            for index, period in enumerate(months):
                if i == 15 and index >= 4:
                    break
                usage = Decimal(48 + (i * 43) % 185 + (index * 17 + i) % 33) / 10
                with recorded_on(period):
                    bill, _ = generate_bill({
                        "consumer": consumer.pk, "billing_period": period.strftime("%Y-%m"),
                        "previous_reading": str(previous), "current_reading": str(previous + usage),
                        "due_date": period.replace(day=28).isoformat(),
                        "tariff_id": Tariff.for_period(period).pk,
                    }, staff)
                if (i, index) == (2, 2):
                    with recorded_on(period.replace(day=2)):
                        bill = correct_bill(bill, {
                            "current_reading": str(previous + usage + 2),
                            "reason": "Meter log confirmed two additional cubic metres.",
                        }, admin)
                previous = bill.meter_reading.current_reading
                paid = period.replace(day=5 + (i * 7 + index) % 15)
                if paid > as_of or (index == 5 and i % 2) or (index == 4 and i in (3, 7)):
                    continue
                with recorded_on(paid):
                    receipt, _ = payments.collect(bill.pk, {
                        "amount": str(bill.amount), "payment_date": paid.isoformat(),
                    }, staff)
                if (i, index) == (4, 1):
                    with recorded_on(paid + timedelta(days=1)):
                        payments.correct(receipt.pk, {
                            "revision": 0, "payment_date": (paid - timedelta(days=1)).isoformat(),
                            "reason": "Date verified against the collection ledger.",
                        }, admin)
            if i == 15:
                with recorded_on(months[4]):
                    consumer.account_status = "disconnected"
                    consumer.save(update_fields=["account_status", "updated_at"])

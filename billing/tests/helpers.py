"""Synthetic data and transport isolation shared by the Django and browser tests."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from unittest.mock import patch

from django.test import override_settings

from billing.models import Bill, MeterReading, Tariff, User


class OfflineTestMixin:
    def setUp(self):
        super().setUp()
        self.tariff = Tariff.objects.create(
            effective_month=date(2020, 1, 1), base_charge=100, included_volume=10,
            excess_charge=10, unit_size=1, rounding=ROUND_HALF_UP,
            approved_by=User.objects.create_user("test_approver", user_type="admin"),
            reason="Synthetic baseline for regression tests",
        )
        self.enterContext(override_settings(
            TWILIO_ACCOUNT_SID="", TWILIO_AUTH_TOKEN="", TWILIO_PHONE_NUMBER="",
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        ))
        self.enterContext(patch("billing.notices.Client", side_effect=RuntimeError("SMS disabled")))


def profile(number=1):
    return {
        "first_name": f"Demo{number:03}",
        "middle_initial": "T",
        "last_name": "Sample",
        "contact_number": "00000000000",
        "address": "Test zone",
        "meter_number": f"TEST-{number:03}",
        "account_status": "active",
    }


def bill_data(consumer, **updates):
    return {
        "consumer": consumer.pk,
        "previous_reading": "0.0",
        "current_reading": "11.0",
        "billing_period": "2026-11",
        "due_date": "2026-12-15",
        **updates,
    }


def make_bill(consumer, *, current="11.0", status="unpaid"):
    period = date(2026, 11, 1)
    reading = MeterReading.objects.create(
        consumer=consumer, reading_date=period,
        previous_reading=Decimal("0"), current_reading=Decimal(current),
    )
    tariff = Tariff.for_period(period)
    return Bill.objects.create(
        tariff=tariff, amount=tariff.charge(reading.consumption),
        consumer=consumer, meter_reading=reading, billing_period=period,
        due_date=date(2026, 12, 15), status=status,
    )

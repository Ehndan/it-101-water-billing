"""Previous-reading rules shared by the new-bill form and API."""
from decimal import Decimal

from django.core.exceptions import ValidationError

from .models import MeterReading


class ReadingConflict(ValueError):
    """The client must reload the previous reading before submitting again."""


def reading_history(consumer):
    latest = consumer.meter_readings.order_by("-reading_date").first()
    period = consumer.bills.order_by("-billing_period").values_list("billing_period", flat=True).first()
    if period and (latest is None or latest.reading_date < period):
        raise ReadingConflict("The latest bill has no matching reading. Review the meter history.")
    if latest and latest.current_reading < 0:
        raise ReadingConflict("The stored meter reading is invalid. Review the meter history.")
    return latest, period


def parse_readings(data):
    """Normalize both values before comparing to an existing bill or a new reading."""
    try:
        supplied = MeterReading._meta.get_field("previous_reading").clean(
            str(data.get("previous_reading")), None
        )
        current = MeterReading._meta.get_field("current_reading").clean(
            str(data.get("current_reading")), None
        )
    except ValidationError as exc:
        raise ValueError("Enter valid meter readings with at most one decimal place.") from exc
    return supplied, current


def validated_readings(consumer, billing_date, supplied, current):
    """Use the stored value for calculation. The submitted value is a freshness check."""
    latest, _ = reading_history(consumer)
    if latest and latest.reading_date >= billing_date:
        raise ValueError("The billing period must follow the latest meter reading.")
    previous = latest.current_reading if latest else Decimal("0.0")
    if supplied != previous:
        raise ReadingConflict("The previous reading has changed. Reload it and check the bill preview.")
    if current <= previous:
        raise ValueError("Current reading must be greater than previous reading")
    return previous, current

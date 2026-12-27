"""Shared new-bill operation for the website and REST API."""
import random
import sqlite3
import time
from collections.abc import Mapping
from datetime import datetime

from django.db import IntegrityError, OperationalError, connection, transaction

from .models import Bill, Consumer, MeterReading, Tariff
from .readings import ReadingConflict, parse_readings, validated_readings


class GenerationError(Exception):
    def __init__(self, message, *, status=400, code="invalid_bill"):
        super().__init__(message)
        self.status = status
        self.code = code


def _existing_bill(consumer_id, period, due, previous, current):
    # Older databases can have billing-period dates other than the first of the month.
    bills = Bill.objects.select_related("meter_reading").filter(
        consumer_id=consumer_id, billing_period__year=period.year, billing_period__month=period.month,
    )
    try:
        bill = bills.get()
    except Bill.DoesNotExist:
        return None
    except Bill.MultipleObjectsReturned:
        raise GenerationError("Multiple bills exist for this month. Review the records.",
                              status=409, code="bill_conflict")

    reading = bill.meter_reading
    if (reading and reading.consumer_id == consumer_id and reading.reading_date == period
            and bill.billing_period == period and bill.due_date == due
            and reading.previous_reading == previous and reading.current_reading == current):
        return bill
    raise GenerationError(
        "This month already has a different bill. Check the existing bill before continuing.",
        status=409, code="bill_conflict",
    )


def quote(period, previous, current, expected_id=None):
    tariff = Tariff.for_period(period)
    if not tariff:
        raise GenerationError(
            "No approved water rate covers this month. Contact a barangay administrator.",
            status=409, code="tariff_missing",
        )
    if expected_id is not None and str(tariff.pk) != str(expected_id):
        raise GenerationError("The rate changed. Review the updated preview before submitting.",
                              status=409, code="tariff_changed")
    try:
        return tariff, tariff.charge(current - previous)
    except ValueError as exc:
        raise GenerationError(str(exc)) from exc


@transaction.atomic
def _write_pair(consumer_id, period, due, previous, current, user, expected_id):
    try:
        consumer = Consumer.objects.select_for_update().get(pk=consumer_id)
    except Consumer.DoesNotExist:
        raise GenerationError("Select an existing consumer.") from None

    # Check for a replay before comparing the previous reading with the new history.
    existing = _existing_bill(consumer_id, period, due, previous, current)
    if existing:
        return existing, False
    if consumer.account_status != "active":
        raise GenerationError("Only active consumers can receive new bills.")
    try:
        previous, current = validated_readings(consumer, period, previous, current)
    except ReadingConflict as exc:
        raise GenerationError(str(exc), status=409, code="reading_changed") from exc
    except ValueError as exc:
        raise GenerationError(str(exc)) from exc

    tariff, amount = quote(period, previous, current, expected_id)
    reading = MeterReading.objects.create(
        consumer=consumer, reading_date=period, previous_reading=previous,
        current_reading=current, created_by=user, last_modified_by=user,
    )
    bill = Bill.objects.create(
        consumer=consumer, meter_reading=reading, billing_period=period,
        tariff=tariff, amount=amount, due_date=due, created_by=user, last_modified_by=user,
    )
    return bill, True


def generate_bill(data, user):
    """Return (bill, created). Retries never edit a previously issued bill."""
    if not isinstance(data, Mapping):
        raise GenerationError("Provide bill details as an object.")
    try:
        consumer_id = int(str(data.get("consumer")))
        period = datetime.strptime(data.get("billing_period"), "%Y-%m").date()
        due = datetime.strptime(data.get("due_date"), "%Y-%m-%d").date()
    except (ValueError, TypeError) as exc:
        raise GenerationError("Provide a consumer, billing month and valid due date.") from exc
    if not 0 < consumer_id < 2**63:
        raise GenerationError("Select an existing consumer.")
    if due <= period:
        raise GenerationError("Due date must be after the billing period.")
    try:
        previous, current = parse_readings(data)
    except ValueError as exc:
        raise GenerationError(str(exc)) from exc

    values = (consumer_id, period, due, previous, current)
    # SQLite has no row-level SELECT FOR UPDATE. On contention, release the
    # transaction and retry validation from a fresh snapshot, with bounded jitter.
    for attempt in range(4):
        try:
            return _write_pair(*values, user, data.get("tariff_id"))
        except IntegrityError:
            # A competing insert may have won the unique constraint race.
            winner = _existing_bill(*values)
            if winner:
                return winner, False
            raise
        except OperationalError as exc:
            code = getattr(exc.__cause__, "sqlite_errorcode", None) or 0
            if connection.vendor != "sqlite" or (code & 0xff) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            if attempt == 3 or connection.in_atomic_block:
                raise GenerationError(
                    "Billing is busy. Retry the same submission shortly.",
                    status=503, code="billing_busy",
                ) from exc
            time.sleep(random.uniform(0.01, 0.03) * 2**attempt)

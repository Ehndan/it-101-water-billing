"""Adjust the latest unpaid reading without replacing its original rate."""
from datetime import date

from django.db import transaction

from .models import Bill, BillCorrection, Consumer, MeterReading
from .readings import parse_readings


def correction_blocker(bill):
    if bill.status != "unpaid":
        return "Paid bills are locked. A payment review is required."
    if not bill.tariff_id or not bill.meter_reading_id:
        return "This historical bill has no verified rate or reading. Review it separately."
    reading = bill.meter_reading
    if reading.consumer_id != bill.consumer_id or reading.reading_date != bill.billing_period:
        return "The recorded reading does not match this bill. Review the history."
    if (bill.consumer.meter_readings.filter(reading_date__gt=bill.billing_period).exists()
            or bill.consumer.bills.filter(billing_period__gt=bill.billing_period).exists()):
        return "A later reading or bill exists. Review the subsequent history first."


@transaction.atomic
def correct_bill(bill, data, user):
    if not (user.is_superuser or user.user_type == "admin"):
        raise ValueError("Only an administrator can correct bills.")
    Consumer.objects.select_for_update().get(pk=bill.consumer_id)
    bill = Bill.objects.select_for_update().get(pk=bill.pk)
    blocked = correction_blocker(bill)
    if blocked:
        raise ValueError(blocked)
    reading = MeterReading.objects.select_for_update().get(pk=bill.meter_reading_id)
    if (str(data.get("consumer", bill.consumer_id)) != str(bill.consumer_id)
            or data.get("status", bill.status) != bill.status
            or str(data.get("reading_date", reading.reading_date)) != str(reading.reading_date)
            or data.get("billing_period", bill.billing_period.strftime("%Y-%m")) != bill.billing_period.strftime("%Y-%m")):
        raise ValueError("The consumer, period and payment status cannot change here.")
    if str(data.get("tariff_id", bill.tariff_id)) != str(bill.tariff_id):
        raise ValueError("The rate does not match the original bill.")
    if data.get("version", bill.updated_at.isoformat()) != bill.updated_at.isoformat():
        raise ValueError("The bill changed. Reload it before correcting.")
    previous, current = parse_readings({
        "previous_reading": data.get("previous_reading", reading.previous_reading),
        "current_reading": data.get("current_reading", reading.current_reading),
    })
    if previous != reading.previous_reading or previous < 0 or current <= previous:
        raise ValueError("Keep the original previous reading and enter a larger current reading.")
    try:
        due = date.fromisoformat(str(data.get("due_date", bill.due_date)))
    except ValueError as exc:
        raise ValueError("Enter a valid due date.") from exc
    if due <= bill.billing_period:
        raise ValueError("Due date must be after the billing period.")
    reason = data.get("reason")
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 300:
        raise ValueError("Provide a correction reason of up to 300 characters.")
    if current == reading.current_reading and due == bill.due_date:
        raise ValueError("Change the current reading or the due date before saving.")
    amount = bill.tariff.charge(current - previous)
    BillCorrection.objects.create(
        bill=bill, actor=user, reason=reason.strip(), previous_reading=previous,
        old_current=reading.current_reading, new_current=current,
        old_charge=bill.amount, new_charge=amount, old_due=bill.due_date, new_due=due,
    )
    reading.current_reading = current
    reading.last_modified_by = user
    reading.save()
    bill.meter_reading = reading
    bill.amount = amount
    bill.due_date = due
    bill.last_modified_by = user
    bill.save(update_fields=["amount", "due_date", "last_modified_by", "updated_at"])
    return bill

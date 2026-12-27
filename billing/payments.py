"""Full settlements, audited corrections and payment-date reporting."""
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .models import Bill, PaymentCorrection, Receipt, User
from .permissions import administrator, operator


def today():
    return timezone.localdate(timezone=ZoneInfo("Asia/Manila"))


class PaymentError(ValueError):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


def payment_day(value, bill):
    try:
        day = date.fromisoformat(str(value))
    except ValueError as exc:
        raise PaymentError("Enter a valid payment date.") from exc
    if day < bill.billing_period.replace(day=1) or day > today():
        raise PaymentError("Payment date must be between the billing month and today.")
    return day


@transaction.atomic
def collect(bill_id, data, user):
    if not operator(user):
        raise PaymentError("Permission denied.", 403)
    if not isinstance(data, Mapping) or set(data) - {"amount", "payment_date", "csrfmiddlewaretoken"}:
        raise PaymentError("Submit only the full amount and payment date. Collector is automatic.")
    bill = Bill.objects.select_for_update().get(pk=bill_id)
    try:
        amount = Receipt._meta.get_field("amount").clean(str(data.get("amount", bill.amount)), None)
    except ValidationError as exc:
        raise PaymentError("Enter an amount with at most two decimal places.") from exc
    if amount != bill.amount or amount <= 0:
        raise PaymentError("Only the full outstanding amount can be recorded.")
    if bill.status == "paid":
        receipt = getattr(bill, "receipt", None)
        if not receipt:
            raise PaymentError("Already paid. Historical payment details are unknown.", 409)
        if (receipt.recorded_by_id != user.pk or amount != receipt.amount or
                str(data.get("payment_date", receipt.original_date)) != str(receipt.original_date)):
            raise PaymentError("A different payment is already recorded. Review bill history.", 409)
        return receipt, False
    day = payment_day(data.get("payment_date", today()), bill)
    changed = Bill.objects.filter(pk=bill.pk, status="unpaid", amount=amount).update(
        status="paid", last_modified_by=user, updated_at=timezone.now(),
    )
    if not changed:
        raise PaymentError("Bill changed. Review the current balance.", 409)
    bill.refresh_from_db()
    receipt = Receipt.objects.create(
        bill=bill, amount=amount, original_date=day, payment_date=day, recorded_by=user, collector=user,
    )
    return receipt, True


@transaction.atomic
def correct(receipt_id, data, user):
    if not administrator(user):
        raise PaymentError("Only administrators can correct a payment.", 403)
    if not isinstance(data, Mapping) or set(data) - {
        "payment_date", "collector", "reason", "revision", "csrfmiddlewaretoken",
    }:
        raise PaymentError("Only payment date and collector can be corrected.")
    receipt = Receipt.objects.select_for_update().get(pk=receipt_id)
    if str(data.get("revision")) != str(receipt.revision):
        raise PaymentError("Reload payment history before correcting this receipt.", 409)
    reason = data.get("reason")
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 300:
        raise PaymentError("Give a reason of up to 300 characters.")
    day = payment_day(data.get("payment_date", receipt.payment_date), receipt.bill)
    collector = receipt.collector
    if str(data.get("collector", collector.pk)) != str(collector.pk):
        try:
            pk = int(str(data["collector"]))
            if not 0 < pk < 2**63:
                raise ValueError
            collector = User.objects.get(pk=pk)
        except (ValueError, User.DoesNotExist) as exc:
            raise PaymentError("Choose a valid collector.") from exc
        if not operator(collector):
            raise PaymentError("Choose an active collector.")
    if day == receipt.payment_date and collector == receipt.collector:
        raise PaymentError("Change the payment date or collector first.")
    revision = receipt.revision + 1
    if not Receipt.objects.filter(pk=receipt.pk, revision=receipt.revision).update(
        payment_date=day, collector=collector, revision=revision,
    ):
        raise PaymentError("Payment changed. Review the latest correction.", 409)
    PaymentCorrection.objects.create(
        receipt=receipt, revision=revision, actor=user, reason=reason.strip(),
        old_date=receipt.payment_date, new_date=day, old_collector=receipt.collector, new_collector=collector,
    )
    receipt.refresh_from_db()
    return receipt


def collection_summary():
    """All dated receipts and the last six calendar months, by effective payment date."""
    start = today().replace(day=1)
    for _ in range(5):
        start = (start - timedelta(days=1)).replace(day=1)
    receipts = Receipt.objects.all()
    months = receipts.filter(payment_date__gte=start).annotate(
        month=TruncMonth("payment_date")
    ).values("month").annotate(total=Sum("amount")).order_by("month")
    unknown = Bill.objects.filter(status="paid", receipt__isnull=True)
    return {
        "total_collections": receipts.aggregate(total=Sum("amount"))["total"] or Decimal("0"),
        "unknown_paid_amount": unknown.aggregate(total=Sum("amount"))["total"] or Decimal("0"),
        "unknown_paid_count": unknown.count(),
        "monthly_collections": [
            {"month": row["month"].strftime("%b %Y"), "total": float(round(row["total"], 2))}
            for row in months
        ],
    }

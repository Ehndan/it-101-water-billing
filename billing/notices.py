"""One eligibility and outcome policy for website and API notice batches."""
import re
from collections.abc import Mapping
from datetime import datetime

from django.conf import settings
from twilio.rest import Client

from .models import Bill, Notification
from .payments import today
from .permissions import administrator


TEMPLATES = {
    "bill": "Dear {name}, your water bill for {month} is PHP {amount}. Due date: {due}.",
    "reminder": "Dear {name}, please settle the PHP {amount} balance for {month}. Due date: {due}.",
    "disconnection": "Dear {name}, the PHP {amount} balance for {month} was due {due}. "
                     "Please contact the barangay office to avoid disconnection.",
}
OUTCOMES = ("simulated", "accepted", "delivered", "failed", "unknown", "skipped")


def configured():
    return all((settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN, settings.TWILIO_PHONE_NUMBER))


def submit(client, phone, message):
    try:
        result = client.messages.create(body=message, from_=settings.TWILIO_PHONE_NUMBER, to=phone)
    except Exception:
        # A timeout may occur after provider acceptance. Do not retry automatically.
        return "unknown"
    if result.status == "delivered":
        return "delivered"
    if result.status in ("failed", "undelivered", "canceled"):
        return "failed"
    if result.status in ("queued", "accepted", "sending", "sent", "scheduled"):
        return "accepted"
    return "unknown"


def process(data, actor):
    if not administrator(actor):
        raise PermissionError
    if not isinstance(data, Mapping):
        raise ValueError("Provide notice details.")
    kind = data.get("notification_type")
    mode = data.get("mode", "simulate")
    if not isinstance(kind, str) or kind not in TEMPLATES or mode not in ("simulate", "sms"):
        raise ValueError("Select a valid notice type and delivery mode.")
    try:
        month = datetime.strptime(data.get("billing_period"), "%Y-%m").date()
    except (TypeError, ValueError) as exc:
        raise ValueError("Choose a valid billing month.") from exc
    if mode == "sms":
        if not configured():
            raise ValueError("SMS delivery is not configured.")
        if str(data.get("confirm")).lower() != "true":
            raise ValueError("Confirm live SMS delivery first.")

    bills = Bill.objects.filter(
        status="unpaid", billing_period__year=month.year, billing_period__month=month.month,
    ).select_related("consumer").order_by("pk")
    counts = dict.fromkeys(OUTCOMES, 0)
    client = None
    as_of = today()
    for bill in bills:
        phone = bill.consumer.contact_number.strip()
        message = TEMPLATES[kind].format(name=bill.consumer.get_full_name(), month=month.strftime("%B %Y"),
                                         amount=bill.amount, due=bill.due_date.strftime("%b %d, %Y"))
        if kind == "disconnection" and bill.due_date >= as_of:
            outcome, message = "skipped", "Bill is not overdue."
        elif not re.fullmatch(r"09[0-9]{9}", phone):
            outcome, message = "skipped", "Missing or invalid Philippine mobile number."
        elif mode == "simulate":
            outcome = "simulated"
        else:
            if client is None:
                try:
                    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
                except Exception as exc:
                    raise ValueError("Could not initialize SMS delivery.") from exc
            outcome = "attempting"
        notice = Notification.objects.create(
            bill=bill, notification_type=kind, initiated_by=actor, message=message, outcome=outcome,
        )
        if outcome == "attempting":
            if not Bill.objects.filter(pk=bill.pk, status="unpaid", amount=bill.amount,
                                       due_date=bill.due_date, consumer__contact_number=phone).exists():
                outcome = "skipped"
                notice.message = "Bill or contact changed before submission."
            else:
                outcome = submit(client, "+63" + phone[1:], message)
            notice.outcome = outcome
            notice.sent_successfully = outcome == "delivered"
            notice.save(update_fields=["outcome", "message", "sent_successfully"])
        counts[outcome] += 1
    total = sum(counts.values())
    summary = (f"{total} unpaid bills. " + ", ".join(f"{count} {name}" for name, count in counts.items()) + ".")
    if mode == "simulate":
        summary = "Simulation only. No SMS sent. " + summary
    return {"mode": mode, "total": total, "counts": counts, "message": summary,
            "success": not (counts["failed"] or counts["unknown"] or counts["skipped"]) and total > 0,
            "sent_count": counts["delivered"], "failed_count": counts["failed"]}

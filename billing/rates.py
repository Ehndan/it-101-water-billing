"""Review and publish barangay water rates. All previews use the billing calculator."""
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .generation import GenerationError, quote
from .models import Bill, Tariff
from .permissions import administrator, operator, require_role
from .readings import parse_readings


class RateForm(forms.ModelForm):
    effective_month = forms.DateField(
        label="First billing month", input_formats=["%Y-%m"],
        widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}),
    )

    class Meta:
        model = Tariff
        fields = ("effective_month", "base_charge", "included_volume", "excess_charge",
                  "unit_size", "rounding", "reason")
        labels = {
            "base_charge": "Base charge (₱)", "included_volume": "Included volume (m³)",
            "excess_charge": "Excess charge (₱)", "unit_size": "Charge applies per",
            "rounding": "Rounding rule", "reason": "Approval reason or resolution reference",
        }
        widgets = {field: forms.NumberInput(attrs={"min": 0})
                   for field in ("base_charge", "included_volume", "excess_charge")}

    def clean(self):
        values = super().clean()
        for name in ("base_charge", "included_volume", "excess_charge"):
            if name in values and values[name] < 0:
                self.add_error(name, "Enter a nonnegative value.")
        return values


def review(tariff, user):
    month = tariff.effective_month
    prior = Tariff.for_period(month)
    following = Tariff.objects.filter(effective_month__gt=month).order_by("effective_month").first()
    issued = Bill.objects.filter(billing_period__gte=month, tariff__isnull=False)
    if following:
        issued = issued.filter(billing_period__lt=following.effective_month)
    if issued.exists():
        raise ValueError("Bills already use an approved rate in this interval. Choose a later month.")
    levels = {Decimal(v) for v in ("9.9", "10", "10.1", "11", "15", "20")}
    levels.update((tariff.included_volume, tariff.included_volume + Decimal("0.1")))
    rows = []
    for volume in sorted(levels):
        before = prior.charge(volume) if prior else None
        after = tariff.charge(volume)
        rows.append((volume, before, after, after - before if prior else None))
    # Bind approval to the reviewed inputs, operator and adjacent versions.
    state = [user.pk, prior.pk if prior else None, following.pk if following else None]
    state.extend(str(getattr(tariff, field)) for field in RateForm.Meta.fields)
    return rows, state


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def manage_rates(request):
    if not administrator(request.user):
        raise PermissionDenied
    month = timezone.localdate(timezone=ZoneInfo("Asia/Manila")).replace(day=1)
    current = Tariff.for_period(month)
    initial = dict(base_charge="100.00", included_volume="10.0", excess_charge="10.00",
                   unit_size=Decimal("1.0"), rounding=ROUND_HALF_UP)
    if current:
        initial.update({name: getattr(current, name) for name in initial})
    initial["effective_month"] = (month + timedelta(days=32)).replace(day=1) if current else month
    form = RateForm(request.POST if request.method == "POST" else None, initial=initial)
    rows = token = None
    if form.is_valid():
        proposed = form.save(commit=False)
        proposed.approved_by = request.user
        try:
            with transaction.atomic():
                rows, state = review(proposed, request.user)
                if request.POST.get("action") == "publish":
                    saved = signing.loads(request.POST.get("review", ""), salt="water-rate", max_age=1800)
                    if saved != state:
                        raise ValueError("Details changed. Preview the rates again before approval.")
                    if request.POST.get("confirmed") != "yes":
                        raise ValueError("Confirm the reviewed month and charges before publishing.")
                    proposed.save()
                    messages.success(request, f"Water rate scheduled from {proposed.effective_month:%B %Y}.")
                    return redirect("manage_rates")
                token = signing.dumps(state, salt="water-rate")
        except signing.BadSignature:
            form.add_error(None, "Preview the rate again before publishing.")
        except ValueError as exc:
            form.add_error(None, str(exc))
        except (IntegrityError, OperationalError, ValidationError):
            form.add_error(None, "Could not publish this rate. Refresh the schedule and try again.")
    return render(request, "rates.html", {
        "form": form, "current": current, "month": month, "schedule": Tariff.objects.select_related("approved_by"),
        "rows": rows, "review": token,
    })


@login_required
@never_cache
@require_GET
@require_role(operator)
def preview(request):
    try:
        period = datetime.strptime(request.GET.get("billing_period", ""), "%Y-%m").date()
    except ValueError:
        return JsonResponse({"message": "Select a valid billing month."}, status=400)
    try:
        previous, current = parse_readings(request.GET)
        if previous < 0 or current <= previous:
            raise ValueError("Check the previous and current readings.")
        tariff, amount = quote(period, previous, current)
    except GenerationError as exc:
        return JsonResponse({"message": str(exc), "code": exc.code}, status=exc.status)
    except ValueError as exc:
        return JsonResponse({"message": str(exc)}, status=400)
    return JsonResponse({
        "tariff_id": tariff.pk, "rate": tariff.description, "amount": str(amount),
        "consumption": f"{current - previous:.1f}",
    })

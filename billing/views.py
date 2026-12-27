import logging
import re

from django.core.cache import cache
from django.utils.crypto import constant_time_compare
from django.views.decorators.debug import sensitive_post_parameters

from django.forms import modelform_factory
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Sum, Count, Q, Exists, OuterRef
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse, HttpResponseNotFound
from django.template.loader import render_to_string
from .models import User, Consumer, Bill, Notification, MeterReading
from datetime import datetime, timedelta
from django.urls import reverse
from .models import Receipt
from django.views.decorators.cache import never_cache

from .permissions import administrator, operator, require_role
from django.views.decorators.http import require_POST, require_http_methods
from . import generation, payments, notices
from .corrections import correct_bill, correction_blocker
from .readings import ReadingConflict, reading_history

logger = logging.getLogger(__name__)

def landing_page(request):
    return render(request, 'landing_page.html')

@never_cache
@sensitive_post_parameters("code")
@require_http_methods(["GET", "POST"])
def track_bill(request):
    context = {}
    if request.method == "POST":
        key = "bill-lookup:" + request.META.get("REMOTE_ADDR", "unknown")
        cache.add(key, 0, timeout=60)
        try:
            attempts = cache.incr(key)
        except ValueError:
            attempts = 1
        if attempts > 15:
            return render(request, "track_bill.html", {
                "lookup_error": "Too many attempts. Wait one minute and try again."
            }, status=429)
        code = request.POST.get("code", "").strip().upper()
        match = re.fullmatch(r"([1-9][0-9]{0,17})-[0-9A-F]{20}", code)
        bill = Bill.objects.filter(pk=int(match[1])).first() if match else None
        if bill and constant_time_compare(code, bill.tracking_code):
            context["current_bill"] = {
                "billing_period": bill.billing_period, "due_date": bill.due_date,
                "amount": bill.amount, "balance": bill.balance, "status": bill.status,
            }
        else:
            context["lookup_error"] = "No matching bill. Check the private code on your bill and try again."
    return render(request, "track_bill.html", context)


@login_required
@require_role(operator)
def dashboard(request):
    bills = Bill.objects.filter(status="unpaid").select_related("consumer", "meter_reading").order_by("-bill_id")
    today = payments.today()
    context = {
        "today": today,
        "total_consumers": Consumer.objects.count(),
        "active_bills": len(bills),
        "connected_meters": Consumer.objects.filter(account_status="active").count(),
        "ongoing_bills": bills,
        "can_report": administrator(request.user),
    }
    if context["can_report"]:
        summary = payments.collection_summary()
        totals = {row["month"]: row["total"] for row in summary["monthly_collections"]}
        # Keep gaps at zero without changing the public API's list of recorded months.
        month = today.replace(day=1)
        series = []
        for _ in range(6):
            label = month.strftime("%b %Y")
            series.insert(0, {"month": label, "total": totals.get(label, 0)})
            month = (month - timedelta(days=1)).replace(day=1)
        context.update(summary, series=series, this_month=series[-1]["total"])
        previous = series[-2]["total"]
        if previous:
            change = (series[-1]["total"] - previous) * 100 / previous
            context["comparison"] = f"{change:+.1f}% vs {series[-2]['month']}"
    return render(request, "dashboard.html", context)

@login_required
@require_role(operator)
def ongoing_bills(request):
    bills = Bill.objects.filter(status='unpaid').select_related('consumer', 'meter_reading').annotate(
        later_record=Exists(MeterReading.objects.filter(
            consumer_id=OuterRef("consumer_id"), reading_date__gt=OuterRef("billing_period")
        )) | Exists(Bill.objects.filter(
            consumer_id=OuterRef("consumer_id"), billing_period__gt=OuterRef("billing_period")
        ))
    ).order_by('-billing_period')
    consumers = Consumer.objects.filter(account_status='active')
    return render(request, 'ongoing_bills.html', {'bills': bills, 'consumers': consumers, 'today': payments.today()})

@login_required
@require_role(operator)
def bill_history(request):
    bills = Bill.objects.filter(status='paid').select_related('consumer', 'meter_reading', 'receipt__collector').order_by('-billing_period')
    collectors = {bill.receipt.collector for bill in bills if hasattr(bill, "receipt")}
    return render(request, 'bill_history.html', {
        "bills": bills, "can_report": administrator(request.user),
        "collectors": sorted(collectors, key=lambda user: user.username.casefold()),
    })

@login_required
@require_role(operator)
def consumers(request):
    consumers = Consumer.objects.annotate(
        has_records=Exists(Bill.objects.filter(consumer_id=OuterRef("pk"))) |
                    Exists(MeterReading.objects.filter(consumer_id=OuterRef("pk")))
    ).order_by('last_name', 'first_name')
    return render(request, 'consumers.html', {'consumers': consumers})

ConsumerForm = modelform_factory(Consumer, fields=(
    "first_name", "middle_initial", "last_name", "contact_number", "address", "meter_number", "account_status",
))


def _consumer_form(request, consumer=None):
    action = "Edit" if consumer else "Add"
    ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    data = None
    if request.method == "POST":
        data = request.POST.copy()
        data.setdefault("account_status", consumer.account_status if consumer else "active")
    form = ConsumerForm(data, instance=consumer)
    if form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("meter_number", "This meter number is already assigned.")
        else:
            message = "Consumer updated successfully." if consumer else "Consumer added successfully."
            if ajax:
                return JsonResponse({"status": "success", "message": message, "consumer": {
                    "id": saved.pk, "name": saved.get_full_name(), "contact": saved.contact_number,
                    "address": saved.address, "meter": saved.meter_number, "status": saved.account_status,
                }})
            messages.success(request, message)
            return redirect("consumers")
    if ajax and form.is_bound:
        errors = [f"{form[name].label}: {error}" for name, errors in form.errors.items() for error in errors]
        return JsonResponse({"status": "error", "message": " ".join(errors)}, status=400)
    return render(request, "consumer_form.html", {"form": form, "action": action},
                  status=400 if form.is_bound else 200)


@login_required
@require_role(operator)
@require_http_methods(["GET", "POST"])
def add_consumer(request):
    return _consumer_form(request)


@login_required
@require_role(operator)
def get_consumer_data(request, consumer_id):
    consumer = get_object_or_404(Consumer, consumer_id=consumer_id)
    return JsonResponse({
        'first_name': consumer.first_name,
        'middle_initial': consumer.middle_initial,
        'last_name': consumer.last_name,
        'contact_number': consumer.contact_number,
        'address': consumer.address,
        'meter_number': consumer.meter_number,
        'account_status': consumer.account_status
    })

@login_required
@require_role(administrator)
@require_http_methods(["GET", "POST"])
def edit_consumer(request, consumer_id):
    return _consumer_form(request, get_object_or_404(Consumer, pk=consumer_id))


@login_required
@require_role(administrator)
@require_POST
@transaction.atomic
def delete_consumer(request, consumer_id):
    consumer = get_object_or_404(Consumer.objects.select_for_update(), consumer_id=consumer_id)

    if request.POST.get("confirm") != str(consumer.pk):
        return JsonResponse({"status": "error", "message": "Confirm deletion first."}, status=400)
    if consumer.has_billing_history():
        message = 'Keep consumers with bills or meter readings. Disconnect the account instead.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'message': message}, status=409)
        messages.error(request, message)
        return redirect('consumers')
    try:
        # Store consumer name for message
        consumer_name = consumer.get_full_name()
        
        consumer.delete()
        
        messages.success(request, f'Consumer {consumer_name} has been deleted successfully.')
        
        # If it's an AJAX request, return JSON response
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'status': 'success',
                'message': f'Consumer {consumer_name} has been deleted successfully.'
            })
            
    except Exception as e:
        messages.error(request, 'An error occurred while deleting the consumer. Please try again.')
        
        # If it's an AJAX request, return JSON response
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'status': 'error',
                'message': 'An error occurred while deleting the consumer. Please try again.'
            }, status=500)
    
    return redirect('consumers')

@login_required
@require_role(operator)
def generate_bill(request):
    if request.method != 'POST':
        return redirect('ongoing_bills')

    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    try:
        bill, created = generation.generate_bill(request.POST, request.user)
    except generation.GenerationError as exc:
        if ajax:
            return JsonResponse({'status': 'error', 'code': exc.code, 'message': str(exc)}, status=exc.status)
        messages.error(request, str(exc))
    except Exception:
        logger.exception("Bill generation failed")
        message = 'Could not generate the bill. Please try again.'
        if ajax:
            return JsonResponse({'status': 'error', 'message': message}, status=500)
        messages.error(request, message)
    else:
        message = ('Bill generated successfully.' if created else
                   f'Bill #{bill.pk} already exists. No new bill was created.')
        messages.success(request, message)
        if ajax:
            return JsonResponse({
                'status': 'success', 'created': created, 'bill_id': bill.pk,
                'message': message, 'redirect': reverse('ongoing_bills'),
            })
    return redirect('ongoing_bills')

@login_required
@require_role(operator)
@require_POST
def mark_bill_paid(request, bill_id):
    get_object_or_404(Bill, pk=bill_id)
    try:
        receipt, created = payments.collect(bill_id, request.POST, request.user)
    except payments.PaymentError as exc:
        return JsonResponse({"status": "error", "message": str(exc)}, status=exc.status)
    except (IntegrityError, OperationalError):
        return JsonResponse({"status": "error", "message": "Payment unavailable. Refresh and retry."}, status=503)
    bill = receipt.bill
    message = "Payment recorded." if created else "Payment already recorded."
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({
            "status": "success", "message": message, "created": created, "receipt_id": receipt.pk,
            "bill": {"id": bill.pk, "consumer": bill.consumer.get_full_name(),
                     "amount": str(bill.amount), "status": bill.status},
        })
    messages.success(request, message)
    return redirect("ongoing_bills")


@login_required
@require_role(administrator)
@require_http_methods(["GET", "POST"])
@never_cache
def payment_history(request, receipt_id):
    receipt = get_object_or_404(Receipt, pk=receipt_id)
    dialog = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    error, status = None, 200
    if request.method == "POST":
        try:
            payments.correct(receipt.pk, request.POST, request.user)
        except payments.PaymentError as exc:
            error, status = str(exc), exc.status
        except (IntegrityError, OperationalError):
            error, status = "Payment unavailable. Refresh and retry.", 503
        else:
            if not dialog:
                messages.success(request, "Payment correction recorded.")
                return redirect("payment_history", receipt_id=receipt.pk)
            receipt.refresh_from_db()
        if dialog and error:
            return JsonResponse({"message": error}, status=status)
    collectors = User.objects.filter(
        Q(pk=receipt.collector_id) | Q(is_active=True, user_type__in=["staff", "admin"]) |
        Q(is_active=True, is_superuser=True)
    ).order_by("username")
    return render(request, "receipt_panel.html" if dialog else "payment_history.html", {
        "dialog": dialog,
        "receipt": receipt, "today": payments.today(), "collectors": collectors, "error": error,
        "history": receipt.corrections.select_related("actor", "old_collector", "new_collector").order_by("revision"),
    }, status=status)


@login_required
@require_role(administrator)
def edit_bill(request, bill_id):
    bill = get_object_or_404(Bill, bill_id=bill_id)
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    error = correction_blocker(bill)
    code = 409
    if not error and request.method == 'POST':
        try:
            bill = correct_bill(bill, request.POST, request.user)
        except ValueError as exc:
            error, code = str(exc), 400
        except OperationalError:
            error, code = 'Billing is busy. Reload the bill and try again.', 503
        else:
            if not ajax:
                messages.success(request, 'Bill correction recorded.')
                return redirect('ongoing_bills')
    if error:
        if ajax:
            return JsonResponse({'status': 'error', 'message': error}, status=code)
        messages.error(request, error)
        return redirect('ongoing_bills')
    dialog = ajax and request.method == "GET" and request.GET.get("dialog") == "1"
    if ajax and not dialog:
        reading = bill.meter_reading
        return JsonResponse({'status': 'success', 'bill': {
            'id': bill.pk, 'consumer': bill.consumer.get_full_name(),
            'current_reading': str(reading.current_reading), 'previous_reading': str(reading.previous_reading),
            'consumption': str(reading.consumption), 'amount': str(bill.amount),
            'due_date': str(bill.due_date), 'status': bill.status, 'version': bill.updated_at.isoformat(),
        }})
    return render(request, 'correction_form.html' if dialog else 'correct_bill.html', {
        'dialog': dialog,
        'bill': bill, 'history': bill.corrections.select_related('actor').order_by('-recorded_at'),
    })


@login_required
@require_role(administrator)
def delete_bill(request, bill_id):
    return JsonResponse({'status': 'error', 'message': 'Issued bills must be retained.'}, status=403)


@login_required
@require_role(operator)
def print_bills(request):
    if request.method == 'POST':
        billing_period = request.POST.get('billing_period', '').strip()
        bill_status = request.POST.get('bill_status', 'all').strip()
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        
        # Validate billing period
        if not billing_period:
            if is_ajax:
                return JsonResponse({'status': 'error', 'message': 'Please select a billing period.'}, status=400)
            return HttpResponse('Please select a billing period.', status=400)
        
        try:
            # Convert YYYY-MM to YYYY-MM-DD by adding the first day of the month
            billing_date = datetime.strptime(billing_period + '-01', '%Y-%m-%d').date()
        except (ValueError, TypeError):
            if is_ajax:
                return JsonResponse({'status': 'error', 'message': 'Invalid billing period format. Please select a valid month.'}, status=400)
            return HttpResponse('Invalid billing period format. Please select a valid month.', status=400)
        
        try:
            # Filter bills for the entire month
            bills = Bill.objects.filter(
                billing_period__year=billing_date.year,
                billing_period__month=billing_date.month
            ).select_related('consumer', 'meter_reading', 'tariff')
            
            # Apply status filter if not 'all'
            if bill_status != 'all' and bill_status in ['paid', 'unpaid']:
                bills = bills.filter(status=bill_status)
            
            # Order by consumer name
            bills = bills.order_by('consumer__last_name', 'consumer__first_name')
            
            if not bills.exists():
                if is_ajax:
                    return JsonResponse({'status': 'empty', 'message': 'No bills found for the selected period and status.'}, status=404)
                return HttpResponseNotFound('No bills found for the selected period and status.')
            
            # AJAX: return rendered HTML to open in a new window via JS
            if is_ajax:
                html = render_to_string('bill_print_template.html', {
                    'bills': bills,
                    'show_form': False,
                    'single_bill': False
                }, request=request)
                return JsonResponse({'status': 'ok', 'html': html})
            
            # Non-AJAX fallback: render full page
            return render(request, 'bill_print_template.html', {'bills': bills, 'show_form': False})
        except Exception as e:
            if is_ajax:
                return JsonResponse({'status': 'error', 'message': 'An error occurred while retrieving bills. Please try again.'}, status=500)
            return HttpResponse('An error occurred while retrieving bills. Please try again.', status=500)
    
    # Handle GET request for individual bill printing
    bill_id = request.GET.get('bill_id', '').strip()
    if bill_id:
        if not (bill_id.isascii() and bill_id.isdecimal() and len(bill_id) <= 19 and 0 < int(bill_id) < 2**63):
            return HttpResponse("Invalid bill ID.", status=400)
        try:
            bill = Bill.objects.select_related('consumer', 'meter_reading', 'tariff').get(bill_id=bill_id)
            bills = [bill]
            return render(request, 'bill_print_template.html', {
                'bills': bills,
                'show_form': False,
                'single_bill': True
            })
        except Bill.DoesNotExist:
            return HttpResponseNotFound('Bill not found.')
        except Exception as e:
            return HttpResponse('An error occurred while retrieving the bill.', status=500)
        
    return render(request, 'bill_print_template.html', {'bills': [], 'show_form': True})

@login_required
@require_role(administrator)
@require_http_methods(["GET", "POST"])
@never_cache
def send_notifications(request):
    error = None
    if request.method == "POST":
        try:
            result = notices.process(request.POST, request.user)
        except ValueError as exc:
            error = str(exc)
        else:
            request.session["notice_summary"] = result
            return redirect("send_notifications")
    return render(request, "send_notifications.html", {
        "error": error, "summary": request.session.pop("notice_summary", None),
        "templates": notices.TEMPLATES, "can_send": notices.configured(), "today": payments.today(),
        "recent": Notification.objects.select_related("initiated_by").order_by("-pk")[:20],
    }, status=400 if error else 200)


@login_required
@require_role(operator)
@never_cache
def get_last_reading(request, consumer_id):
    consumer = get_object_or_404(Consumer, consumer_id=consumer_id)
    try:
        last_reading, period = reading_history(consumer)
    except ReadingConflict as exc:
        return JsonResponse({'message': str(exc)}, status=409)
    
    response_data = {
        'consumer_id': consumer.pk,
        'has_reading': last_reading is not None,
        'last_reading': float(last_reading.current_reading) if last_reading else 0.0,
        'reading_date': last_reading.reading_date.isoformat() if last_reading else None,
        'latest_bill_period': period.isoformat() if period else None
    }
    
    return JsonResponse(response_data)

@login_required
@require_role(administrator)
@transaction.atomic
def generate_monthly_report(request):
    report_month = request.GET.get('report_month', '')
    report_type = request.GET.get('report_type', 'summary')
    
    if not report_month:
        return HttpResponse('Please select a report month.', status=400)
    
    try:
        # Parse YYYY-MM to date
        report_date = datetime.strptime(report_month + '-01', '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return HttpResponse('Invalid report month format.', status=400)
    
    # Get all bills for the selected month
    bills = Bill.objects.filter(
        billing_period__year=report_date.year,
        billing_period__month=report_date.month
    ).select_related('consumer', 'meter_reading', 'receipt').order_by('consumer__last_name', 'consumer__first_name')
    
    receipts = Receipt.objects.filter(
        payment_date__year=report_date.year, payment_date__month=report_date.month,
    ).select_related("bill", "collector").order_by("payment_date", "pk")
    unknown = bills.filter(status="paid", receipt__isnull=True)
    # Calculate statistics
    total_bills = bills.count()
    paid_bills = bills.filter(status='paid').count()
    unpaid_bills = bills.filter(status='unpaid').count()
    total_amount = bills.aggregate(Sum('amount'))['amount__sum'] or 0
    total_paid = bills.filter(status='paid').aggregate(Sum('amount'))['amount__sum'] or 0
    total_unpaid = bills.filter(status='unpaid').aggregate(Sum('amount'))['amount__sum'] or 0
    total_consumption = sum([b.meter_reading.consumption for b in bills if b.meter_reading])
    
    # Active consumers count
    active_consumers = Consumer.objects.filter(account_status='active').count()
    
    context = {
        'report_month': report_date.strftime('%B %Y'),
        'report_date': report_date,
        'report_type': report_type,
        'bills': bills,
        'total_bills': total_bills,
        'paid_bills': paid_bills,
        'unpaid_bills': unpaid_bills,
        'total_amount': total_amount,
        'total_paid': total_paid,
        'total_unpaid': total_unpaid,
        'total_consumption': total_consumption,
        'active_consumers': active_consumers,
        "paid_share": paid_bills / total_bills * 100 if total_bills else 0,
        "collection_rate": total_paid * 100 / total_amount if total_amount else 0,
        "receipts": receipts,
        "collected": receipts.aggregate(total=Sum("amount"))["total"] or 0,
        "unknown_count": unknown.count(),
        "unknown_amount": unknown.aggregate(total=Sum("amount"))["total"] or 0,
    }
    
    return render(request, 'monthly_report.html', context)

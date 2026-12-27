"""
API Views for Water Billing System using Django REST Framework.

Handles all API endpoints for User, Consumer, MeterReading, Bill, and Notification models.
"""

import logging

from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.authtoken.models import Token
from django.contrib.auth import authenticate, login, logout
from django.db.models import Q
from django.db import IntegrityError, OperationalError, transaction
from datetime import datetime

from .models import User, Consumer, MeterReading, Bill, Notification
from .serializers import (
    UserSerializer, LoginSerializer, ConsumerSerializer,
    MeterReadingSerializer, BillSerializer, NotificationSerializer,
    DashboardStatsSerializer
)
from .permissions import AdminAccess, BillingAccess, administrator
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from . import generation, payments, notices
from .serializers import ReceiptSerializer
from .corrections import correct_bill

logger = logging.getLogger(__name__)


def required_record_id(request, field):
    value = request.query_params.get(field, "").strip()
    if not value:
        raise ValidationError({"error": f"{field} query parameter is required"})
    if not (value.isascii() and value.isdecimal() and len(value) <= 19 and 0 < int(value) < 2**63):
        raise ValidationError({"error": f"Invalid {field}."})
    return int(value)


@method_decorator(csrf_protect, name="dispatch")
class AuthViewSet(APIView):
    """Handle user authentication endpoints."""
    permission_classes = [permissions.AllowAny]

    def post(self, request, action_type):
        """Handle login/logout/register."""
        if action_type == 'login':
            return self.login(request)
        elif action_type == 'logout':
            return self.logout(request)
        elif action_type == 'register':
            return Response({"error": "Contact the account administrator."}, status=403)
        return Response(
            {'error': 'Invalid action'}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    def login(self, request):
        """Login user and return token."""
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        login(request, user)
        return Response({
            'success': True,
            'message': 'Logged in successfully',
            'user': UserSerializer(user).data
        })

    def logout(self, request):
        """Logout user."""
        logout(request)
        return Response({
            'success': True,
            'message': 'Logged out successfully'
        })

class ConsumerViewSet(viewsets.ModelViewSet):
    """
    ViewSet for Consumer management.

    Provides CRUD operations for water consumers.
    """
    queryset = Consumer.objects.all().order_by('last_name', 'first_name')
    serializer_class = ConsumerSerializer
    staff_writes = {"create"}
    permission_classes = [BillingAccess]
    search_fields = ['first_name', 'last_name', 'meter_number', 'contact_number']
    ordering_fields = ['created_at', 'last_name', 'first_name']

    @transaction.atomic
    def perform_destroy(self, instance):
        instance = Consumer.objects.select_for_update().get(pk=instance.pk)
        if instance.has_billing_history():
            raise ValidationError("Keep consumers with bills or meter readings. Disconnect the account instead.")
        if not hasattr(self.request.data, "get") or str(self.request.data.get("confirm")) != str(instance.pk):
            raise ValidationError("Confirm deletion with the record ID.")
        instance.delete()

    @action(detail=True, methods=['get'])
    def bills(self, request, pk=None):
        """Get all bills for a consumer."""
        consumer = self.get_object()
        bills = consumer.bills.select_related('tariff', 'meter_reading__created_by', 'created_by', 'receipt__collector', 'consumer').order_by('-billing_period')
        serializer = BillSerializer(bills, many=True)
        return Response({
            'consumer': ConsumerSerializer(consumer).data,
            'bills': serializer.data
        })

    @action(detail=True, methods=['get'])
    def unpaid_bills(self, request, pk=None):
        """Get unpaid bills for a consumer."""
        consumer = self.get_object()
        bills = consumer.bills.filter(status='unpaid').select_related('tariff', 'meter_reading').order_by('due_date')
        serializer = BillSerializer(bills, many=True)
        return Response({
            'consumer': ConsumerSerializer(consumer).data,
            'unpaid_bills': serializer.data,
            'total_unpaid': sum(float(bill.amount) for bill in bills)
        })

    @action(detail=False, methods=['get'])
    def active(self, request):
        """Get all active consumers."""
        consumers = self.queryset.filter(account_status='active')
        serializer = self.get_serializer(consumers, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def disconnected(self, request):
        """Get all disconnected consumers."""
        consumers = self.queryset.filter(account_status='disconnected')
        serializer = self.get_serializer(consumers, many=True)
        return Response(serializer.data)


class MeterReadingViewSet(viewsets.ModelViewSet):
    """
    ViewSet for MeterReading management.

    Provides CRUD operations for meter readings.
    """
    queryset = MeterReading.objects.all().order_by('-reading_date')
    serializer_class = MeterReadingSerializer
    permission_classes = [BillingAccess]
    search_fields = ['consumer__first_name', 'consumer__last_name']
    ordering_fields = ['reading_date', 'consumer']

    def perform_create(self, serializer):
        """Set created_by user on creation."""
        serializer.save(
            created_by=self.request.user,
            last_modified_by=self.request.user
        )

    def perform_update(self, serializer):
        reading = serializer.instance
        if hasattr(reading, "bill"):
            try:
                bill = correct_bill(reading.bill, self.request.data, self.request.user)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            except OperationalError as exc:
                raise ValidationError("Billing is busy. Reload and try again.") from exc
            serializer.instance = bill.meter_reading
        else:
            serializer.save(last_modified_by=self.request.user)

    def perform_destroy(self, instance):
        if hasattr(instance, "bill"):
            raise ValidationError("An issued bill requires this reading.")
        if not hasattr(self.request.data, "get") or str(self.request.data.get("confirm")) != str(instance.pk):
            raise ValidationError("Confirm deletion with the record ID.")
        instance.delete()

    @action(detail=False, methods=['get'])
    def by_consumer(self, request):
        """Get meter readings for a specific consumer."""
        consumer_id = required_record_id(request, "consumer_id")
        
        readings = self.queryset.filter(consumer_id=consumer_id)
        serializer = self.get_serializer(readings, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def latest(self, request):
        """Get latest meter reading for each consumer."""
        consumer_id = required_record_id(request, "consumer_id")
        
        reading = self.queryset.filter(consumer_id=consumer_id).first()
        if not reading:
            return Response(
                {'error': 'No readings found for this consumer'},
                status=status.HTTP_404_NOT_FOUND
            )
        serializer = self.get_serializer(reading)
        return Response(serializer.data)


class BillViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for Bill management.

    Issued bills can only change through dedicated billing operations.
    """
    queryset = Bill.objects.select_related(
        'tariff', 'meter_reading', 'meter_reading__created_by', 'consumer', 'created_by', 'receipt__collector'
    ).order_by('-billing_period')
    serializer_class = BillSerializer
    staff_writes = {"generate", "mark_paid"}
    permission_classes = [BillingAccess]
    search_fields = ['consumer__first_name', 'consumer__last_name', 'bill_id']
    ordering_fields = ['billing_period', 'due_date', 'amount', 'status']

    @action(detail=False, methods=['post'])
    def generate(self, request):
        """Generate a bill or return the matching bill on retry."""
        data = request.data
        try:
            bill, created = generation.generate_bill(data, request.user)
        except generation.GenerationError as exc:
            return Response({'error': str(exc), 'code': exc.code}, status=exc.status)
        except Exception:
            logger.exception("API bill generation failed")
            return Response(
                {'error': 'Could not generate the bill. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response({
            'success': True,
            'created': created,
            'message': 'Bill generated successfully' if created else 'Matching bill already exists',
            'bill': BillSerializer(bill).data,
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def mark_paid(self, request, pk=None):
        """Mark a bill as paid."""
        bill = self.get_object()
        try:
            receipt, created = payments.collect(bill.pk, request.data, request.user)
        except payments.PaymentError as exc:
            return Response({"error": str(exc)}, status=exc.status)
        except (IntegrityError, OperationalError):
            return Response({"error": "Payment unavailable. Refresh and retry."}, status=503)
        return Response({
            "success": True, "created": created,
            "message": "Payment recorded" if created else "Payment already recorded",
            "bill": BillSerializer(receipt.bill).data,
        })

    @action(detail=True, methods=["post"])
    def correct_payment(self, request, pk=None):
        bill = self.get_object()
        if not hasattr(bill, "receipt"):
            return Response({"error": "No recorded payment to correct."}, status=409)
        try:
            receipt = payments.correct(bill.receipt.pk, request.data, request.user)
        except payments.PaymentError as exc:
            return Response({"error": str(exc)}, status=exc.status)
        except (IntegrityError, OperationalError):
            return Response({"error": "Payment unavailable. Refresh and retry."}, status=503)
        return Response({"receipt": ReceiptSerializer(receipt).data})

    @action(detail=False, methods=['get'])
    def unpaid(self, request):
        """Get all unpaid bills."""
        bills = self.queryset.filter(status='unpaid').order_by('due_date')
        serializer = self.get_serializer(bills, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def paid(self, request):
        """Get all paid bills."""
        bills = self.queryset.filter(status='paid').order_by('-billing_period')
        serializer = self.get_serializer(bills, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def by_period(self, request):
        """Get bills for a specific period."""
        period = request.query_params.get('period')
        if not period:
            return Response(
                {'error': 'period query parameter is required (format: YYYY-MM)'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            billing_date = datetime.strptime(f"{period}-01", '%Y-%m-%d').date()
            bills = self.queryset.filter(
                billing_period__year=billing_date.year,
                billing_period__month=billing_date.month
            )
            serializer = self.get_serializer(bills, many=True)
            return Response(serializer.data)
        except ValueError:
            return Response(
                {'error': 'Invalid period format. Use YYYY-MM'},
                status=status.HTTP_400_BAD_REQUEST
            )

    @action(detail=False, methods=['get'])
    def overdue(self, request):
        """Get all overdue bills."""
        bills = self.queryset.filter(
            status='unpaid',
            due_date__lt=payments.today()
        ).order_by('due_date')
        serializer = self.get_serializer(bills, many=True)
        return Response(serializer.data)


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for Notification management.

    Provides read operations for notifications and sending capabilities.
    """
    queryset = Notification.objects.all().order_by('-sent_at')
    serializer_class = NotificationSerializer
    permission_classes = [AdminAccess]
    search_fields = ['bill__consumer__first_name', 'bill__consumer__last_name']
    ordering_fields = ['sent_at', 'notification_type']

    @action(detail=False, methods=['post'])
    def send_bulk(self, request):
        try:
            return Response(notices.process(request.data, request.user))
        except ValueError as exc:
            return Response({"error": str(exc)}, status=400)

    @action(detail=False, methods=['get'])
    def by_bill(self, request):
        """Get notifications for a specific bill."""
        bill_id = required_record_id(request, "bill_id")

        notifications = self.queryset.filter(bill_id=bill_id)
        serializer = self.get_serializer(notifications, many=True)
        return Response(serializer.data)


class DashboardAPIView(APIView):
    """API endpoint for dashboard statistics."""
    permission_classes = [BillingAccess]

    def get(self, request):
        """Get dashboard statistics."""
        total_consumers = Consumer.objects.count()
        active_bills = Bill.objects.filter(status='unpaid').count()
        connected_meters = Consumer.objects.filter(account_status='active').count()
        if not administrator(request.user):
            return Response({"success": True, "total_consumers": total_consumers,
                             "active_bills": active_bills, "connected_meters": connected_meters})
        summary = payments.collection_summary()
        return Response({
            'success': True,
            'total_consumers': total_consumers,
            'active_bills': active_bills,
            'connected_meters': connected_meters,
            **summary,
        })

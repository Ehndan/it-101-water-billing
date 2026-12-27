from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.crypto import salted_hmac
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator

class User(AbstractUser):
    USER_TYPE_CHOICES = (
        ('admin', 'Barangay Admin'),
        ('staff', 'Barangay Staff'),
    )
    user_type = models.CharField(max_length=10, choices=USER_TYPE_CHOICES)
    contact_number = models.CharField(max_length=11, blank=True)

    def __str__(self):
        return f"{self.get_full_name()} ({self.user_type})"

class Consumer(models.Model):
    ACCOUNT_STATUS_CHOICES = (
        ('active', 'Active'),
        ('disconnected', 'Disconnected'),
    )
    
    consumer_id = models.AutoField(primary_key=True)
    first_name = models.CharField(max_length=100)
    middle_initial = models.CharField(max_length=1, blank=True)
    last_name = models.CharField(max_length=100)
    contact_number = models.CharField(
        max_length=11,
        validators=[RegexValidator(regex=r'^\d{11}$', message='Contact number must be 11 digits')]
    )
    address = models.TextField()
    meter_number = models.CharField(max_length=50, unique=True)
    account_status = models.CharField(max_length=20, choices=ACCOUNT_STATUS_CHOICES, default='active')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.first_name} {self.middle_initial}. {self.last_name}"

    def has_billing_history(self):
        return self.bills.exists() or self.meter_readings.exists()

    def get_full_name(self):
        if self.middle_initial:
            return f"{self.first_name} {self.middle_initial}. {self.last_name}"
        return f"{self.first_name} {self.last_name}"

class MeterReading(models.Model):
    reading_id = models.AutoField(primary_key=True)
    consumer = models.ForeignKey(Consumer, on_delete=models.CASCADE, related_name='meter_readings')
    reading_date = models.DateField()
    previous_reading = models.DecimalField(max_digits=10, decimal_places=1)
    current_reading = models.DecimalField(max_digits=10, decimal_places=1)
    consumption = models.DecimalField(max_digits=10, decimal_places=1, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='readings_created')
    last_modified_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='readings_modified')

    def save(self, *args, **kwargs):
        # Calculate consumption
        self.consumption = self.current_reading - self.previous_reading
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Reading for {self.consumer.get_full_name()} on {self.reading_date}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['consumer', 'reading_date'],
                name='unique_consumer_reading_date'
            )
        ]

class Tariff(models.Model):
    """A published monthly schedule. Only new versions can be added."""
    effective_month = models.DateField(unique=True)
    base_charge = models.DecimalField(max_digits=10, decimal_places=2)
    included_volume = models.DecimalField(max_digits=10, decimal_places=1)
    excess_charge = models.DecimalField(max_digits=10, decimal_places=2)
    unit_size = models.DecimalField(max_digits=2, decimal_places=1, choices=[
        (Decimal("1.0"), "1 m³"), (Decimal("0.1"), "0.1 m³"),
    ])
    rounding = models.CharField(max_length=16, choices=[
        (ROUND_HALF_UP, "Nearest cent, ties up"),
        (ROUND_HALF_EVEN, "Nearest cent, ties to even"),
    ])
    approved_by = models.ForeignKey(User, on_delete=models.PROTECT)
    approved_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=300)

    class Meta:
        ordering = ["-effective_month"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(effective_month__day=1, base_charge__gte=0, included_volume__gte=0,
                               excess_charge__gte=0, unit_size__in=[Decimal("1"), Decimal("0.1")],
                               rounding__in=[ROUND_HALF_EVEN, ROUND_HALF_UP]),
                name="valid_monthly_tariff",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding or self.pk is not None:
            raise ValidationError("Published rates are permanent. Schedule a new month.")
        self.full_clean()
        return super().save(*args, **kwargs)

    @classmethod
    def for_period(cls, period):
        return cls.objects.filter(effective_month__lte=period).first()

    @property
    def per_m3(self):
        return (self.excess_charge / self.unit_size).quantize(Decimal("0.01"))

    @property
    def description(self):
        return (f"₱{self.base_charge:.2f} through {self.included_volume} m³, "
                f"then ₱{self.per_m3:.2f} per m³")

    def charge(self, consumption):
        excess = max(Decimal(0), consumption - self.included_volume)
        amount = (self.base_charge + excess * self.per_m3).quantize(
            Decimal("0.01"), rounding=self.rounding,
        )
        if amount > Decimal("99999999.99"):
            raise ValueError("The charge exceeds the bill amount limit. Review the reading and rate.")
        return amount


class Bill(models.Model):
    BILL_STATUS_CHOICES = (
        ('unpaid', 'Unpaid'),
        ('paid', 'Paid'),
    )
    
    bill_id = models.AutoField(primary_key=True)
    consumer = models.ForeignKey(Consumer, on_delete=models.PROTECT, related_name='bills')
    meter_reading = models.OneToOneField(MeterReading, on_delete=models.PROTECT, related_name='bill', null=True)
    billing_period = models.DateField()
    # NULL is reserved for pre-schedule bills. Never infer their historical rate.
    tariff = models.ForeignKey(Tariff, on_delete=models.PROTECT, null=True, editable=False)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(max_length=10, choices=BILL_STATUS_CHOICES, default='unpaid')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='bills_created')
    last_modified_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='bills_modified')

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['consumer', 'billing_period'],
                name='unique_consumer_billing_period'
            )
        ]

    @property
    def tracking_code(self):
        # Bind to this issuance so a reused primary key cannot open another bill.
        value = f"{self.pk}:{self.created_at.isoformat()}"
        tag = salted_hmac("billing.tracking.v1", value, algorithm="sha256").hexdigest()[:20].upper()
        return f"{self.pk}-{tag}"

    @property
    def charge_breakdown(self):
        """Only itemize charges when the original rate explains the stored total."""
        if not self.tariff_id or not self.meter_reading_id:
            return None
        usage = self.meter_reading.consumption
        if usage is None or usage < 0 or self.tariff.charge(usage) != self.amount:
            return None
        return {
            "excess": max(Decimal("0"), usage - self.tariff.included_volume),
            "extra_charge": self.amount - self.tariff.base_charge,
        }

    @property
    def balance(self):
        return Decimal("0.00") if self.status == "paid" else self.amount

    def __str__(self):
        return f"Bill #{self.bill_id} - {self.consumer.get_full_name()}"

class Receipt(models.Model):
    """One full settlement. Only the effective date and collector can be corrected."""
    bill = models.OneToOneField(Bill, on_delete=models.PROTECT, related_name="receipt")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="receipts_entered")
    original_date = models.DateField()
    payment_date = models.DateField(db_index=True)
    collector = models.ForeignKey(User, on_delete=models.PROTECT, related_name="receipts_collected")
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_receipt_amount"),
        ]


class PaymentCorrection(models.Model):
    receipt = models.ForeignKey(Receipt, on_delete=models.PROTECT, related_name="corrections")
    revision = models.PositiveIntegerField()
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=300)
    old_date = models.DateField()
    new_date = models.DateField()
    old_collector = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    new_collector = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["receipt", "revision"], name="unique_payment_revision"),
        ]


class BillCorrection(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.PROTECT, related_name="corrections")
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=300)
    previous_reading = models.DecimalField(max_digits=10, decimal_places=1)
    old_current = models.DecimalField(max_digits=10, decimal_places=1)
    new_current = models.DecimalField(max_digits=10, decimal_places=1)
    old_charge = models.DecimalField(max_digits=10, decimal_places=2)
    new_charge = models.DecimalField(max_digits=10, decimal_places=2)
    old_due = models.DateField()
    new_due = models.DateField()


class Notification(models.Model):
    NOTIFICATION_TYPE_CHOICES = (
        ('bill', 'New Bill'),
        ('reminder', 'Payment Reminder'),
        ('disconnection', 'Disconnection Notice'),
    )
    
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=20, choices=NOTIFICATION_TYPE_CHOICES)
    message = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)
    # Older rows mix simulation and provider responses. Preserve the original flag.
    sent_successfully = models.BooleanField(default=False)
    outcome = models.CharField(max_length=20, default="legacy", choices=[
        ("legacy", "Historical outcome unknown"), ("simulated", "Simulated"),
        ("attempting", "Attempt started"), ("accepted", "Provider accepted"),
        ("delivered", "Delivery confirmed"), ("failed", "Failed"),
        ("unknown", "Delivery uncertain"), ("skipped", "Skipped"),
    ])
    initiated_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT)

    def __str__(self):
        return f"{self.notification_type} - Bill #{self.bill.bill_id}"

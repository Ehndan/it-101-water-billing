"""Phase 4.7 collection and reconciliation using synthetic records."""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from billing import payments
from billing.models import Bill, Consumer, PaymentCorrection, Receipt, User
from billing.tests.helpers import OfflineTestMixin, bill_data, profile


class PaymentTests(OfflineTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.tariff.approved_by
        self.staff = User.objects.create_user("counter", user_type="staff")
        self.client.force_login(self.staff)
        self.bill = self.issue(1, "11")
        self.web = f"/bills/mark-paid/{self.bill.pk}/"
        self.api = f"/api/bills/{self.bill.pk}/mark_paid/"
        self.correct = f"/api/bills/{self.bill.pk}/correct_payment/"
        self.data = {"amount": "110.00", "payment_date": "2026-03-12"}

    def issue(self, number, reading):
        consumer = Consumer.objects.create(**profile(number))
        response = self.client.post("/api/bills/generate/", bill_data(
            consumer, billing_period="2026-01", due_date="2026-02-10", current_reading=reading,
        ))
        self.assertEqual(response.status_code, 201)
        return consumer.bills.get()

    def report(self, month):
        return self.client.get("/reports/monthly/", {"report_month": "2026-" + month, "report_type": "detailed"})

    def test_invalid_amount_date_and_impersonation_leave_bill_unpaid(self):
        for values in ({"amount": "109.99"}, {"amount": "110.01"}, {"amount": "110.001"},
                       {"amount": "NaN"}, {"payment_date": "2025-12-31"}, {"payment_date": "bad"},
                       {"payment_date": payments.today() + timedelta(days=1)}, {"collector": self.admin.pk}):
            for path in (self.api, self.web):
                self.assertEqual(self.client.post(path, self.data | values).status_code, 400)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.status, "unpaid")
        self.assertFalse(Receipt.objects.exists())

    def test_web_api_retry_and_conflict(self):
        first = self.client.post(self.web, self.data, HTTP_X_REQUESTED_WITH="XMLHttpRequest").json()
        self.assertTrue(first["created"])
        repeat = self.client.post(self.api, self.data, content_type="application/json").json()
        self.assertFalse(repeat["created"])
        self.assertEqual(first["receipt_id"], repeat["bill"]["receipt"]["id"])
        self.assertEqual(self.client.post(self.api, self.data | {"payment_date": "2026-03-13"}).status_code, 409)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.web, self.data).status_code, 409)
        receipt = Receipt.objects.get()
        self.assertEqual(receipt.collector, self.staff)
        self.assertEqual(receipt.amount, 110)
        self.assertEqual(receipt.payment_date, date(2026, 3, 12))
        self.assertEqual(self.client.get("/api/dashboard/").json()["total_collections"], 110)

    def test_interrupted_payment_and_correction_are_atomic(self):
        with patch.object(Receipt.objects, "create", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            payments.collect(self.bill.pk, self.data, self.staff)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.status, "unpaid")
        receipt, created = payments.collect(self.bill.pk, self.data, self.staff)
        self.assertTrue(created)
        with patch.object(PaymentCorrection.objects, "create", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            payments.correct(receipt.pk, {"revision": 0, "payment_date": "2026-02-01", "reason": "Test"}, self.admin)
        receipt.refresh_from_db()
        self.assertEqual(receipt.revision, 0)
        self.assertEqual(receipt.payment_date, date(2026, 3, 12))

    def test_separate_billed_and_received_months_and_legacy(self):
        self.issue(2, "30")
        legacy = self.issue(3, "9")
        Bill.objects.filter(pk=legacy.pk).update(status="paid")
        self.assertEqual(self.client.post(f"/bills/mark-paid/{legacy.pk}/").status_code, 409)
        self.client.post(self.web, self.data)
        self.client.force_login(self.admin)
        jan, march = self.report("01"), self.report("03")
        self.assertEqual(jan.context["total_amount"], 510)
        self.assertEqual(jan.context["total_paid"], 210)
        self.assertEqual(jan.context["total_unpaid"], 300)
        self.assertEqual(jan.context["unknown_amount"], 100)
        self.assertEqual(jan.context["collected"], 0)
        self.assertAlmostEqual(jan.context["paid_share"], 200 / 3)
        self.assertEqual(jan.context["collection_rate"], Decimal(21000) / 510)
        self.assertContains(jan, "Unknown")
        self.assertEqual(march.context["collected"], 110)
        self.assertEqual(march.context["total_amount"], 0)
        self.assertContains(march, "January 2026")
        self.assertContains(march, "Mar 12, 2026")
        self.assertContains(march, "counter")
        self.assertContains(march, payments.today().strftime("%B %d, %Y"))
        with patch("billing.payments.today", return_value=date(2026, 4, 1)):
            stats = self.client.get("/api/dashboard/").json()
            self.assertEqual(stats["monthly_collections"], [{"month": "Mar 2026", "total": 110}])
            self.assertEqual(stats["unknown_paid_amount"], 100)
            dashboard = self.client.get("/dashboard/")
            self.assertEqual(dashboard.context["total_collections"], 110)
            self.assertEqual(dashboard.context["this_month"], 0)
            self.assertContains(dashboard, "-100.0% vs Mar 2026")
            self.assertEqual([item["total"] for item in dashboard.context["series"]], [0, 0, 0, 0, 110, 0])
            self.assertContains(dashboard, "Excluded 1 paid bill with unknown payment date")
        with patch("billing.payments.today", return_value=date(2026, 3, 31)):
            self.assertEqual(self.client.get("/dashboard/").context["this_month"], 110)

    def test_correction_is_restricted_versioned_and_traceable(self):
        self.client.post(self.api, self.data)
        receipt = Receipt.objects.get()
        page = f"/receipts/{receipt.pk}/"
        changes = {"collector": self.admin.pk, "payment_date": "2026-04-01", "reason": "Verified register", "revision": 0}
        self.assertEqual(self.client.post(self.correct, changes).status_code, 403)
        self.assertEqual(self.client.post(page, changes).status_code, 403)
        self.client.force_login(self.admin)
        for invalid in ({"amount": "100"}, {"reason": " "}, {"collector": "invalid"}):
            self.assertEqual(self.client.post(self.correct, changes | invalid).status_code, 400)
        self.assertEqual(self.client.post(self.correct, changes, content_type="application/json").status_code, 200)
        self.assertEqual(self.client.post(page, changes).status_code, 409)
        self.assertEqual(self.report("03").context["collected"], 0)
        self.assertEqual(self.report("04").context["collected"], 110)
        self.assertEqual(self.client.post(page, {"revision": 1, "reason": "Shift check",
                                                "collector": self.staff.pk}).status_code, 302)
        receipt.refresh_from_db()
        self.assertEqual((receipt.original_date, receipt.recorded_by), (date(2026, 3, 12), self.staff))
        self.assertEqual((receipt.payment_date, receipt.collector), (date(2026, 4, 1), self.staff))
        self.assertEqual(receipt.corrections.count(), 2)
        event = receipt.corrections.get(revision=1)
        self.assertEqual((event.old_collector, event.new_collector, event.actor), (self.staff, self.admin, self.admin))
        self.assertEqual((event.old_date, event.new_date), (receipt.original_date, receipt.payment_date))
        self.assertContains(self.client.get(page), "Verified register")
        self.assertContains(self.client.get(page), "Shift check")

"""Check both interfaces against the Phase 4.6 role policy."""
from datetime import date, timedelta
from unittest.mock import patch

from django.core import mail
from django.test import Client, TestCase

from billing.models import Bill, Consumer, MeterReading, Notification, User
from billing.tests.helpers import OfflineTestMixin, bill_data, make_bill, profile


class AccessTests(OfflineTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user("collector", user_type="staff")
        self.admin = self.tariff.approved_by
        self.client.force_login(self.staff)
        self.consumer = Consumer.objects.create(**profile())
        self.bill = make_bill(self.consumer)

    def test_staff_can_register_consumers_generate_and_collect_across_interfaces(self):
        response = self.client.post("/api/consumers/", profile(2))
        self.assertEqual(response.status_code, 201, response.content)
        second = Consumer.objects.get(meter_number="TEST-002")
        self.assertEqual(self.client.post("/api/bills/generate/", bill_data(second)).status_code, 201)
        other = second.bills.get()
        self.assertEqual(self.client.post(f"/api/bills/{other.pk}/mark_paid/").status_code, 200)
        self.assertEqual(self.client.post(f"/bills/mark-paid/{self.bill.pk}/").status_code, 302)
        self.assertEqual(Bill.objects.filter(status="paid", last_modified_by=self.staff).count(), 2)

    def test_staff_cannot_administer_or_send_notices(self):
        payload = {"billing_period": "2026-11", "notification_type": "bill"}
        original = Consumer.objects.values().get()
        for path in ("/notifications/send/", "/api/notifications/send_bulk/", "/api/meter-readings/",
                     "/rates/", f"/consumers/delete/{self.consumer.pk}/", f"/bills/edit/{self.bill.pk}/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, payload).status_code, 403)
        for path in ("/reports/monthly/?report_month=2026-11", "/notifications/send/", "/api/notifications/"):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.patch(f"/api/consumers/{self.consumer.pk}/", {"first_name": "Change"},
                                          content_type="application/json").status_code, 403)
        self.assertEqual(Consumer.objects.values().get(), original)
        self.assertEqual(MeterReading.objects.count(), 1)
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(mail.outbox)
        dashboard = self.client.get("/dashboard/")
        for text in ("Collections this month", "Recorded collections", "collection-series",
                     "Send Notifications", "collectionsChart", "Generate Monthly Report"):
            self.assertNotContains(dashboard, text)
        stats = self.client.get("/api/dashboard/").json()
        self.assertNotIn("total_collections", stats)
        self.assertNotIn("monthly_collections", stats)

    def test_admin_can_view_reports_and_notice_history_without_django_admin(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/reports/monthly/?report_month=2026-11").status_code, 200)
        self.assertEqual(self.client.get("/api/notifications/").status_code, 200)
        result = self.client.post("/api/notifications/send_bulk/", {
            "billing_period": "2026-11", "notification_type": "bill", "mode": "sms", "confirm": "true",
        })
        self.assertEqual(result.status_code, 400)
        self.assertIn("not configured", result.json()["error"])
        self.assertEqual(self.client.get("/notifications/send/").status_code, 200)
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        self.staff.is_staff = True
        self.staff.save()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get("/admin/billing/user/").status_code, 302)

    def test_consumer_deletion_preserves_standalone_readings(self):
        self.client.force_login(self.admin)
        consumer = Consumer.objects.create(**profile(2))
        reading = MeterReading.objects.create(
            consumer=consumer, reading_date=date(2026, 10, 1), previous_reading=0, current_reading=10,
        )
        data = {"confirm": consumer.pk}
        web = self.client.post(f"/consumers/delete/{consumer.pk}/", data, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(web.status_code, 409)
        api = self.client.delete(f"/api/consumers/{consumer.pk}/", data, content_type="application/json")
        self.assertEqual(api.status_code, 400)
        self.assertTrue(MeterReading.objects.filter(pk=reading.pk, consumer=consumer).exists())

    def test_overdue_list_and_details_use_billing_day(self):
        for offset, overdue in ((0, False), (1, True)):
            with patch("billing.payments.today", return_value=self.bill.due_date + timedelta(days=offset)):
                listing = self.client.get("/api/bills/overdue/").json()
                detail = self.client.get(f"/api/bills/{self.bill.pk}/").json()
                self.assertEqual(bool(listing), overdue)
                self.assertEqual(detail["is_overdue"], overdue)

    def test_invalid_record_filters_return_bad_request(self):
        self.client.force_login(self.admin)
        for path, field in (("/bills/print/", "bill_id"), ("/api/notifications/by_bill/", "bill_id"),
                            ("/api/meter-readings/latest/", "consumer_id"),
                            ("/api/meter-readings/by_consumer/", "consumer_id")):
            for value in ("invalid", "0", str(2**63)):
                with self.subTest(path=path, value=value):
                    self.assertEqual(self.client.get(path, {field: value}).status_code, 400)

    def test_private_responses_prevent_storage(self):
        self.client.force_login(self.admin)
        for path in ("/consumers/", "/api/consumers/", f"/bills/print/?bill_id={self.bill.pk}",
                     "/reports/monthly/?report_month=2026-11"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.get("Cache-Control", ""))

    def test_confirmed_deletion_only(self):
        self.client.force_login(self.admin)
        for number, api in ((2, False), (3, True)):
            consumer = Consumer.objects.create(**profile(number))
            if api:
                path = f"/api/consumers/{consumer.pk}/"
                def submit(data):
                    return self.client.delete(path, data, content_type="application/json")
            else:
                path = f"/consumers/delete/{consumer.pk}/"
                self.assertEqual(self.client.get(path).status_code, 405)
                def submit(data):
                    return self.client.post(path, data)
            self.assertEqual(submit({"confirm": "wrong"}).status_code, 400)
            self.assertTrue(Consumer.objects.filter(pk=consumer.pk).exists())
            self.assertIn(submit({"confirm": str(consumer.pk)}).status_code, (204, 302))
            self.assertFalse(Consumer.objects.filter(pk=consumer.pk).exists())

    def test_csrf_required_for_login_lookup_and_collection(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post("/api/auth/login/").status_code, 403)
        self.assertEqual(client.post("/track-bill/", {"code": self.bill.tracking_code}).status_code, 403)
        client.force_login(self.staff)
        for path in (f"/bills/mark-paid/{self.bill.pk}/", f"/api/bills/{self.bill.pk}/mark_paid/"):
            self.assertEqual(client.post(path).status_code, 403)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.status, "unpaid")

    def test_code_from_print_limits_public_fields_and_remains_valid_after_payment(self):
        guest = Client()
        code = self.bill.tracking_code
        self.assertContains(self.client.get("/bills/print/", {"bill_id": self.bill.pk}), code)
        self.assertNotContains(guest.get("/track-bill/", {"bill_id": self.bill.pk}), "Payment Summary")
        self.assertNotContains(guest.get("/track-bill/", {"code": code}), "Payment Summary")
        wrong = guest.post("/track-bill/", {"code": "99999-" + code.split("-")[1]})
        self.assertNotContains(wrong, "Payment Summary")
        for paid in (False, True):
            if paid:
                self.client.post(f"/bills/mark-paid/{self.bill.pk}/")
            result = guest.post("/track-bill/", {"code": code.lower()})
            self.assertEqual(set(result.context["current_bill"]),
                             {"billing_period", "amount", "balance", "status", "due_date"})
            self.assertContains(result, "Paid" if paid else "Unpaid")
            self.assertContains(result, "110.00")
            self.assertIn("no-store", result["Cache-Control"])
            for private in (code, self.consumer.first_name, self.consumer.address,
                            self.consumer.meter_number, self.consumer.contact_number, "Bill History"):
                self.assertNotContains(result, private)

    def test_lookup_throttle(self):
        with patch("billing.views.cache.incr", return_value=16):
            self.assertEqual(Client().post("/track-bill/", {"code": self.bill.tracking_code}).status_code, 429)

"""Phase 2 regression cases. Remove expectedFailure as each finding closes."""
import secrets
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.test import Client, TestCase

from billing.models import Bill, Consumer, MeterReading, Notification, User
from billing.tests.helpers import OfflineTestMixin, bill_data, make_bill, profile

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
JSON = {"content_type": "application/json"}


class BillingTests(OfflineTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = secrets.token_urlsafe(24)
        cls.staff = User.objects.create_user("operator", password=cls.password, user_type="staff")
        cls.admin = User.objects.create_superuser("manager", password=cls.password, user_type="admin")
        cls.consumer = Consumer.objects.create(**profile())

    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)

    def generate(self, **changes):
        return self.client.post("/bills/generate/", bill_data(self.consumer, **changes), **AJAX)

    def test_public_pages_and_guest_boundaries(self):
        guest = Client()
        for path in ("/", "/login/", "/track-bill/", "/track-bill/?bill_id=999"):
            with self.subTest(path=path):
                self.assertEqual(guest.get(path).status_code, 200)
        self.assertRedirects(guest.get("/dashboard/"), "/login/?next=/dashboard/")
        self.assertEqual(guest.get("/api/dashboard/").status_code, 403)

    def test_session_login_and_logout(self):
        self.client.logout()
        response = self.client.post("/login/", {"username": self.staff.username, "password": self.password})
        self.assertRedirects(response, "/dashboard/")
        self.assertRedirects(self.client.post("/logout/"), "/")
        self.assertEqual(self.client.get("/dashboard/").status_code, 302)

    def test_consumer_registration_and_edit_roles(self):
        self.assertEqual(self.client.post("/consumers/add/", profile(2), **AJAX).status_code, 200)
        consumer = Consumer.objects.get(meter_number="TEST-002")
        path = f"/consumers/edit/{consumer.pk}/"
        edit = {**profile(2), "address": "New test zone"}
        self.assertEqual(self.client.post(path, edit, **AJAX).status_code, 403)
        consumer.refresh_from_db()
        self.assertEqual(consumer.address, "Test zone")
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(path, edit, **AJAX).status_code, 200)
        consumer.refresh_from_db()
        self.assertEqual(consumer.address, edit["address"])

    def test_p2_11_admin_pages_on_baseline_python(self):
        self.client.force_login(self.admin)
        for path in ("/admin/", "/admin/billing/consumer/", "/admin/billing/bill/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        self.assertEqual(self.client.get("/admin/billing/bill/add/").status_code, 403)

    def test_current_formula_characterization_pending_tariff_approval(self):
        # Observed implementation only. These are not approved tariff examples.
        for number, (volume, amount) in enumerate(
            [("9.9", 100), ("10.0", 100), ("10.1", 101), ("11", 110), ("15", 150), ("20", 200)], 2
        ):
            with self.subTest(volume=volume):
                consumer = Consumer.objects.create(**profile(number))
                response = self.client.post(
                    "/bills/generate/", bill_data(consumer, current_reading=volume), **AJAX
                )
                self.assertEqual(response.status_code, 200)
                bill = Bill.objects.get(consumer=consumer)
                self.assertEqual(bill.amount, Decimal(amount))
                self.assertEqual(bill.meter_reading.consumption, Decimal(volume))

    def test_invalid_inputs_leave_no_records(self):
        for changes in ({"current_reading": "0"}, {"current_reading": "-1"}, {"due_date": "2026-11-01"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.generate(**changes).status_code, 400)
                self.assertFalse(MeterReading.objects.exists())
                self.assertFalse(Bill.objects.exists())

    def test_generation_and_period_checks(self):
        lookup = f"/bills/last-reading/{self.consumer.pk}/"
        first = self.client.get(lookup)
        self.assertIn("no-store", first["Cache-Control"])
        self.assertFalse(first.json()["has_reading"])
        self.assertEqual(first.json()["last_reading"], 0)
        created = self.generate()
        self.assertEqual(created.status_code, 200)
        self.assertTrue(created.json()["created"])
        found = self.client.get(lookup).json()
        self.assertTrue(found["has_reading"])
        self.assertEqual(found["consumer_id"], self.consumer.pk)
        self.assertEqual(found["last_reading"], 11)
        retry = self.generate()
        self.assertEqual(retry.status_code, 200)
        self.assertFalse(retry.json()["created"])
        self.assertEqual(retry.json()["bill_id"], created.json()["bill_id"])
        self.assertEqual(self.generate(billing_period="2026-10").status_code, 400)
        bill = Bill.objects.get()
        self.assertEqual(bill.meter_reading, MeterReading.objects.get())
        self.assertEqual(bill.created_by, self.staff)
        self.assertEqual(bill.status, "unpaid")

    def test_p2_01_both_interfaces_reject_stale_or_missing_previous_readings(self):
        make_bill(self.consumer, current="149.6")
        self.client.force_login(self.admin)
        for path, options in (("/bills/generate/", AJAX), ("/api/bills/generate/", JSON)):
            for previous, expected in (("0", 409), ("149.5", 409), (None, 400), ("NaN", 400)):
                with self.subTest(path=path, previous=previous):
                    data = bill_data(self.consumer, billing_period="2026-12", current_reading="159.6")
                    if previous is None:
                        del data["previous_reading"]
                    else:
                        data["previous_reading"] = previous
                    self.assertEqual(self.client.post(path, data, **options).status_code, expected)
        self.assertEqual((MeterReading.objects.count(), Bill.objects.count()), (1, 1))

    def test_p2_01_both_interfaces_use_verified_previous_readings(self):
        self.client.force_login(self.admin)
        for number, (path, options, expected) in enumerate(
            (("/bills/generate/", AJAX, 200), ("/api/bills/generate/", JSON, 201)), 2
        ):
            with self.subTest(path=path):
                consumer = Consumer.objects.create(**profile(number))
                make_bill(consumer, current="149.6")
                data = bill_data(consumer, billing_period="2026-12",
                                 current_reading="159.6", previous_reading="149.6")
                self.assertEqual(self.client.post(path, data, **options).status_code, expected)
                bill = consumer.bills.latest("billing_period")
                self.assertEqual(bill.meter_reading.consumption, 10)
                self.assertEqual(bill.amount, 100)

    def test_p2_01_first_reading_requires_zero_and_no_prior_bills(self):
        self.assertEqual(self.generate(previous_reading="1.0").status_code, 409)
        self.assertFalse(Bill.objects.exists())
        Bill.objects.create(consumer=self.consumer, billing_period="2026-10-01",
                            due_date="2026-11-15", amount=100)
        response = self.client.get(f"/bills/last-reading/{self.consumer.pk}/")
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("last_reading", response.json())
        self.assertEqual(self.generate().status_code, 409)
        self.assertFalse(MeterReading.objects.exists())

    def test_p2_02_interrupted_generation_rolls_back_pair(self):
        for number, (path, options, expected) in enumerate(
            (("/bills/generate/", AJAX, 200), ("/api/bills/generate/", JSON, 201)), 2
        ):
            with self.subTest(path=path):
                consumer = Consumer.objects.create(**profile(number))
                data = bill_data(consumer)
                with self.assertLogs("billing", "ERROR"), patch.object(
                    Bill.objects, "create", side_effect=RuntimeError("synthetic interruption")
                ) as create:
                    response = self.client.post(path, data, **options)
                create.assert_called_once()
                self.assertEqual(response.status_code, 500)
                self.assertFalse(consumer.meter_readings.exists())
                self.assertFalse(consumer.bills.exists())
                retry = self.client.post(path, data, **options)
                self.assertEqual(retry.status_code, expected)
                self.assertTrue(retry.json()["created"])
                self.assertEqual(consumer.bills.get().meter_reading, consumer.meter_readings.get())

    def test_retry_after_payment_returns_original_bill_without_changing_history(self):
        original = self.generate().json()
        self.client.post(f"/bills/mark-paid/{original['bill_id']}/", **AJAX)
        before = Bill.objects.values().get()
        self.client.force_login(self.admin)
        response = self.client.post("/api/bills/generate/", bill_data(self.consumer, current_reading=11), **JSON)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertFalse(result["created"])
        self.assertEqual(result["bill"]["bill_id"], original["bill_id"])
        self.assertEqual(result["bill"]["status"], "paid")
        self.assertEqual(Bill.objects.values().get(), before)
        self.assertEqual(MeterReading.objects.count(), 1)

    def test_conflicting_month_does_not_overwrite_readings_or_bill(self):
        make_bill(self.consumer)
        original = Bill.objects.values().get(), MeterReading.objects.values().get()
        for changes in ({"due_date": "2026-12-16"}, {"current_reading": "12.0"}, {"previous_reading": "1"}):
            for path, options in (("/bills/generate/", AJAX), ("/api/bills/generate/", JSON)):
                with self.subTest(path=path, changes=changes):
                    response = self.client.post(path, bill_data(self.consumer, **changes), **options)
                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(response.json()["code"], "bill_conflict")
                    self.assertEqual((Bill.objects.values().get(), MeterReading.objects.values().get()), original)

    def test_bad_consumer_or_period_leaves_no_records(self):
        for payload in ("[]", "{"):
            self.assertEqual(self.client.post("/api/bills/generate/", payload, **JSON).status_code, 400)
        disconnected = Consumer.objects.create(**{**profile(2), "account_status": "disconnected"})
        for changes in ({"consumer": disconnected.pk}, {"consumer": None}, {"consumer": 9999},
                        {"billing_period": None}, {"billing_period": "2026-13"}):
            with self.subTest(changes=changes):
                response = self.client.post("/api/bills/generate/", bill_data(self.consumer) | changes, **JSON)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(MeterReading.objects.exists())
        self.assertFalse(Bill.objects.exists())

    def test_payment_history_print_and_reports(self):
        bill = make_bill(self.consumer)
        self.assertIn(bill, self.client.get("/bills/ongoing/").context["bills"])
        self.assertEqual(self.client.post(f"/bills/mark-paid/{bill.pk}/", **AJAX).status_code, 200)
        bill.refresh_from_db()
        self.assertEqual(bill.status, "paid")
        self.assertIn(bill, self.client.get("/bills/history/").context["bills"])
        self.assertNotIn(bill, self.client.get("/bills/ongoing/").context["bills"])
        self.assertContains(Client().post("/track-bill/", {"code": bill.tracking_code}), "Paid")
        self.assertContains(self.client.get("/bills/print/", {"bill_id": bill.pk}), "PAID")
        batch = self.client.post("/bills/print/", {"billing_period": "2026-11"}, **AJAX)
        self.assertIn("Demo001", batch.json()["html"])
        empty = self.client.post("/bills/print/", {"billing_period": "2026-10"}, **AJAX)
        self.assertEqual(empty.status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/reports/monthly/").status_code, 400)
        for kind in ("summary", "detailed"):
            report = self.client.get("/reports/monthly/", {"report_month": "2026-11", "report_type": kind})
            self.assertEqual(report.context["total_paid"], Decimal("110"))
            self.assertEqual(report.context["total_unpaid"], 0)
            self.assertEqual("Detailed Bill List" in report.content.decode(), kind == "detailed")

    def test_p2_05_tracker_does_not_show_settled_charge_as_due(self):
        bill = make_bill(self.consumer, status="paid")
        response = Client().post("/track-bill/", {"code": bill.tracking_code})
        self.assertNotRegex(response.content.decode(), r"Total Amount Due</span>\s*<span[^>]*>₱110\.00")

    def test_p2_05_print_does_not_show_settled_charge_as_due(self):
        bill = make_bill(self.consumer, status="paid")
        response = self.client.get("/bills/print/", {"bill_id": bill.pk})
        self.assertNotRegex(response.content.decode(), r"Total Amount Due</div>\s*<div[^>]*>₱110\.00")

    def test_p2_05_historical_report_uses_generation_date(self):
        self.client.force_login(self.admin)
        response = self.client.get("/reports/monthly/", {"report_month": "2001-11"})
        self.assertNotContains(response, "Generated on: November 01, 2001")

    def test_admin_edit_recalculates_unpaid_bill(self):
        self.client.force_login(self.admin)
        bill = make_bill(self.consumer)
        response = self.client.post(
            f"/bills/edit/{bill.pk}/",
            bill_data(self.consumer, current_reading="13.0", status="unpaid", reason="Meter checked"), **AJAX,
        )
        self.assertEqual(response.status_code, 200)
        bill.refresh_from_db()
        self.assertEqual(bill.meter_reading.consumption, 13)
        self.assertEqual(bill.amount, 130)

    def test_notification_simulation_targets_only_unpaid_bills(self):
        self.consumer.contact_number = "09000000001"
        self.consumer.save()
        bill = make_bill(self.consumer)
        make_bill(Consumer.objects.create(**profile(2)), status="paid")
        self.client.force_login(self.admin)
        response = self.client.post("/notifications/send/", {
            "billing_period": "2026-11", "notification_type": "reminder",
        })
        self.assertRedirects(response, "/notifications/send/")
        self.assertEqual(len(mail.outbox), 0)
        notice = Notification.objects.get()
        self.assertEqual(notice.bill, bill)
        self.assertFalse(notice.sent_successfully)
        self.assertEqual(notice.outcome, "simulated")

    def test_api_session_billing_and_reads_with_csrf(self):
        api = Client(enforce_csrf_checks=True)
        api.get("/login/")
        api.defaults["HTTP_X_CSRFTOKEN"] = api.cookies["csrftoken"].value
        login = api.post("/api/auth/login/", {
            "username": self.admin.username, "password": self.password,
        }, **JSON)
        self.assertEqual(login.status_code, 200)
        api.defaults["HTTP_X_CSRFTOKEN"] = api.cookies["csrftoken"].value
        self.assertEqual(api.post("/api/bills/generate/", bill_data(self.consumer), **JSON).status_code, 201)
        bill = Bill.objects.get()
        self.assertEqual(api.post(f"/api/bills/{bill.pk}/mark_paid/", {}, **JSON).status_code, 200)
        bill.refresh_from_db()
        self.assertEqual(bill.status, "paid")
        for route in ("consumers", "meter-readings", "bills", "bills/paid", "bills/unpaid",
                      "bills/overdue", "notifications", "dashboard"):
            with self.subTest(route=route):
                self.assertEqual(api.get(f"/api/{route}/").status_code, 200)
        records = api.get(f"/api/consumers/{self.consumer.pk}/bills/").json()
        self.assertEqual(records["bills"][0]["bill_id"], bill.pk)

    def test_p2_06_staff_payment_policy_matches_website(self):
        bill = make_bill(self.consumer)
        response = self.client.post(f"/api/bills/{bill.pk}/mark_paid/", {}, **JSON)
        self.assertEqual(response.status_code, 200)

    def test_p2_06_api_rejects_older_month_like_website(self):
        make_bill(self.consumer)
        self.client.force_login(self.admin)
        data = bill_data(self.consumer, billing_period="2026-10",
                         previous_reading="11.0", current_reading="12.0")
        self.assertEqual(self.client.post("/api/bills/generate/", data, **JSON).status_code, 400)
        self.assertEqual(Bill.objects.count(), 1)

    def test_p2_03_partial_reading_update_handles_omitted_fields(self):
        bill = make_bill(self.consumer)
        self.client.force_login(self.admin)
        path = f"/api/meter-readings/{bill.meter_reading_id}/"
        response = self.client.patch(path, {"current_reading": "12.0", "reason": "Transcription"}, **JSON)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["consumption"], "12.0")
        bill.refresh_from_db()
        self.assertEqual(bill.amount, 120)
        self.assertEqual(bill.corrections.get().old_charge, 110)

    def test_p2_03_paid_reading_cannot_silently_diverge_from_charge(self):
        bill = make_bill(self.consumer, status="paid")
        self.client.force_login(self.admin)
        path = f"/api/meter-readings/{bill.meter_reading_id}/"
        response = self.client.put(path, {
            "consumer": self.consumer.pk, "reading_date": "2026-11-01",
            "previous_reading": "0.0", "current_reading": "12.0",
        }, **JSON)
        bill.refresh_from_db()
        self.assertIn(response.status_code, (400, 403, 409))
        self.assertEqual(bill.meter_reading.current_reading, 11)
        self.assertEqual(bill.amount, 110)

    def test_p2_07_deleting_linked_consumer_returns_controlled_response(self):
        bill = make_bill(self.consumer)
        self.client.force_login(self.admin)
        response = self.client.post(f"/consumers/delete/{self.consumer.pk}/", {"confirm": self.consumer.pk}, **AJAX)
        self.assertIn(response.status_code, (400, 403, 409))
        self.assertTrue(Bill.objects.filter(pk=bill.pk).exists())

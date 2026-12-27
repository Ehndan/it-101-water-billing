"""Synthetic schedules only. None of these amounts authorize live billing."""
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase

from billing.corrections import correct_bill
from billing.models import Bill, BillCorrection, Consumer, MeterReading, Tariff, User
from billing.tests.helpers import OfflineTestMixin, bill_data, make_bill, profile


class RateTests(OfflineTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.tariff.approved_by
        self.client.force_login(self.admin)
        self.consumer = Consumer.objects.create(**profile())
        self.data = {
            "effective_month": "2026-12", "base_charge": "100.00", "included_volume": "10.0",
            "excess_charge": "1.25", "unit_size": "0.1", "rounding": ROUND_HALF_UP,
            "reason": "Synthetic schedule",
        }

    def preview(self):
        response = self.client.post("/rates/", self.data)
        self.assertTrue(response.context["review"], response.context["form"].errors)
        return response.context["review"]

    def publish(self):
        response = self.client.post("/rates/", {
            **self.data, "action": "publish", "review": self.preview(), "confirmed": "yes",
        })
        self.assertRedirects(response, "/rates/")
        return Tariff.objects.first()

    def generate(self, **changes):
        return self.client.post("/api/bills/generate/", bill_data(self.consumer, **changes),
                                content_type="application/json")

    def test_approval_permissions_and_public_registration(self):
        self.client.logout()
        response = self.client.post("/api/auth/register/", {
            "username": "ordinary", "user_type": "admin", "is_staff": True,
        }, content_type="application/json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="ordinary").exists())
        user = User.objects.create_user("operator", user_type="staff")
        self.client.force_login(user)
        self.assertEqual(self.client.get("/rates/").status_code, 403)
        self.assertEqual(self.client.post("/rates/", self.data).status_code, 403)
        self.assertEqual(Tariff.objects.count(), 1)

    def test_review_required_for_exact_inputs_and_month(self):
        token = self.preview()
        for invalid in ({"confirmed": ""}, {"review": ""}, {"base_charge": "101"}, {"unit_size": "0.5"},
                        {"reason": " "}, {"excess_charge": "-1"}, {"effective_month": "2020-01"}):
            with self.subTest(invalid=invalid):
                response = self.client.post("/rates/", {
                    **self.data, "review": token, "action": "publish", "confirmed": "yes", **invalid,
                })
                self.assertTrue(response.context["form"].errors)
                self.assertEqual(Tariff.objects.count(), 1)
        tariff = self.publish()
        self.assertEqual(tariff.approved_by, self.admin)
        self.assertTrue(tariff.approved_at)
        self.assertEqual(tariff.reason, self.data["reason"])
        self.assertEqual(tariff.per_m3, Decimal("12.50"))
        self.assertRaises(ValidationError, tariff.save)
        self.assertTrue(self.client.post("/rates/", self.data).context["form"].errors)

    def test_late_generation_month_boundary_and_unchanged_reprints(self):
        new = self.publish()
        late = self.generate(current_reading="15").json()["bill"]
        self.assertEqual(late["amount"], "150.00")
        self.assertEqual(late["tariff"]["id"], self.tariff.pk)
        details = dict(billing_period="2026-12", due_date="2027-01-15",
                       previous_reading="15", current_reading="30")
        stale = self.generate(**details, tariff_id=self.tariff.pk)
        self.assertEqual(stale.json()["code"], "tariff_changed")
        self.assertEqual(MeterReading.objects.count(), 1)
        issued = self.generate(**details, tariff_id=new.pk).json()["bill"]
        self.assertEqual(issued["tariff"]["per_m3"], "12.50")
        self.assertEqual(issued["amount"], "162.50")
        pk = issued["bill_id"]
        self.data.update(effective_month="2027-01", excess_charge="2.00")
        self.publish()
        for paid in (False, True):
            if paid:
                self.client.post(f"/bills/mark-paid/{pk}/")
            page = self.client.get("/bills/print/", {"bill_id": pk})
            self.assertContains(page, "₱12.50 per m³")
            self.assertContains(page, "₱162.50")
            if paid:
                self.assertNotContains(page, "Please pay")
                self.assertContains(page, "₱0.00")
        self.assertEqual(self.generate(**details).json()["bill"]["balance"], "0.00")

    def test_missing_rate_blocks_preview_and_writes(self):
        params = bill_data(self.consumer, billing_period="2019-12")
        for response in (self.client.get("/bills/preview/", params),
                         self.generate(billing_period="2019-12")):
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()["code"], "tariff_missing")
        self.assertFalse(Bill.objects.exists())
        self.assertFalse(MeterReading.objects.exists())

    def test_protected_month_and_legacy_bill_preserved_on_payment(self):
        bill = make_bill(self.consumer)
        self.data.update(effective_month="2026-10")
        self.assertContains(self.client.post("/rates/", self.data), "Bills already use")
        Bill.objects.filter(pk=bill.pk).update(tariff=None, amount=Decimal("312.34"))
        bill.refresh_from_db()
        with self.assertRaisesMessage(ValueError, "historical"):
            correct_bill(bill, {"current_reading": "15", "reason": "Check"}, self.admin)
        self.client.post(f"/bills/mark-paid/{bill.pk}/")
        page = self.client.get("/bills/print/", {"bill_id": bill.pk})
        self.assertContains(page, "Historical rate unavailable")
        self.assertContains(page, "₱312.34")
        self.assertContains(page, "₱0.00")

    def test_rounding_and_charge_limit(self):
        self.data.update(unit_size="1.0", excess_charge="1.05", rounding=ROUND_HALF_EVEN)
        tariff = self.publish()
        self.assertEqual(tariff.charge(Decimal("10.1")), Decimal("100.10"))
        tariff.rounding = ROUND_HALF_UP
        self.assertEqual(tariff.charge(Decimal("10.1")), Decimal("100.11"))
        response = self.generate(current_reading="999999999.9")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(MeterReading.objects.exists())

    def test_correction_history_and_rollback(self):
        bill = make_bill(self.consumer)
        self.publish()
        changes = {"current_reading": "25", "reason": "Verified meter photo", "due_date": "2026-12-18"}
        with patch.object(Bill, "save", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            correct_bill(bill, changes, self.admin)
        self.assertFalse(BillCorrection.objects.exists())
        self.assertEqual(MeterReading.objects.get().current_reading, 11)
        corrected = correct_bill(bill, changes, self.admin)
        event = corrected.corrections.get()
        self.assertEqual((event.actor, event.reason), (self.admin, changes["reason"]))
        self.assertEqual((event.old_charge, event.new_charge, corrected.amount), (110, 250, 250))
        self.assertEqual((event.old_current, event.new_current), (11, 25))
        self.assertEqual(event.new_due, date(2026, 12, 18))
        with self.assertRaisesMessage(ValueError, "changed"):
            correct_bill(bill, {**changes, "version": bill.updated_at.isoformat()}, self.admin)

    def test_denied_edits_and_deletion_paths(self):
        bill = make_bill(self.consumer)
        path = f"/api/meter-readings/{bill.meter_reading_id}/"
        for changes in ({"current_reading": "12"}, {"previous_reading": "1", "reason": "Change"},
                        {"current_reading": "0", "reason": "Check"}):
            self.assertEqual(self.client.patch(path, changes, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.delete(path).status_code, 400)
        self.assertEqual(self.client.delete(f"/api/bills/{bill.pk}/").status_code, 405)
        self.assertEqual(self.client.post(f"/bills/delete/{bill.pk}/").status_code, 403)
        self.assertEqual(self.client.delete(f"/api/consumers/{self.consumer.pk}/").status_code, 400)
        self.assertEqual(self.generate(billing_period="2026-12", due_date="2027-01-01",
                                       previous_reading="11", current_reading="12").status_code, 201)
        with self.assertRaisesMessage(ValueError, "later reading"):
            correct_bill(bill, {"current_reading": "14", "reason": "Check"}, self.admin)
        self.assertFalse(BillCorrection.objects.exists())

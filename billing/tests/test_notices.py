"""Notice and consumer workflows with all provider calls replaced locally."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings

from billing import payments
from billing.models import Bill, Consumer, Notification
from billing.tests.helpers import OfflineTestMixin, make_bill, profile


class NoticeTests(OfflineTestMixin, TestCase):
    api = "/api/notifications/send_bulk/"
    web = "/notifications/send/"

    def setUp(self):
        super().setUp()
        self.admin = self.tariff.approved_by
        self.client.force_login(self.admin)
        self.data = {"billing_period": "2026-11", "notification_type": "reminder"}
        self.customer = Consumer.objects.create(**(profile() | {"contact_number": "09000000001"}))
        self.bill = make_bill(self.customer)

    def test_same_results_and_history_for_both_simulations(self):
        make_bill(Consumer.objects.create(**profile(2)))
        make_bill(Consumer.objects.create(**profile(3)), status="paid")
        with patch("billing.notices.Client") as provider:
            api = self.client.post(self.api, self.data, content_type="application/json").json()
            web = self.client.post(self.web, self.data, follow=True)
            provider.assert_not_called()
        self.assertEqual(web.context["summary"], api)
        self.assertEqual(api["total"], 2)
        self.assertEqual(api["counts"]["simulated"], 1)
        self.assertEqual(api["counts"]["skipped"], 1)
        self.assertEqual(api["sent_count"], 0)
        self.assertContains(web, "No SMS sent")
        self.assertEqual(Notification.objects.filter(initiated_by=self.admin, sent_successfully=False).count(), 4)
        self.assertEqual(Notification.objects.filter(outcome="simulated").count(), 2)
        records = self.client.get("/api/notifications/").json()["results"]
        self.assertEqual({record["outcome"] for record in records}, {"simulated", "skipped"})

    def test_overdue_only_and_invalid_requests(self):
        for bad in ({"notification_type": "invalid"}, {"billing_period": "2026-13"}, {"mode": "unknown"}):
            for path in (self.api, self.web):
                self.assertEqual(self.client.post(path, self.data | bad).status_code, 400)
        self.assertFalse(Notification.objects.exists())
        data = self.data | {"notification_type": "disconnection"}
        for offset, expected in ((0, "skipped"), (1, "skipped"), (-1, "simulated")):
            Bill.objects.filter(pk=self.bill.pk).update(due_date=payments.today() + timedelta(days=offset))
            result = self.client.post(self.api, data).json()
            self.assertEqual(result["counts"][expected], 1)

    @override_settings(TWILIO_ACCOUNT_SID="test", TWILIO_AUTH_TOKEN="test", TWILIO_PHONE_NUMBER="test")
    def test_provider_outcomes_and_live_confirmation_using_fakes(self):
        for number in range(2, 6):
            make_bill(Consumer.objects.create(**(profile(number) | {"contact_number": f"0900000000{number}"})))
        data = self.data | {"mode": "sms"}
        with patch("billing.notices.Client") as provider:
            for path in (self.web, self.api):
                self.assertEqual(self.client.post(path, data).status_code, 400)
            provider.assert_not_called()
            send = provider.return_value.messages.create
            send.side_effect = [SimpleNamespace(status=value) for value in
                                ("queued", "sent", "delivered", "failed")] + [TimeoutError("transport details")]
            result = self.client.post(self.api, data | {"confirm": True}, content_type="application/json").json()
            self.assertEqual(send.call_count, 5)
            self.assertEqual(send.call_args_list[0].kwargs["to"], "+639000000001")
        self.assertEqual(result["counts"], {
            "simulated": 0, "skipped": 0, "accepted": 2, "delivered": 1, "failed": 1, "unknown": 1,
        })
        self.assertFalse(result["success"])
        self.assertEqual(Notification.objects.get(sent_successfully=True).outcome, "delivered")
        self.assertFalse(Notification.objects.filter(message__contains="transport details").exists())

    def test_consumer_fallback_forms_and_missing_reading(self):
        edit = f"/consumers/edit/{self.customer.pk}/"
        self.assertContains(self.client.get(edit), self.customer.meter_number)
        self.assertContains(self.client.get("/consumers/add/"), "Save consumer")
        self.assertEqual(self.client.post(edit, {"first_name": "Changed"}).status_code, 400)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, "Demo001")
        duplicate = profile(2) | {"meter_number": self.customer.meter_number}
        self.assertEqual(self.client.post("/consumers/add/", duplicate,
                                         HTTP_X_REQUESTED_WITH="XMLHttpRequest").status_code, 400)
        Bill.objects.filter(pk=self.bill.pk).update(meter_reading=None)
        result = self.client.get(f"/api/consumers/{self.customer.pk}/bills/").json()
        self.assertIsNone(result["bills"][0]["meter_reading_data"])
        self.assertEqual(result["consumer"]["consumer_id"], self.customer.pk)

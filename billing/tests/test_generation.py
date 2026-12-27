"""Exercise overlapping web/API requests on independent test database connections."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, local
from unittest.mock import patch

from django.db import OperationalError, connections
from django.test import Client, TransactionTestCase

from billing.models import Bill, Consumer, MeterReading, User
from billing.readings import validated_readings
from billing.tests.helpers import OfflineTestMixin, bill_data, profile


class ConcurrentGenerationTests(OfflineTestMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.consumer = Consumer.objects.create(**profile())
        self.staff = User.objects.create_user("test_staff", user_type="staff")

    def submit_together(self, api_reading):
        web, api = Client(), Client()
        web.force_login(self.staff)
        api.force_login(self.staff)
        gate = Barrier(2, timeout=5)
        worker = local()

        def synchronize(*args):
            values = validated_readings(*args)
            # Both SQLite readers must finish validation before either inserts.
            # A retried transaction must be free to proceed on its own.
            if not getattr(worker, "started", False):
                worker.started = True
                gate.wait()
            return values

        def post(client, path, data, **kwargs):
            try:
                return client.post(path, data, **kwargs)
            finally:
                # Django keeps shared in-memory SQLite connections open on close().
                # Release only this worker's handle. The test runner owns the primary.
                db = connections["default"]
                if db.vendor == "sqlite" and db.is_in_memory_db() and db.connection is not None:
                    db.connection.close()
                else:
                    db.close()

        with patch("billing.generation.validated_readings", side_effect=synchronize):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(post, web, "/bills/generate/", bill_data(self.consumer),
                                    HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                second = pool.submit(post, api, "/api/bills/generate/",
                                     bill_data(self.consumer, current_reading=api_reading),
                                     content_type="application/json")
                return first.result(), second.result()

    def test_identical_requests_create_one_pair_and_return_one_id(self):
        web, api = self.submit_together("11.0")
        self.assertEqual(web.status_code, 200)
        self.assertIn(api.status_code, (200, 201))
        self.assertCountEqual([web.json()["created"], api.json()["created"]], [True, False])
        bill = Bill.objects.get()
        self.assertEqual(bill.meter_reading, MeterReading.objects.get())
        self.assertEqual(web.json()["bill_id"], bill.pk)
        self.assertEqual(api.json()["bill"]["bill_id"], bill.pk)

    def test_persistent_sqlite_lock_returns_retryable_error(self):
        self.client.force_login(self.staff)
        locked = sqlite3.OperationalError("database is locked")
        locked.sqlite_errorcode = sqlite3.SQLITE_BUSY
        error = OperationalError(str(locked))
        error.__cause__ = locked
        with patch("billing.generation._write_pair", side_effect=error) as write:
            response = self.client.post("/api/bills/generate/", bill_data(self.consumer),
                                        content_type="application/json")
        self.assertEqual(write.call_count, 4)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "billing_busy")
        self.assertFalse(Bill.objects.exists())
        self.assertFalse(MeterReading.objects.exists())

    def test_different_requests_preserve_the_winners_values(self):
        web, api = self.submit_together("14.0")
        self.assertIn((web.status_code, api.status_code), ((200, 409), (409, 201)))
        rejected = api if web.status_code == 200 else web
        self.assertEqual(rejected.json()["code"], "bill_conflict")
        bill = Bill.objects.get()
        reading = MeterReading.objects.get()
        self.assertEqual(bill.meter_reading, reading)
        self.assertEqual(reading.current_reading, 11 if web.status_code == 200 else 14)
        self.assertEqual(bill.amount, 110 if web.status_code == 200 else 140)

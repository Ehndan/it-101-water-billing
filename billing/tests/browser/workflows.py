"""Explicit browser suite: run the billing.tests.browser.workflows label with test settings."""
import os
import secrets

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import expect, sync_playwright

from billing.models import Consumer, User
from billing.tests.helpers import OfflineTestMixin, make_bill, profile


class BrowserTests(OfflineTestMixin, StaticLiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        super().setUp()
        # Playwright runs an event loop. Finish synchronous ORM work before starting it.
        self.password = secrets.token_urlsafe(24)
        User.objects.create_user("demo_admin", password=self.password, user_type="admin")
        User.objects.create_user("demo_staff", password=self.password, user_type="staff")
        self.consumer = Consumer.objects.create(**profile())
        self.code = make_bill(self.consumer, current="149.6", status="paid").tracking_code
        for i in range(2, 9):
            Consumer.objects.create(**profile(i))

        playwright = self.enterContext(sync_playwright())
        browser = playwright.chromium.launch(
            channel=os.environ.get("BILLING_BROWSER", "chrome"), chromium_sandbox=True
        )
        self.addCleanup(browser.close)
        self.context = browser.new_context(
            base_url=self.live_server_url, viewport={"width": 1440, "height": 900},
            timezone_id="Asia/Manila", service_workers="block",
        )
        self.addCleanup(self.context.close)
        self.context.route("**/*", self.local_requests_only)
        self.page = self.context.new_page()
        self.page.set_default_timeout(4000)
        self.login("demo_admin")

    def local_requests_only(self, route):
        if route.request.url.startswith(self.live_server_url + "/"):
            route.continue_()
        else:
            # Keep fonts, charts and other external services out of regression tests.
            route.abort()

    def login(self, username):
        self.page.goto("/login/")
        self.page.locator("[name=username]").fill(username)
        self.page.locator("[name=password]").fill(self.password)
        self.page.locator(".login-btn").click()
        self.page.wait_for_url("**/dashboard/")
        expect(self.page.locator(".username")).to_contain_text(username)

    def open_form(self):
        self.page.goto("/bills/ongoing/")
        self.page.locator("[data-action=generate-bill]").click()
        form = self.page.locator("#generate-bill-form")
        expect(form).to_be_visible()
        return form

    def fill_readings(self, form, current):
        form.locator("[name=billing_period]").fill("2026-12")
        form.locator("[name=current_reading]").fill(current)
        form.locator("[name=due_date]").fill("2027-01-15")

    def test_schedule_rate_and_generate_from_preview(self):
        self.page.get_by_role("link", name="Water Rates").click()
        for width in (375, 1440):
            self.page.set_viewport_size({"width": width, "height": 900})
            accents = self.page.locator(".metrics article").evaluate_all(
                "cards => cards.map(card => getComputedStyle(card).borderTopColor)"
            )
            self.assertEqual(accents, ["rgb(35, 174, 125)", "rgb(57, 137, 237)", "rgb(146, 102, 223)"])
        self.page.locator("#estimate-usage").fill("15")
        self.page.get_by_role("button", name="Calculate").click()
        expect(self.page.locator("#estimate-result")).to_contain_text("150.00")
        self.page.locator(".rate-editor > summary").click()
        form = self.page.locator("#schedule-rate")
        form.locator("[name=effective_month]").fill("2026-12")
        form.locator("[name=excess_charge]").fill("12.50")
        form.locator("[name=reason]").fill("Test resolution")
        form.get_by_role("button", name="Preview charges").click()
        expect(self.page.locator("#comparison")).to_contain_text("162.50")
        expect(form.locator("#comparison")).to_contain_text("+₱12.50")
        form.get_by_role("checkbox").check()
        form.get_by_role("button", name="Approve and publish rate").click()
        self.page.locator(".timeline article summary").first.click()
        expect(self.page.locator(".timeline article").first).to_contain_text("Test resolution")
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "164.6")
        expect(form.locator("#amount-display")).to_have_text("162.50")
        form.locator("[type=submit]").click()
        expect(self.page.locator('tr[data-period="2026-12"]')).to_contain_text("162.50")

    def test_dashboard_bill_details_and_mobile_search(self):
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "160.6")
        form.locator("[type=submit]").click()
        expect(self.page.locator("[data-action=mark-paid]")).to_be_visible()
        self.page.goto("/dashboard/")
        expect(self.page.locator("#collectionsChart circle")).to_have_count(6)
        bill = self.page.locator(".bill-detail")
        search = self.page.locator("#table-search")
        reference = bill.inner_text()
        for width in (1440, 1024, 768, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 860})
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)
            self.assertTrue(self.page.locator(".table-responsive").evaluate("el => el.scrollWidth <= el.clientWidth"))
        self.page.locator("#sort-name").click()
        search.fill("missing")
        expect(bill).to_be_hidden()
        search.fill(reference)
        bill.click()
        expect(self.page.locator("#bill-amount")).to_have_text("₱110.00")
        self.page.keyboard.press("Escape")
        expect(bill).to_be_focused()
        bill.click()
        self.page.click("#open-selected-bill")
        expect(self.page.locator("#table-search")).to_have_value(reference)
        expect(self.page.locator("tr[data-period]:visible")).to_have_count(1)
        due = self.page.locator("tr[data-period]:visible").get_attribute("data-due")
        self.page.select_option("[data-filter-field=due]", "upcoming" if due == "overdue" else "overdue")
        expect(self.page.locator("tr[data-period]:visible")).to_have_count(0)

    def test_review_correction(self):
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "160.6")
        form.locator("[type=submit]").click()
        row = self.page.locator('tr[data-period="2026-12"]')
        trigger = row.locator('[data-action=edit-bill]')
        expect(trigger).to_be_visible()
        self.page.fill("#table-search", "Demo")
        self.page.select_option("#period-filter", "2026-12")
        trigger.click()
        editor = self.page.locator("#bill-correction")
        editor.locator("[name=current_reading]").fill("161.6")
        editor.locator("[name=reason]").fill("Verified meter log")
        expect(editor.locator("#correction-amount-display")).to_have_text("120.00")
        editor.get_by_text("Review correction").click()
        expect(self.page.locator("dialog[open]")).to_have_count(1)
        expect(editor.locator("#review-reason")).to_contain_text("Verified meter log")
        editor.get_by_text("Back to edit").click()
        editor.get_by_text("Review correction").click()
        editor.get_by_text("Save correction").click()
        expect(editor).not_to_be_visible()
        expect(row).to_contain_text("120.00")
        expect(row.locator("[data-action=mark-paid]")).to_have_attribute("data-amount", "120.00")
        expect(self.page.locator("#table-search")).to_have_value("Demo")
        expect(self.page.locator("#period-filter")).to_have_value("2026-12")
        trigger.click()
        editor.locator("summary").click()
        expect(editor.locator("article")).to_contain_text("Verified meter log")

    def test_payment_confirmation_and_history(self):
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "160.6")
        form.locator("[type=submit]").click()
        self.page.locator("[data-action=mark-paid]").click()
        payment = self.page.locator("#mark-paid-form")
        expect(self.page.locator("#preview-bill-id")).to_contain_text("December 2026")
        expect(payment.locator("[name=amount]")).to_have_value("110.00")
        payment.locator("[name=amount]").fill("109")
        payment.locator("[type=submit]").click()
        expect(payment.get_by_role("alert")).to_contain_text("full outstanding")
        payment.locator("[name=amount]").fill("110")
        payment.locator("[type=submit]").click()
        expect(self.page.locator("[data-action=mark-paid]")).to_have_count(0)
        self.page.goto("/bills/history/")
        self.page.locator("[data-filter-field=record]").select_option("recorded")
        expect(self.page.locator("#receipt-count")).to_have_text("1")
        expect(self.page.locator("#receipt-total")).to_have_text("₱110.00")
        self.page.locator(".expand:visible").click()
        expect(self.page.locator(".payment-detail")).to_contain_text("demo_admin")
        receipt = self.page.get_by_role("link", name="Review #")
        receipt.click()
        dialog = self.page.locator("#payment-review")
        dialog.locator("summary").click()
        expect(dialog).to_contain_text("collected by demo_admin")
        self.page.keyboard.press("Escape")
        expect(receipt).to_be_focused()
        self.page.set_viewport_size({"width": 375, "height": 812})
        receipt.click()
        self.page.click("#correct-payment")
        expect(self.page.locator("dialog[open]")).to_have_count(1)
        self.page.click("#cancel-payment-edit")
        expect(self.page.locator("#correct-payment")).to_be_focused()
        self.page.click("#correct-payment")
        self.page.fill("#payment-reason", "Verified collection ledger")
        dialog.locator("[type=submit]").click()
        expect(dialog.get_by_role("alert")).to_contain_text("Change the payment date or collector")
        self.page.select_option("#collector", label="demo_staff")
        dialog.locator("[type=submit]").click()
        expect(dialog).not_to_be_visible()
        expect(self.page.locator("[data-filter-field=record]")).to_have_value("recorded")
        expect(self.page.locator("tr[data-record=recorded]")).to_contain_text("demo_staff")
        receipt.click()
        dialog.locator("summary").click()
        expect(dialog).to_contain_text("Verified collection ledger")

    def test_generation_preview(self):
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "159.6")
        expect(form.locator("#amount-display")).to_have_text("100.00")
        with self.page.expect_response("**/bills/generate/") as generated:
            form.locator("[type=submit]").click()
        self.assertEqual(generated.value.status, 200)
        expect(self.page.locator('tr[data-period="2026-12"]')).to_contain_text("Demo001")

    def test_p2_01_malformed_lookup_cannot_initialize_zero(self):
        form = self.open_form()
        self.page.route("**/bills/last-reading/**", lambda route: route.fulfill(
            json={"consumer_id": self.consumer.pk, "last_reading": 0}
        ))
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.get_by_role("button", name="Retry")).to_be_visible()
        self.fill_readings(form, "159.6")
        expect(form.locator("[type=submit]")).to_be_disabled()
        expect(form.locator("[name=previous_reading]")).to_have_value("")
        expect(form.locator("#amount-display")).to_have_text("—")

    def test_p2_01_failed_lookup_blocks_generation(self):
        form = self.open_form()
        select = form.locator("select")
        select.select_option(str(self.consumer.pk))
        previous = form.locator("[name=previous_reading]")
        expect(previous).to_have_value("149.6")
        select.select_option(index=0)
        self.page.route("**/bills/last-reading/**", lambda route: route.abort(), times=1)
        with self.page.expect_event("requestfailed", predicate=lambda r: "/last-reading/" in r.url):
            select.select_option(str(self.consumer.pk))
        self.fill_readings(form, "159.6")
        retry = form.get_by_role("button", name="Retry")
        expect(retry).to_be_visible()
        expect(form.locator("[type=submit]")).to_be_disabled()
        expect(previous).to_have_value("")
        expect(form.locator("#amount-display")).to_have_text("—")
        retry.click()
        expect(previous).to_have_value("149.6")
        expect(form.locator("#consumption-display")).to_have_text("10.0")
        expect(form.locator("#amount-display")).to_have_text("100.00")
        expect(form.locator("[type=submit]")).to_be_enabled()

    def test_p2_01_late_lookup_cannot_replace_first_reading(self):
        form = self.open_form()
        pending = []
        self.page.route("**/bills/last-reading/**", lambda route: pending.append(route), times=1)
        select = form.locator("select")
        previous = form.locator("[name=previous_reading]")
        select.select_option(str(self.consumer.pk))
        expect(form.locator("#reading-status")).to_contain_text("Loading")
        self.fill_readings(form, "159.6")
        expect(form.locator("[type=submit]")).to_be_disabled()
        select.select_option(label="Demo002 T. Sample · TEST-002")
        expect(form.locator("#reading-status")).to_contain_text("First bill")
        expect(form.locator("[name=current_reading]")).to_have_value("")
        pending[0].continue_()
        self.page.wait_for_load_state("networkidle")
        expect(previous).to_have_value("0.0")
        self.fill_readings(form, "10.0")
        expect(form.locator("#amount-display")).to_have_text("100.00")
        expect(form.locator("[type=submit]")).to_be_enabled()

    def test_p2_01_conflict_requires_reverification(self):
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "159.6")
        self.page.route("**/bills/generate/", lambda route: route.fulfill(
            status=409, json={"status": "error", "message": "Reading changed."}
        ))
        form.locator("[type=submit]").click()
        expect(form.locator("#reading-status")).to_have_text("Reading changed.")
        expect(form.locator("[type=submit]")).to_be_disabled()
        expect(form.locator("[name=previous_reading]")).to_have_value("")
        expect(form.get_by_role("button", name="Retry")).to_be_visible()

    def test_p2_02_bill_conflict_keeps_verified_reading(self):
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "159.6")
        self.page.route("**/bills/generate/", lambda route: route.fulfill(
            status=409, json={"code": "bill_conflict", "message": "A different bill exists."}
        ))
        form.locator("[type=submit]").click()
        expect(form.locator("#bill-error")).to_have_text("A different bill exists.")
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        expect(form.locator("#retry-reading")).to_be_hidden()

    def test_p2_02_one_request_per_submit(self):
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "164.6")
        posts = []

        def intercept(route):
            posts.append(route.request.method)
            # Avoid a redirect or a write while counting the browser submissions.
            route.fulfill(status=400, json={"status": "error", "message": "Test response"})

        self.page.route("**/bills/generate/", intercept)
        form.locator("[type=submit]").click()
        self.page.wait_for_load_state("networkidle")
        self.assertEqual(posts, ["POST"])

    def test_p2_07_view_records_opens_bill_history(self):
        self.page.goto("/consumers/")
        row = self.page.locator("tr[data-consumer-id]").filter(has_text="Demo001")
        if not row.is_visible():
            self.page.get_by_role("button", name="Next", exact=True).click()
        with self.page.expect_response("**/consumers/*/bills/") as request:
            row.locator("[data-action=view-bills]").click()
        self.assertEqual(request.value.status, 200)
        modal = self.page.get_by_role("dialog")
        expect(modal).to_contain_text("Demo001")
        expect(modal).to_contain_text("149.6")
        expect(modal).to_contain_text("paid")
        self.page.keyboard.press("Escape")
        expect(modal).to_have_count(0)
        expect(row.locator("[data-action=view-bills]")).to_be_focused()
        self.page.locator("tr[data-consumer-id]").filter(has_text="Demo002").locator("[data-action=view-bills]").click()
        expect(modal).to_contain_text("Demo002")
        expect(modal).to_contain_text("No bills found")
        expect(modal).not_to_contain_text("Demo001")
        modal.get_by_role("button", name="Close records").click()
        expect(modal).to_have_count(0)

    def test_records_retry_and_retained_consumer(self):
        self.page.goto("/consumers/")
        row = self.page.locator("tr[data-consumer-id]").filter(has_text="Demo001")
        if not row.is_visible():
            self.page.get_by_role("button", name="Next", exact=True).click()
        self.page.route("**/api/consumers/*/bills/", lambda route: route.abort(), times=1)
        row.locator("[data-action=view-bills]").click()
        self.page.get_by_role("button", name="Retry", exact=True).click()
        expect(self.page.get_by_role("dialog")).to_contain_text("149.6")
        self.page.keyboard.press("Escape")
        expect(row.locator("[data-action=delete-consumer]")).to_have_count(0)
        expect(row.get_by_role("button", name="Delete unavailable")).to_be_disabled()
        self.page.fill("#table-search", "Demo001")
        self.page.select_option("[data-filter-field=account]", "disconnected")
        expect(row).to_be_hidden()
        self.page.select_option("[data-filter-field=account]", "active")
        expect(row).to_be_visible()

    def test_notice_simulation_page(self):
        self.page.goto("/notifications/send/")
        self.page.locator("#period").fill("2026-11")
        self.page.locator("#kind").select_option("disconnection")
        expect(self.page.locator("#message-template")).to_contain_text("disconnection")
        expect(self.page.locator("#message-template")).to_contain_text("November 2026")
        expect(self.page.locator("#message-template")).not_to_contain_text("{name}")
        self.page.get_by_role("button", name="Run simulation").click()
        expect(self.page.get_by_role("status")).to_contain_text("No SMS sent")
        expect(self.page.get_by_role("status")).to_contain_text("0 unpaid bills")

    def test_p2_08_cancel_closes_bill_editor(self):
        self.page.goto("/bills/history/")
        expect(self.page.locator("[data-action=edit-bill]")).to_have_count(0)
        form = self.open_form()
        form.locator("select").select_option(str(self.consumer.pk))
        expect(form.locator("[name=previous_reading]")).to_have_value("149.6")
        self.fill_readings(form, "160.6")
        form.locator("[type=submit]").click()
        self.page.locator("[data-action=edit-bill]:visible").first.click()
        editor = self.page.locator("#correction")
        editor.locator("[name=current_reading]").fill("174.6")
        expect(editor.locator("#correction-amount-display")).to_have_text("250.00")
        editor.get_by_text("Cancel", exact=True).click()
        expect(self.page.locator('[data-period="2026-12"]')).to_contain_text("110.00")
        expect(editor).to_have_count(0)

    def test_p2_08_single_match_disables_next(self):
        self.page.goto("/consumers/")
        search = self.page.locator("#table-search")
        next_page = self.page.get_by_role("button", name="Next", exact=True)
        next_page.click()
        search.fill("Demo001")
        expect(self.page.locator("tr[data-consumer-id]:visible")).to_have_count(1)
        expect(next_page).to_be_disabled()
        expect(self.page.locator(".pagination-info")).to_contain_text("1 to 1 of 1")
        search.fill("unknown")
        expect(self.page.get_by_text("No matching records.")).to_be_visible()
        search.fill("")
        expect(next_page).to_be_enabled()
        self.page.locator("th[data-sort=full_name]").press("Enter")
        expect(self.page.locator("tbody tr:visible").first).to_contain_text("Demo001")
        next_page.click()
        expect(self.page.locator("tbody tr:visible")).to_have_count(3)

    def test_mobile_register_controls_and_account_menu(self):
        self.page.set_viewport_size({"width": 320, "height": 800})
        self.page.goto("/consumers/")
        search = self.page.locator("#table-search")
        search.fill("test-001")
        rows = self.page.locator("tr[data-consumer-id]:visible")
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("Demo001")
        search.fill("")
        self.page.locator(".register-sort").select_option("1-asc")
        expect(rows.first).to_contain_text("Demo001")
        rows.first.locator("[data-action=view-bills]").click()
        expect(self.page.locator("#bills-table-container")).to_contain_text("149.6")
        self.page.keyboard.press("Escape")
        self.page.goto("/bills/history/")
        bill = self.page.locator("tr[data-bill-id]")
        search.fill("#" + bill.get_attribute("data-bill-id"))
        expect(bill).to_be_visible()
        expect(bill).to_contain_text("No receipt")
        bill.locator(".expand").click()
        expect(self.page.locator(".payment-detail")).to_contain_text("Marked paid in older records")
        filters = self.page.locator("#filter-toggle")
        expect(self.page.locator("#period-filter")).to_be_hidden()
        filters.click()
        self.page.locator("[data-filter-field=record]").select_option("recorded")
        filters.click()
        expect(filters).to_contain_text("Filters (1)")
        expect(self.page.locator(".payment-detail")).to_have_count(0)
        expect(self.page.locator("#receipt-total")).to_have_text("₱0.00")
        self.assertTrue(self.page.locator(".table-responsive").evaluate("el => el.scrollWidth <= el.clientWidth"))
        account = self.page.locator(".account-toggle")
        account.press("Enter")
        expect(self.page.locator(".logout-btn")).to_be_visible()
        self.page.keyboard.press("Escape")
        expect(account).to_be_focused()
        expect(self.page.locator(".logout-btn")).to_be_hidden()

    def test_p2_09_no_page_overflow_on_mobile(self):
        for width in (390, 1440):
            self.page.set_viewport_size({"width": width, "height": 844})
            for path in ("/bills/ongoing/", "/bills/history/", "/consumers/", "/dashboard/",
                         "/rates/", "/notifications/send/"):
                with self.subTest(width=width, path=path):
                    self.page.goto(path)
                    self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.locator("#open-menu").click()
        self.page.get_by_role("link", name="Ongoing Bills").click()
        form = self.page.locator("#generate-bill-form")
        trigger = self.page.locator("[data-action=generate-bill]")
        trigger.click()
        expect(form.locator("[name=billing_period]")).to_have_value(self.page.evaluate("billingMonth()"))
        self.page.keyboard.press("Escape")
        expect(trigger).to_be_focused()

    def test_dialog_focus_and_print_feedback(self):
        for path, action in (("/consumers/", "add-consumer"), ("/consumers/", "edit-consumer"),
                             ("/consumers/", "delete-consumer"), ("/dashboard/", "generate-report"),
                             ("/bills/ongoing/", "generate-bill"), ("/bills/ongoing/", "print-bills")):
            with self.subTest(action=action):
                self.page.goto(path)
                trigger = self.page.locator(f"[data-action={action}]:visible").first
                dialog = self.page.get_by_role("dialog")
                trigger.click()
                expect(dialog).to_be_visible()
                dialog.get_by_role("button", name="Cancel").click()
                expect(trigger).to_be_focused()
                trigger.click()
                expect(dialog).to_be_visible()
                self.page.keyboard.press("Escape")
                expect(trigger).to_be_focused()
        trigger.click()
        self.page.route("**/bills/print/", lambda route: route.abort(), times=1)
        dialog.locator("[type=submit]").click()
        expect(dialog.get_by_role("alert")).to_contain_text("connection")
        expect(dialog.locator("[type=submit]")).to_be_enabled()

    def test_consumer_error_is_visible_inside_modal(self):
        self.page.goto("/consumers/")
        self.page.locator("[data-action=edit-consumer]:visible").first.click()
        dialog = self.page.get_by_role("dialog")
        dialog.locator("[name=meter_number]").fill("TEST-001")
        dialog.locator("[type=submit]").click()
        expect(dialog.get_by_role("alert")).to_contain_text("Meter number")
        expect(dialog.locator("[type=submit]")).to_be_enabled()

    def test_combined_period_and_search_filters(self):
        self.page.goto("/bills/history/")
        self.page.locator("#period-filter").select_option("2026-11")
        search = self.page.locator("#table-search")
        search.fill("no such consumer")
        self.page.locator("[data-sort=amount]").click()
        expect(self.page.locator(".pagination-info")).to_contain_text("0 of 0")
        search.fill("demo001")
        expect(self.page.locator(".pagination-info")).to_contain_text("1 of 1")
        expect(self.page.locator("[data-period]:visible")).to_contain_text("Demo001")

    def test_public_and_staff_pages_initialize(self):
        errors = []
        self.page.on("pageerror", lambda exc: errors.append(str(exc)))
        self.context.clear_cookies()
        for width in (390, 1440):
            self.page.set_viewport_size({"width": width, "height": 844})
            for path in ("/", "/login/", "/track-bill/"):
                with self.subTest(width=width, path=path):
                    self.page.goto(path)
                    self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)
                    if path != "/":
                        panel = self.page.locator(".panel").bounding_box()
                        self.assertAlmostEqual(panel["x"] + panel["width"] / 2, width / 2, delta=2)
                    self.assertLessEqual(self.page.locator(".nav-links").bounding_box()["x"] +
                                         self.page.locator(".nav-links").bounding_box()["width"], width)
        self.login("demo_staff")
        expect(self.page.locator("#report-modal-overlay")).to_have_count(0)
        expect(self.page.locator(".pagination-info")).to_contain_text("0 of 0")
        self.assertEqual(errors, [])

    def test_public_lookup_from_printed_code(self):
        self.context.clear_cookies()
        self.page.goto("/track-bill/")
        self.page.get_by_label("Bill code", exact=True).fill(self.code)
        self.page.get_by_role("button", name="Track", exact=True).click()
        expect(self.page.locator(".amount-value")).to_have_text(chr(8369) + "0.00")
        expect(self.page.locator(".status-badge")).to_have_text("Paid")
        self.assertNotIn(self.code, self.page.url)
        expect(self.page.locator("body")).not_to_contain_text("Demo001")

    def test_p2_10_invalid_lookup_shows_one_error(self):
        self.page.goto("/track-bill/")
        for value in ("99999", "invalid"):
            self.page.get_by_label("Bill code", exact=True).fill(value)
            self.page.get_by_role("button", name="Track", exact=True).click()
            expect(self.page.locator(".alert-error:visible")).to_have_count(1)
            expect(self.page.get_by_role("alert")).to_contain_text("private code")

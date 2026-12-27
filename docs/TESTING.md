# Water billing regression tests

Use 64-bit Python 3.13 on Windows (tested with 3.13.3), Google Chrome and the complete working-tree billing migrations through 0005. A checkout missing the guarded 0002 migration cannot reproduce the upgrade test. Run from the repository root in PowerShell.

```powershell
$envDir = Join-Path $env:TEMP ('water-billing-tests-' + [guid]::NewGuid())
py -3.13 -m venv $envDir
$python = Join-Path $envDir 'Scripts\python.exe'
& $python -I -m pip install --require-hashes -r requirements-win-py313.lock
& $python -I -m pip check
& $python -B manage.py test billing billing.tests.browser.workflows --settings=water_billing_system.test_settings --noinput -v 2
```

If the Windows launcher cannot find Python 3.13, replace `py -3.13` with a direct call to your Python 3.13 executable. Omit the `billing.tests.browser.workflows` label for Django tests alone. Browser tests use installed Chrome by default. Set `$env:BILLING_BROWSER = 'msedge'` to try installed Edge.

The Django runner creates the schema in memory. The upgrade test restores a synthetic 0001 snapshot into that disposable database. The browser suite starts its own loopback server, blocks external page requests and uses generated credentials. Mail stays in memory and Twilio clients are disabled. No standalone server or manual migration step is required. The older `docs/archive/misc/test_api.py` script writes to a running application and is excluded.

## Phase 4.2 migration safety

Run the rehearsal without touching the working database.

```powershell
& $python -B manage.py test billing.tests.test_migrations --settings=water_billing_system.test_settings --noinput -v 2
```

| Starting state | Expected behavior of Django migrate |
| --- | --- |
| No billing tables or history | Create the schema through 0005 |
| 0001 with an empty payment table | Verify zero rows and remove the empty table |
| 0001 with any payments, including zero-value entries | Report count and total, then stop before writes |
| 0002 with the expected tables | Add tariffs and correction history. Preserve bill values with an unknown historical rate |
| 0003 with the expected tables | Add empty receipt and payment correction tables. Preserve paid flags |
| 0004 with the expected tables | Preserve previous notice flags with outcome marked legacy and no inferred operator |
| 0005 already applied with the expected tables | Leave billing records and migration history intact |
| Unknown billing history or inconsistent table list | Stop for manual review |

Keep `billing/apps.py`, `billing/migration_safety.py` and the guarded `0002_delete_payment.py` together. Update the supported histories and table list when adding migrations. The command preflight runs during migration execution. A plan listing or raw SQL export does not perform the same checks.

On a blocked upgrade, preserve the source and work on a verified copy. Do not delete payments, fake migration entries or edit the history to bypass the stop. Reconcile payment identifiers, bill links, amounts, dates, collectors and notes before approving a transfer. Require matching counts and sums, valid foreign keys and a successful restore rehearsal. Reversing 0002 only recreates an empty table. Recover missing records from a verified earlier snapshot.

## Phase 4.3 meter readings

Use the full command above with `-k test_p2_01 -k test_generation -k test_p2_02 -k test_p2_06` to focus on reading validation and its related regressions.

The website and API compare the submitted previous reading with the selected consumer's latest reading. A stale value returns HTTP 409 on AJAX and API generation. Refresh the reading and review the preview before submitting again. A first bill keeps the existing zero baseline only when there are no readings or bills. An account with an unexplained gap in its history needs review.

## Phase 4.4 bill generation

Run the full command above with `-k test_generation -k test_p2_02` to check simultaneous website and API submissions, SQLite lock handling, rollback after an interrupted save and browser submission behavior.

A new bill requires an active consumer. The reading and bill commit together. If the response is lost, retry with the same consumer, billing month, previous and current readings and due date. A matching retry returns the original bill, including its payment status. A different submission for that month leaves the original records intact.

## Phase 4.5 scheduled water rates

Use the full command above with `-k test_rates -k test_schedule_rate -k test_p2_03 -k test_p2_05 -k test_p2_08_cancel -k test_0002` for focused coverage. All approved rates in tests are synthetic.

Migration `0003_scheduled_tariffs` creates an empty schedule and a correction log. It preserves historical bill amounts without assigning a rate. Before rollout, verify a recovery copy, rehearse migration on that copy and review all existing administrator accounts. Public registrations previously accepted role selection. Phase 4.6 closes public staff registration. Existing accounts are unchanged.

After an authorized migration, an administrator opens **Bills ? Water Rates**, confirms the official first billing month, base charge, included m?, excess charge and unit, final rounding and approval reference. Preview the examples and compare with official amounts before publishing. The prefilled values only reproduce the prior software. Publishing requires the same signed preview within 30 minutes. Verify each month needed for outstanding billing. No rate is seeded and uncovered months cannot generate new bills.

The last published rate effective on or before the billing month applies. Rates use proportional excess volume and a final rounding to cents. Schedules cannot replace an existing month or affect bills already linked to a rate. Paid and legacy readings stay locked. Admins can correct the latest unpaid rate-linked bill from **Ongoing Bills**. A correction requires a reason and retains the operator, time, original reading, amounts and due dates. The bill and its reading are retained together.

## Phase 4.6 access control

Use the full command with `-k test_access -k test_p2_06 -k test_p2_10 -k test_public_lookup` for focused coverage.

| Action | Staff | Barangay admin | Superuser |
| --- | --- | --- | --- |
| Register consumers, generate and print bills, record full payments | Yes | Yes | Yes |
| Manage consumers and standalone readings, review corrections, publish rates | No | Yes | Yes |
| Financial dashboard totals, monthly reports, notice history and bulk notices | No | Yes | Yes |
| Django administration and role assignment | No | No | Requires Django staff flag |

Public account registration is disabled. Check existing account ownership and roles before enabling staff access. The customer lookup accepts one private printed code by POST. Treat it as a bearer credential. It has no expiry, and copies confer the same access. A reprint of the same bill uses the same code under the same key. The lookup returns only billing month, charge, balance, due date and payment status. It limits attempts by remote address using Django's cache. The default limit of 15 per minute is per process. Review proxy addresses and configure shared caching before multi-worker deployment.

Use an independently generated, persistent `DJANGO_SECRET_KEY` supplied outside the repository. Protect it with the recovery material. A key change requires fresh logins and reprints. Review previously tracked credentials and rotate any that were real. The isolated test settings provide their own ephemeral key, synthetic data and disabled delivery.

## Phase 4.7 full payments and reconciliation

Use the full command with `-k test_payments -k test_payment_confirmation -k test_migrations` for focused coverage. Rehearse migration `0004_receipts` on an isolated copy first. It adds receipt and payment correction tables and leaves previously paid bills without a receipt. Reverse migration is blocked when receipts exist. Retain the original guarded migration 0002 and the unmodified source database.

Staff and administrators use **Ongoing Bills ? Record full payment** to confirm the amount and payment date. The signed-in operator is the original collector. A bill can have only one receipt. Review **Bill History** after an uncertain response. Admins can open **Review** to correct a date or collector with a reason. Each revision retains old and new values, author, time and reason. The amount and original entry are fixed. Refunds, reversals and partial payments are outside this workflow.

In a detailed monthly report, compare the sum of the dated receipt rows against the payments received for the month. A January bill paid in March appears in the January bill list and the March collection list. A payment date correction moves the receipt between collection periods. The billing-month summary measures the current paid share by count and by billed value. Both include historical paid flags. Unknown dates are listed separately and excluded from the dashboard collection totals and the calendar-month receipt figures.

## Phase 4.8 consumer records and notices

Run the full command with `-k records -k notice -k test_p2_07` for focused coverage. The tests cover consumer history, empty accounts, retry after a failed lookup, protected deletion, direct consumer forms and notification outcomes. Provider responses are local fakes. Simulation performs no delivery.

Rehearse `0005_notice_outcomes` on a disposable copy. Reconcile existing notification counts and original flags. Historical flags cannot establish delivery. Verify new rows show the operator and outcome. Reversing the migration stops if that would remove recorded outcomes. The normal migration command also checks for receipts before reverting across 0004.

## Phase 4.9 runtime verification

The isolated upgrade went from Django 5.0.2 through 5.1.15 to 5.2.20. Use `docs/archive/requirements-legacy.txt` only with pre-upgrade Phase 4.8 sources for comparison. The current models and pending migrations 0003 and 0004 use the newer constraint keyword. No schema changes were detected. The existing restriction on adding bills in Django admin remains in effect. Use the audited generation workflow.

- `requirements.txt` pins the application dependencies. Time zone data is explicit for Manila dates. Configuration is read from the process environment.
- `requirements-test.txt` adds Playwright to those pins. Use this for a portable trial and rerun the tests on any new platform.
- `requirements-win-py313.lock` pins all 24 runtime and test wheels with SHA-256 hashes. Regenerate and review it whenever the direct requirements change. Chrome itself is installed separately.
- For an offline rebuild, download the locked wheels with `pip download --dest WHEELS -r requirements-win-py313.lock` on a matching connected system. Transfer the wheels and lock together. Add `--no-index --find-links WHEELS` to the installation command above.

Before publishing, review the Git index. The original repository tracks the working database and 44 bytecode files. Ignore rules only cover new untracked files. The recovery migration 0002 and the later migrations through 0005 must accompany the code. Avoid publishing private database contents or credentials. Verify HTTPS redirects and HSTS with the actual hosting configuration during release rehearsal. An isolated Django deployment check reported W008 and W004.

## Phase 4.10 interface stabilization

Use the full command with `-k p2_08 -k p2_09 -k combined_period -k dialog_focus -k consumer_error -k public_and_staff` for focused browser coverage. Tests use 390 and 1440 CSS pixel layouts with external services blocked.

The dashboard, consumer list, ongoing bills and bill history share one table controller in `static/js/base.js`. Check that search and period filters remain combined during sorting. Zero or one result disables both pagination buttons. Sorting and filter changes reset the page. Wide tables scroll inside their own containers.

Cancel, Escape and close controls should return focus to the opener. On a narrow display, open Menu, choose Ongoing Bills and open Generate Bill. The initial month follows Manila time. Simulate a failed print request and a duplicate meter number to check that feedback is visible in the open dialog and another submission is possible.

## Release checklist

1. Confirm that the release includes the new billing modules, migrations 0002–0005, templates, static assets and dependency locks. Review untracked files. Exclude working databases, secrets, bytecode and generated files from distribution. Ignore rules do not remove tracked files or their history.
2. Use the pinned environment above. Run the regression suite and check for model drift with `& $python -B manage.py makemigrations --check --dry-run --settings=water_billing_system.test_settings`.
3. Before upgrading existing data, obtain approval for a private recovery checkpoint. Preserve the working tree, local data and stable signing key securely. Verify restoration into a separate, isolated project directory. Confirm the resolved database path there before applying migrations to that copy. Compare consumer, meter reading and bill counts, charges, paid flags and foreign keys before and after. Resolve discrepancies before touching the original. See [migration safety](#phase-42-migration-safety).
4. On the approved staging host, set the private runtime variables with debug disabled. Run `& $python -B manage.py check --deploy` and `& $python -B manage.py collectstatic --dry-run --noinput`. Review the result before collecting files. Serve only the generated `staticfiles/` directory under `/static/`. Verify the admin CSS and `/static/images/actions.svg`. Keep the project root private.
5. Verify HTTPS redirects, HSTS, secure cookies and proxy handling against the actual host. Check role restrictions, the approved first tariff and a private bill lookup using synthetic records. Keep notices in simulation during rehearsal. Confirm a rollback path before authorizing a live upgrade.

## Regression baseline

Phase 4.10 has 83 tests with no expected failures. The table lists the regression cases linked to Phase 2 findings. Real-device usability and deployment checks remain separate.

| Finding | Expected failures | What to verify |
| --- | ---: | --- |
| P2-01 | 0 | Failed lookups block submission until a verified retry |
| P2-02 | 0 | One request per click, atomic saves and safe retries under contention |
| P2-03 | 0 | Partial reading edits and consistent paid charges |
| P2-04 | 0 | Populated upgrades stop with all payments intact |
| P2-05 | 0 | Paid tracker, printed balance and report generation date |
| P2-06 | 0 | Older periods are rejected. Staff can collect on both interfaces |
| P2-07 | 0 | Linked consumers are retained. View Records handles history, empty results and retries |
| P2-08 | 0 | Cancel closes the editor. Pagination respects filtered results |
| P2-09 | 0 | No page overflow at 390 and 1440 CSS pixels |
| P2-10 | 0 | One alert per invalid lookup |

P2-11 covers admin pages on the 3.13 baseline. Python 3.14 failed those checks during Phase 2. The tariff examples use synthetic rates. Staff payment permissions are covered on both interfaces.

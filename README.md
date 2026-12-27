# Barangay Mahayahay Water Billing System

See [release preparation and recovery](docs/RELEASE.md) before staging or publishing.

## Overview

The **Barangay Mahayahay Water Billing System** is a comprehensive web-based application designed to streamline water utility billing, consumer management, and payment tracking for the barangay's water distribution system. Built with Django and modern web technologies, the system provides an intuitive interface for administrators and staff to manage consumers, generate bills, and send notifications.

## Features

### Consumer Management
- **Consumer records** – Disconnect accounts with billing or reading history. Only unused accounts can be deleted.
- **Account Status Tracking** – Mark accounts as active or disconnected
- **Search & Filter** – Quickly locate consumers by name
- **Sortable Table** – Sort consumers by ID, name, contact, or status

### Billing System
- **Monthly rates** – Calculate charges using the approved tariff effective for the billing month. Configure the base charge, included volume and excess rate in Water Rates.
- **Billing History** – View and manage paid/unpaid bills
- **Corrections** – Retain issued bills and record the reason for eligible corrections to the latest unpaid bill.
- **Track Bill** – Use the private printed code to view one bill's month, charge, balance, due date and payment status.
- **Unique Constraints** – Prevent duplicate bills for the same consumer/period

### Payment Management
- **Full payments** – Record amount, date, collector and correction history
- **Payment Tracking** – Monitor outstanding and paid amounts
- **Status Badges** – Visual indicators for paid/unpaid status

### Reporting & Analytics
- **Dashboard** – Real-time statistics on:
  - Total consumers and active connections
  - Outstanding bill count and total collections
  - 6-month revenue trend chart
- **Bill History Reports** – Track all paid transactions
- **Ongoing Bills View** – Monitor unpaid bills by due date

### Printing & Notifications
- **Batch Print** – Print multiple bills for a selected billing period
- **Individual Print** – Print specific customer bills
- **Notice simulation** and separately confirmed SMS delivery
- **Notification Types:**
  - New Bill Notice
  - Payment Reminder
  - Disconnection Notice

### User Authentication
- **Role-Based Access** – Admin and Staff user types
- **Login/Logout** – Secure session management
- **Protected Routes** – Login-required for all protected pages
- **Permissions** – Admin-only actions for sensitive operations

## Technology Stack

- **Backend:** Django 5.2.20 LTS with Django REST Framework 3.18.3 on Python 3.13
- **Database:** SQLite (tested locally)
- **Frontend:** HTML5, CSS3, JavaScript (Vanilla)
- **Icons:** Font Awesome 6
- **Responsive Design:** Mobile-friendly CSS Grid & Flexbox

## Installation & Setup

### Configured Windows workstation

From the project root, run `.\run-local.ps1 -Check` to check Django or `.\run-local.ps1` to start the local site at `http://127.0.0.1:8000/`. Stop it with Ctrl+C. Restart after code changes. This launcher expects an existing local database and the dedicated runtime below. It enables local debugging, disables live SMS and uses the current Windows user's protected signing key at `%LOCALAPPDATA%\MahayahayWaterBilling\local-signing-key.dpapi`.

Keep that key private. A copy of the project alone cannot reproduce the local printed codes. The protected file depends on the original Windows profile. Use a separately managed persistent key for deployment.

### Fresh setup

For an existing database, start with the [release checklist](docs/TESTING.md#release-checklist). The current application requires billing migrations through 0005. A database at 0002 lacks the rate, receipt and notice changes required by this version.

### Prerequisites
- 64-bit Python 3.13 (tested with 3.13.3 on Windows)
- pip
- Git only when working from a repository

### Steps

1. Open PowerShell in the project root containing `manage.py`. For isolated regression testing, use [TESTING.md](docs/TESTING.md) instead of the application setup steps below.

2. Create a virtual environment outside the project.
   ```powershell
   $envDir = Join-Path $env:LOCALAPPDATA 'water-billing-runtime-52'
   py -3.13 -m venv $envDir
   $python = Join-Path $envDir 'Scripts\python.exe'
   ```

3. Install the runtime requirements.
   ```powershell
   & $python -m pip install -r requirements.txt
   & $python -m pip check
   ```
   For the exact Windows x64 build with browser test dependencies, install `requirements-win-py313.lock` in a fresh environment instead.

4. **Configure environment variables**
   - Set variables in the runtime environment. `.env.example` lists their names. The application does not load a local file.
   - Supply a strong, persistent `DJANGO_SECRET_KEY` from private storage. Keep it stable for printed bill codes. Changing it invalidates existing codes and sessions.
   - Set `DJANGO_ALLOWED_HOSTS` to comma-separated hostnames. The default allows only localhost and 127.0.0.1. HTTPS cookies are enabled by default. Use `DJANGO_DEBUG=1` only for isolated local HTTP development.
   - Review existing staff and administrator accounts before rollout. Public registration is closed. Staff can collect payments. Financial reports and bulk notices require administrator access.
   - See [TESTING.md](docs/TESTING.md) for migration safeguards, recovery checks and first-rate approval before generating bills.

5. **Run migrations only on an approved target**

   The default target is the project-root `db.sqlite3`. Verify the recovery copy and migration history first.
   ```powershell
   & $python -B manage.py migrate
   ```

6. **Create Superuser**
   ```powershell
   & $python -B manage.py createsuperuser
   ```

7. **Run Development Server**
   ```powershell
   & $python -B manage.py runserver
   ```
   Access at `http://127.0.0.1:8000` with local development settings. Use the same `$python` for all commands to avoid starting Django from a different installation.

## Usage Guide

### For Administrators
1. **Login** with admin credentials
2. **Manage Consumers** – Add, edit or disconnect accounts
3. **Generate Bills** – Create monthly bills with meter readings
4. **Track Payments** – Mark bills as paid, monitor collections
5. **Send Notifications** – Simulate notices or confirm SMS for unpaid accounts
6. **View Reports** – Check dashboard for trends and statistics

### For Staff
1. **Login** with staff credentials
2. **View Bills** – Access ongoing and historical bills
3. **Print Bills** – Generate batch or individual bill printouts
4. **Consumer Info** – Look up consumer details and billing history
5. **Track Status** – Monitor outstanding bills and record full payments

## SMS Configuration

Both interfaces default to simulation and record outcomes without sending messages. Live SMS requires explicit confirmation and all three private environment settings (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`). Do not enable delivery until authorized. Use the recent notices list to review attempts. A provider acceptance does not confirm delivery. Check uncertain attempts with the provider before retrying to avoid duplicate messages.

## File Structure

```
it-101-water-billing/
├── billing/                    # Main Django app
│   ├── models.py              # Database models
│   ├── views.py               # Business logic
│   ├── urls.py                # URL routing
│   ├── admin.py               # Django admin config
│   ├── migrations/            # Database migrations
│   └── tests/                 # Django and optional browser tests
├── docs/                       # Testing, API and release guides
├── templates/                  # HTML templates
│   ├── base.html              # Base layout
│   ├── dashboard.html         # Admin dashboard
│   ├── ongoing_bills.html     # Unpaid bills management
│   ├── bill_history.html      # Paid bills archive
│   ├── consumers.html         # Consumer management
│   ├── send_notifications.html # Bulk notification form
│   └── ...
├── static/                     # Static files
│   ├── css/                   # Stylesheets
│   ├── js/                    # JavaScript files
│   └── images/                # Logo & assets
├── water_billing_system/      # Django settings
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── manage.py                  # Django CLI
├── requirements.txt           # Python dependencies
└── README.md                  # This file
```

## Web routes

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/dashboard/` | GET | Admin dashboard |
| `/bills/ongoing/` | GET | Unpaid bills list |
| `/bills/history/` | GET | Paid bills archive |
| `/consumers/` | GET | Consumer list |
| `/consumers/add/` | POST | Create consumer |
| `/consumers/edit/<id>/` | POST | Update consumer |
| `/consumers/delete/<id>/` | POST | Delete consumer |
| `/bills/generate/` | POST | Create bill |
| `/bills/mark-paid/<id>/` | POST | Mark bill as paid |
| `/bills/print/` | POST/GET | Print bills |
| `/notifications/send/` | POST | Send bulk notifications |

## Troubleshooting

### Bills Not Appearing
- Verify consumer exists and has active status
- Check billing period matches the month
- Check the previous reading and the approved tariff for the billing month

### Notifications Not Sending
- Verify the chosen mode, private SMS configuration, unpaid status and a local mobile number beginning with 09. Disconnection notices require an overdue bill.
- Review the recorded outcome and [notification API documentation](docs/api_documentation.md#notification-endpoints).

### Permission Denied Errors
- Ensure user is logged in with admin/superuser role
- Check admin/staff status in user profile

## Support & Maintenance

For issues, bugs, or feature requests, contact the development team or file an issue in the repository.

---

**Developed for:** Barangay Mahayahay

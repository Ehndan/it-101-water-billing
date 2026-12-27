# Barangay Mahayahay Water Billing System

**IT 101 Group Project**

The **Barangay Mahayahay Water Billing System** is a Django web-based application designed to simplify water utility management for barangay personnel and residents. It provides centralized consumer management, meter reading records, automated bill calculations, configurable water rates, payment tracking, SMS notifications, and monthly financial reports. Residents can also securely check their billing information using a private bill code. The system aims to improve operational efficiency, billing accuracy, and transparency.

## Project objectives

- Calculate charges consistently using the approved water rate for each billing month.
- Prevent duplicate bills for the same consumer and period.
- Preserve account history so staff can trace payments and explain corrections.
- Help administrators identify overdue bills and monitor collections.
- Give consumers a way to check a single bill without exposing their full account history.

## Technologies and tools

| Component           | Technology                                                            |
| ------------------- | --------------------------------------------------------------------- |
| Backend             | Python 3.13, Django 5.2.20 LTS, Django REST Framework 3.18.3          |
| Local database      | SQLite                                                                |
| User interface      | HTML5, CSS3 with Grid and Flexbox, vanilla JavaScript, Font Awesome 6 |
| Windows development | PowerShell, Python venv, pip, Git (optional)                          |
| Testing             | Django tests and optional browser tests                               |
| SMS notifications   | Twilio (optional). Simulation is the default.                         |

## Installation and setup

### First installation on Windows

Install **64-bit Python 3.13** with pip. The setup uses Python 3.13.3. Clone the repository with Git or extract the complete project ZIP. Open PowerShell in the folder containing `manage.py` and keep the same session open throughout setup.

1. Create a virtual environment outside the project.
   ```powershell
   $envDir = Join-Path $env:LOCALAPPDATA 'water-billing-runtime-52'
   py -3.13 -m venv $envDir
   $python = Join-Path $envDir 'Scripts\python.exe'
   ```
2. Install the runtime requirements.
   ```powershell
   & $python -m pip install -r requirements.txt
   & $python -m pip check
   ```
   For the exact Windows x64 build with browser test dependencies, install `requirements-win-py313.lock` in a fresh environment instead.
4. **Configure environment variables**
   - Set variables in the runtime environment. `.env.example` lists their names. The application does not load a local file.
   - Supply a strong, persistent `DJANGO_SECRET_KEY` from private storage. Keep it stable for printed bill codes. Changing it invalidates existing codes and sessions.
   - Set `DJANGO_ALLOWED_HOSTS` to comma-separated hostnames. The default allows only localhost and 127.0.0.1. HTTPS cookies are enabled by default. Use `DJANGO_DEBUG=1` only for isolated local HTTP development.
   - For a local HTTP demo, set `$env:DJANGO_DEBUG = '1'` in PowerShell. Leave Twilio credentials unset.
   - Review existing staff and administrator accounts before rollout. Public registration is closed. Staff can collect payments. Financial reports and bulk notices require administrator access.
   - See [TESTING.md]\(docs/TESTING.md) for migration safeguards, recovery checks and first-rate approval before generating bills.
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
   Access at `http://127.0.0.1:8000` with local development settings. Use the same $python for all commands to avoid starting Django from a different installation.

## Usage guide

Administrators manage accounts, rates, reports, and bulk notices. Staff can look up consumers, review billing history, print bills, and collect full payments. Public registration is closed.

### Walk through one billing cycle

Use a fictional account and a local test database for a classroom demonstration.

1. **Approve the rate.** Sign in as an administrator. In **Water Rates**, check the base charge, included volume, and excess rate effective for the selected month. Follow the [first-rate approval instructions]\(docs/TESTING.md) before generating the first bill.
2. **Find the consumer.** Open **Consumers**, search by name, and confirm the account is active. Add a test consumer if needed.
3. **Generate the bill.** Select the billing month and check the previous and current meter readings. A change from 125 m³ to 138 m³ means the consumer used **13 m³**. The amount due depends on the approved rate for that month.
4. **Review and print.** Find the bill in **Ongoing Bills**. Check the charge and due date. Print one bill or select a billing period for batch printing. Keep the printed tracking code private.
5. **Record full payment.** As staff or an administrator, confirm the amount, payment date, and collector. Verify that the paid bill appears in **Bill History**.
6. **Review collections.** As an administrator, check the dashboard for outstanding bills, total collections, active connections, and the six-month revenue trend.

### Corrections and account history

Record a reason when correcting an eligible latest unpaid bill. The system retains issued bills and payment correction history. Disconnect consumers with existing readings or bills. Only unused accounts can be deleted.

## Notices and SMS

Administrators can simulate a new bill notice, payment reminder, or disconnection notice. Use simulation for classroom demonstrations.

Simulation records the outcome without sending a message. Live SMS requires explicit confirmation and all three private environment settings (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`). Do not enable delivery until authorized. Use the recent notices list to review attempts. A provider acceptance does not confirm delivery. Check uncertain attempts with the provider before retrying to avoid duplicate messages.

## Project structure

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

| Endpoint                  | Method   | Purpose                   |
| ------------------------- | -------- | ------------------------- |
| `/dashboard/`             | GET      | Admin dashboard           |
| `/bills/ongoing/`         | GET      | Unpaid bills list         |
| `/bills/history/`         | GET      | Paid bills archive        |
| `/consumers/`             | GET      | Consumer list             |
| `/consumers/add/`         | POST     | Create consumer           |
| `/consumers/edit/<id>/`   | POST     | Update consumer           |
| `/consumers/delete/<id>/` | POST     | Delete an unused consumer |
| `/bills/generate/`        | POST     | Create bill               |
| `/bills/mark-paid/<id>/`  | POST     | Mark bill as paid         |
| `/bills/print/`           | POST/GET | Print bills               |
| `/notifications/send/`    | POST     | Send bulk notifications   |


## Group members and contributions

| Group member            | Contribution    |
| ----------------------- | --------------- |
| Daniel L. Macaraeg Jr.  | Development     |
| Peter John Q. Sarmiento | Development     |
| Joel Daniel L. Navarra  | Development     |
| Raymond Jay B. Mondres  | Documentation   | 

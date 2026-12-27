<a id="top"></a>

<h1 align="center">Barangay Mahayahay Water Billing System</h1>

<p align="center"> <strong>IT 101 – Human-Computer Interaction &nbsp; | &nbsp; Group Project</strong> </p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=fff" alt="Python">
  <img src="https://img.shields.io/badge/Django-%23092E20.svg?logo=django&logoColor=white" alt="Django">
  <img src="https://img.shields.io/badge/SQLite-%2307405e.svg?logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/HTML5-E34F26?logo=html5&logoColor=white" alt="HTML5">
  <img src="https://img.shields.io/badge/CSS-1572B6?logo=css&logoColor=white" alt="CSS">
  <img src="https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black" alt="JavaScript">
</p>

<p align="center"> <a href="#key-features">Features</a> · <a href="#installation-and-setup">Setup</a> · <a href="#usage-guide">Usage</a> · <a href="#notices-and-sms">SMS</a> · <a href="#additional-documentation">Docs</a> · <a href="#group-members-and-contributions">Members</a> </p>

* * *

The **Barangay Mahayahay Water Billing System** is a Django web-based application designed to simplify water utility management for barangay personnel and residents. It provides centralized consumer management, meter reading records, automated bill calculations, configurable water rates, payment tracking, SMS notifications, and monthly financial reports.

Residents can also securely check their billing information using a **private bill code**. The system aims to improve operational efficiency, billing accuracy, and transparency.

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Water Billing System Dashboard" width="100%">
</p>

## Project objectives

- Calculate charges consistently using the approved water rate for each billing month.
  
- Prevent duplicate bills for the same consumer and period.
  
- Preserve account history so staff can trace payments and explain corrections.
  
- Help administrators identify overdue bills and monitor collections.
  
- Give consumers a way to check a single bill without exposing their full account history.
  

## Key features

| Area | Features |
| --- | --- |
| **Consumer accounts** | Consumer account management and role-based access control |
| **Meter readings** | Meter reading and consumption tracking |
| **Billing** | Automated monthly billing, configurable water rates, and individual or batch bill printing |
| **Payments and corrections** | Payment recording, billing history, bill corrections, and audit history |
| **Resident services** | Public bill tracking, SMS notifications, and reminders |
| **Reporting** | Financial reports and collection monitoring |

## Technologies and tools

| Component | Technology |
| --- | --- |
| **Backend** | Python 3.13, Django 5.2.20 LTS, Django REST Framework 3.18.3 |
| **Local database** | SQLite |
| **User interface** | HTML5, CSS3 with Grid and Flexbox, vanilla JavaScript, Font Awesome 6 |
| **Windows development** | Command Prompt, PowerShell, Python venv, pip, Git (optional) |
| **Testing** | Django tests and optional browser tests |
| **SMS notifications** | Twilio (optional). Simulation is the default. |

## Installation and setup

### Prerequisites

Install [64-bit Python 3.13](https://www.python.org/downloads/windows/) with pip and the Python launcher. Install [Git for Windows](https://git-scm.com/downloads/win) if you plan to clone the project.

Open **Command Prompt (CMD)** in the folder where you want to save the project.

### 1\. Clone the project

```cmd
git clone https://github.com/Ehndan/it-101-water-billing.git
cd it-101-water-billing
```

If you downloaded the ZIP, extract it and open CMD in the folder containing `manage.py` instead.

### 2\. Create and activate a virtual environment

```cmd
py -3.13 -m venv .venv
.venv\Scripts\activate.bat
```

### 3\. Install the dependencies

```cmd
python -m pip install -r requirements.txt
```

### 4\. Set up the local database

> \[!IMPORTANT\]  
> If you already have a database, follow the [upgrade checklist](docs/TESTING.md#release-checklist) before applying any pending migrations.

```cmd
python run_local.py setup
```

On a fresh installation, this runs Django's migrations and creates a protected signing key for printed bill codes.

### 5\. Create an administrator account

```cmd
python manage.py createsuperuser
```

Follow the prompts. Your password stays hidden while you type.

### 6\. Start the server

```cmd
python run_local.py
```

Open [**http://127.0.0.1:8000/**](http://127.0.0.1:8000/) and sign in with your administrator account. Keep CMD open. Press <kbd>Ctrl</kbd> + <kbd>C</kbd> to stop the server.

> \[!NOTE\]  
> The local launcher loads the signing key, starts Django on this computer, and disables live SMS. A plain `python manage.py runserver` requires you to configure the key manually.

### Run again later

Open CMD in the project folder and run these two commands.

```cmd
.venv\Scripts\activate.bat
python run_local.py
```

## Usage guide

| Role | Access |
| --- | --- |
| **Administrators** | Manage accounts, rates, reports, and bulk notices. |
| **Staff** | Look up consumers, review billing history, print bills, and collect full payments. |
| **Residents** | Check a single bill using its private tracking code. |

Public registration is closed.

### Walk through one billing cycle

1. **Approve the rate.** Sign in as an administrator. In **Water Rates**, check the base charge, included volume, and excess rate effective for the selected month. Follow the first-rate approval instructions before generating the first bill.
   
2. **Find the consumer.** Open **Consumers**, search by name, and confirm the account is active. Add a test consumer if needed.
   
3. **Generate the bill.** Select the billing month and check the previous and current meter readings. The amount due depends on the approved rate for that month.
   
   | Previous reading | Current reading | Consumption |
   | --- | --- | --- |
   | 125 m³ | 138 m³ | **13 m³** |
   
4. **Review and print.** Find the bill in **Ongoing Bills**. Check the charge and due date. Print one bill or select a billing period for batch printing. Keep the printed tracking code private.
   
5. **Record full payment.** As staff or an administrator, confirm the amount, payment date, and collector. Verify that the paid bill appears in **Bill History**.
   
6. **Review collections.** As an administrator, check the dashboard for outstanding bills, total collections, active connections, and the six-month revenue trend.
   

### Corrections and account history

Record a reason when correcting an eligible latest unpaid bill. The system retains issued bills and payment correction history. Disconnect consumers with existing readings or bills. **Only unused accounts can be deleted.**

## Notices and SMS

Administrators can simulate a new bill notice, payment reminder, or disconnection notice.

Live SMS requires explicit confirmation and all three private environment settings.

- `TWILIO_ACCOUNT_SID`
  
- `TWILIO_AUTH_TOKEN`
  
- `TWILIO_PHONE_NUMBER`
  

Do not enable delivery until authorized. Use the recent notices list to review attempts. A provider acceptance does not confirm delivery. Check uncertain attempts with the provider before retrying to avoid duplicate messages.

## Project structure

<details> <summary><strong>View files and folders</strong></summary>

```text
it-101-water-billing/
├── billing/                       # Main Django app
│   ├── models.py                  # Database models
│   ├── views.py                   # Business logic
│   ├── urls.py                    # URL routing
│   ├── admin.py                   # Django admin config
│   ├── migrations/                # Database migrations
│   └── tests/                     # Django and optional browser tests
├── docs/                          # Testing, API and release guides
├── templates/                     # HTML templates
│   ├── base.html                  # Base layout
│   ├── dashboard.html             # Admin dashboard
│   ├── ongoing_bills.html         # Unpaid bills management
│   ├── bill_history.html          # Paid bills archive
│   ├── consumers.html             # Consumer management
│   ├── send_notifications.html    # Bulk notification form
│   └── ...
├── static/                        # Static files
│   ├── css/                       # Stylesheets
│   ├── js/                        # JavaScript files
│   └── images/                    # Logo & assets
├── water_billing_system/          # Django settings
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── manage.py                      # Django CLI
├── run_local.py                   # Local setup and application launcher
├── requirements.txt               # Python dependencies
└── README.md                      # Project documentation
```

</details>

## Web routes

<details> <summary><strong>View endpoints and HTTP methods</strong></summary>

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/dashboard/` | GET | Admin dashboard |
| `/bills/ongoing/` | GET | Unpaid bills list |
| `/bills/history/` | GET | Paid bills archive |
| `/consumers/` | GET | Consumer list |
| `/consumers/add/` | POST | Create consumer |
| `/consumers/edit/<id>/` | POST | Update consumer |
| `/consumers/delete/<id>/` | POST | Delete an unused consumer |
| `/bills/generate/` | POST | Create bill |
| `/bills/mark-paid/<id>/` | POST | Mark bill as paid |
| `/bills/print/` | POST/GET | Print bills |
| `/notifications/send/` | POST | Send bulk notifications |

</details>

## Additional documentation

- [API documentation](docs/api_documentation.md)
  
- [Testing and validation](docs/TESTING.md)
  
- [Release and recovery guide](docs/RELEASE.md)
  

## Group members and contributions

| Group member | Contribution |
| --- | --- |
| Daniel L. Macaraeg Jr. | Development |
| Peter John Q. Sarmiento | Development |
| Joel Daniel L. Navarra | Development |
| Raymond Jay B. Mondres | Documentation |

* * *

<p align="center"> <sub>This project was originally developed as part of a previous course and has been continued and refined for IT 101 - Human-Computer Interaction, with an emphasis on usability, accessibility, interface consistency, and overall user experience.</sub> </p>

<p align="center"><a href="#top">↑ Back to top</a></p>

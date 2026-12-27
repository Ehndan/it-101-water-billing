# Water billing API documentation

## Overview
The Barangay Mahayahay Water Billing System provides a comprehensive RESTful API for managing water billing operations, consumer accounts, meter readings, and notifications.

## Base URL
```
http://localhost:8000/api/
```

## Authentication
Use Django session authentication. Fetch `GET /login/` first and send the CSRF cookie and matching `X-CSRFToken` header on login and all subsequent writes. Refresh the header from the rotated cookie after login.

Staff and administrators may register consumers, generate bills and mark them paid. Only administrators may edit or remove consumers, write standalone readings, correct charges, see financial summaries or access notification endpoints. The public website accepts private printed codes at `POST /track-bill/` in the `code` field. Bill IDs alone never authorize access.

### Authentication Endpoints

#### Login
```
POST /api/auth/login/
```
**Request:**
```json
{
    "username": "your_username",
    "password": "<staff-password>"
}
```

**Response:**
```json
{
    "success": true,
    "message": "Logged in successfully",
    "user": {
        "id": 1,
        "username": "admin",
        "email": "admin@example.com",
        "first_name": "Admin",
        "last_name": "User",
        "user_type": "admin",
        "contact_number": "09XXXXXXXXX",
        "is_active": true,
        "is_staff": true,
        "date_joined": "2024-12-21T00:00:00Z"
    }
}
```

#### Account creation

Public registration at `POST /api/auth/register/` returns HTTP 403. A trusted superuser creates staff and administrator accounts in Django administration.

#### Logout
```
POST /api/auth/logout/
```

---

## Consumer Endpoints

### List All Consumers
```
GET /api/consumers/
```
**Query Parameters:**
- `search`: Search by first_name, last_name, meter_number, contact_number
- `page`: Page number (default: 1)
- `limit`: Results per page (default: 20)

**Response:**
```json
{
    "count": 50,
    "next": "http://localhost:8000/api/consumers/?page=2",
    "previous": null,
    "results": [
        {
            "consumer_id": 1,
            "first_name": "Juan",
            "middle_initial": "D",
            "last_name": "Dela Cruz",
            "full_name": "Juan D. Dela Cruz",
            "contact_number": "09XXXXXXXXX",
            "address": "123 Main St, Barangay",
            "meter_number": "MTR-001",
            "account_status": "active",
            "bills_count": 12,
            "unpaid_bills_count": 2,
            "created_at": "2024-12-21T00:00:00Z",
            "updated_at": "2024-12-21T00:00:00Z"
        }
    ]
}
```

### Get Consumer Details
```
GET /api/consumers/{consumer_id}/
```

### Create Consumer
```
POST /api/consumers/
```
**Request:**
```json
{
    "first_name": "Maria",
    "middle_initial": "S",
    "last_name": "Santos",
    "contact_number": "09XXXXXXXXX",
    "address": "456 Oak St, Barangay",
    "meter_number": "MTR-002",
    "account_status": "active"
}
```

### Update Consumer
```
PUT /api/consumers/{consumer_id}/
PATCH /api/consumers/{consumer_id}/
```

Deletion requires explicit confirmation. Include the target ID in a JSON field named `confirm` for a consumer or standalone reading DELETE. Issued bills and their readings are retained.

### Delete Consumer
```
DELETE /api/consumers/{consumer_id}/
```
*Admin only*

### Get Consumer's Bills
```
GET /api/consumers/{consumer_id}/bills/
```

The website uses this same endpoint for View Records. The response contains `consumer` and `bills` in descending billing-period order. An account with no history returns an empty array. Each bill includes `bill_id`, `consumer` (ID), `billing_period`, `amount`, `balance`, `status` and `meter_reading_data`. Display consumption from `meter_reading_data.consumption`. A missing reading is null and the usage is unknown.

### Get Consumer's Unpaid Bills
```
GET /api/consumers/{consumer_id}/unpaid_bills/
```

### Get Active Consumers
```
GET /api/consumers/active/
```

### Get Disconnected Consumers
```
GET /api/consumers/disconnected/
```

---

## Meter Reading Endpoints

### List All Meter Readings
```
GET /api/meter-readings/
```

### Get Meter Reading Details
```
GET /api/meter-readings/{reading_id}/
```

### Create Meter Reading
```
POST /api/meter-readings/
```
**Request:**
```json
{
    "consumer": 1,
    "reading_date": "2024-12-21",
    "previous_reading": 1050.5,
    "current_reading": 1065.3
}
```

### Update Meter Reading
```
PUT /api/meter-readings/{reading_id}/
PATCH /api/meter-readings/{reading_id}/
```

For a linked bill, only an administrator can correct the latest unpaid reading with a published rate. Send `current_reading` and a nonblank `reason` of up to 300 characters. The previous reading, account and period are fixed. The original tariff is used to update the bill and record the correction atomically. Paid, older and unverified historical readings are locked.

### Get Readings for Specific Consumer
```
GET /api/meter-readings/by_consumer/?consumer_id=1
```

### Get Latest Reading for Consumer
```
GET /api/meter-readings/latest/?consumer_id=1
```

---

## Bill Endpoints

### List All Bills
```
GET /api/bills/
```

### Get Bill Details
```
GET /api/bills/{bill_id}/
```

### Generate New Bill
```
POST /api/bills/generate/
```
**Request:**
```json
{
    "consumer": 1,
    "current_reading": 1065.3,
    "previous_reading": 1050.5,
    "billing_period": "2024-12",
    "due_date": "2025-01-10"
}
```

New bills require an active consumer and a published rate covering the billing month. A successful response includes `bill` and `created`. Bill data includes the recorded `amount`, outstanding `balance` and `tariff`. The tariff is null when the historical rate is unknown.

Authenticated clients can preview using `GET /bills/preview/` with `billing_period`, `previous_reading` and `current_reading`. Include the returned `tariff_id` in the generation request to detect a schedule change. A preview only prices the usage. Generation validates the account and reading history.

| HTTP status | Result |
| --- | --- |
| 201 | New bill and reading saved together, `created: true` |
| 200 | Same consumer, month, readings and due date. Original bill returned, `created: false` |
| 400 | Invalid input or ineligible consumer |
| 409 | `reading_changed` requires a fresh reading or history review. For `bill_conflict`, review the existing bill for that month |
| 409 | For `tariff_changed`, review a fresh preview. For `tariff_missing`, obtain an approved schedule |
| 503 | `billing_busy`. Retry shortly with the same details |

### Mark Bill as Paid
```
POST /api/bills/{bill_id}/mark_paid/
```

Staff and admins may submit `amount` as a decimal string and `payment_date` as YYYY-MM-DD. The amount must equal the full positive bill amount. Dates range from the first day of the billing month through today in Manila. For compatibility, omitting a field on first submission defaults to the full amount or today. The session user is the collector. Send both fields explicitly to confirm the displayed balance and date.

Success returns `created` and `bill.receipt`, including receipt ID, amount, payment date, collector, original date, recording user, timestamp and revision. A matching retry returns the existing receipt with `created` false. A conflicting confirmation or legacy paid flag without a receipt returns HTTP 409. If billing is unavailable, check bill history before retrying.

### Correct a payment

```
POST /api/bills/{bill_id}/correct_payment/
```

Administrators supply the latest `revision`, a nonblank `reason` of up to 300 characters and a changed `payment_date` or `collector` user ID. The response contains the updated `receipt`. A stale revision returns HTTP 409. Review the original and all changes under Bill History in the website.

### Get Unpaid Bills
```
GET /api/bills/unpaid/
```

### Get Paid Bills
```
GET /api/bills/paid/
```

### Get Bills by Period
```
GET /api/bills/by_period/?period=2024-12
```

### Get Overdue Bills
```
GET /api/bills/overdue/
```

### Issued bill protections

Direct bill creation, replacement, patching and deletion are disabled. Use generation, reading correction and payment endpoints. Consumers with bills must be retained.

---

## Notification Endpoints

### List All Notifications
```
GET /api/notifications/
```

### Get Notification Details
```
GET /api/notifications/{notification_id}/
```

### Send Bulk Notifications
```
POST /api/notifications/send_bulk/
```
Only administrators can process notices. Both interfaces default to simulation, even with SMS configured.

```json
{
    "billing_period": "2026-11",
    "notification_type": "reminder",
    "mode": "simulate"
}
```

Types are `bill`, `reminder` and `disconnection`. Only unpaid bills in the month are considered. Missing or invalid Philippine mobile numbers are skipped. A disconnection notice requires a due date before today in Manila. Live sending requires `mode` set to `sms`, `confirm` set to true and the configured provider. Local 11-digit numbers starting with 09 are converted to +63 format.

HTTP 200 returns the mode, total unpaid bills, message, success indicator and a counts object. The counts add up to the total. Example counts for a simulation with a missing number follow.

```json
{"simulated": 3, "accepted": 0, "delivered": 0, "failed": 0, "unknown": 0, "skipped": 1}
```

Success indicates a nonempty batch with no skipped, failed or uncertain results. Only `delivered` counts toward `sent_count`. A queued or sent provider response counts as `accepted`. Timeouts count as `unknown`. This release records the immediate response only. Check the provider before retrying uncertain attempts. Notification records include `initiated_by` and `outcome`. An interrupted attempt may remain `attempting`. For `legacy` rows the original boolean is preserved and delivery is unverified.

### Get Notifications for Specific Bill
```
GET /api/notifications/by_bill/?bill_id=1
```

---

## Dashboard Endpoint

### Get Dashboard Statistics
```
GET /api/dashboard/
```

**Response:**
```json
{
    "success": true,
    "total_consumers": 500,
    "active_bills": 145,
    "connected_meters": 480,
    "total_collections": 125450.50,
    "unknown_paid_count": 0,
    "unknown_paid_amount": 0,
    "monthly_collections": [
        {
            "month": "Oct 2024",
            "total": 40250.75
        },
        {
            "month": "Nov 2024",
            "total": 42800.25
        },
        {
            "month": "Dec 2024",
            "total": 42399.50
        }
    ]
}
```

---

## Error Responses

### Standard Error Format
```json
{
    "success": false,
    "error": "Error message describing what went wrong",
    "status_code": 400
}
```

### Common HTTP Status Codes
- `200 OK`: Request succeeded
- `201 Created`: Resource created successfully
- `400 Bad Request`: Invalid request data
- `401 Unauthorized`: Authentication required
- `403 Forbidden`: Permission denied
- `404 Not Found`: Resource not found
- `500 Internal Server Error`: Server error

---

## Pagination

List endpoints support pagination with the following parameters:
- `page`: Page number (default: 1)
- `limit`: Results per page (default: 20)

**Response includes:**
- `count`: Total number of results
- `next`: URL to next page
- `previous`: URL to previous page
- `results`: Array of results

---

## Filtering & Searching

### Search
Use the `search` parameter to filter by multiple fields:
```
GET /api/consumers/?search=juan
```

### Ordering
Use the `ordering` parameter to sort results:
```
GET /api/bills/?ordering=-billing_period
```

Use `-` prefix for descending order.

---

## Rate Limiting
Currently no rate limiting is applied. This may be added in future versions.

---

## API Version
Current Version: 1.0.0

## Support
For issues or questions, please contact the development team.

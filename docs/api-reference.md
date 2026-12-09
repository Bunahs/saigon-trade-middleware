# API Reference

## 1. Base URLs

Local development: `http://localhost:8080`.

Production must use the approved HTTPS domain. Do not expose the local development URL publicly.

## 2. `GET /health`

Liveness check. No authentication required.

Example response `200`:

```json
{
  "status": "ok",
  "service": "saigon-trade-middleware"
}
```

## 3. `GET /ready`

Checks PostgreSQL with `SELECT 1`. No authentication required.

Example response `200`:

```json
{
  "status": "ready",
  "service": "saigon-trade-middleware",
  "database": "connected"
}
```

Database unavailable: `503` with a `not_ready` detail. This route does not probe Odoo, HubSpot or Google Sheets.

## 4. `GET /api/v1/auth/check`

Verifies a Website/App client API key.

Required header:

```http
X-API-Key: {{apiKey}}
```

Example response `200`:

```json
{
  "status": "ok",
  "authenticated": true,
  "service": "saigon-trade-middleware"
}
```

Missing or invalid key: `401`. If API authentication secret configuration is unavailable: `503`.

## 5. `POST /api/v1/deals`

Creates or recovers an Odoo Contact and CRM Opportunity.

Required headers:

```http
Content-Type: application/json
X-API-Key: {{apiKey}}
Idempotency-Key: {{idempotencyKey}}
```

Request model rejects unknown fields (`extra=forbid`) and strips surrounding whitespace from strings.

Example request:

```json
{
  "deal_name": "Website Inquiry - December",
  "firstname": "Test",
  "lastname": "Customer",
  "email": "test@example.com",
  "phone": "+84981234567",
  "source": "Facebook",
  "event": "December Campaign",
  "note": "Synthetic integration test"
}
```

Field rules:

| Field | Required | Validation |
|---|---|---|
| `deal_name` | Yes | 2–255 characters |
| `firstname` | Yes | 1–100 characters |
| `lastname` | Yes | 1–100 characters |
| `email` | One of email/phone | Valid email address |
| `phone` | One of email/phone | Optional `+`, 7–15 digits after normalization |
| `source` | No | Up to 100 characters; must resolve to one Odoo UTM source if supplied |
| `event` | No | Up to 255 characters |
| `note` | No | Up to 10,000 characters |

Empty strings for optional text fields are normalized to null. At least one of email or phone is mandatory.

Example response for a newly created request (`201`):

```json
{
  "status": "created",
  "request_id": "<request-uuid>",
  "contact_id": 123,
  "deal_id": 456,
  "idempotent_replay": false
}
```

A replay/recovery may return `200` with `idempotent_replay: true`.

Relevant status codes:

| HTTP | Meaning |
|---:|---|
| 200 | Previously completed request recovered |
| 201 | New Contact/Opportunity created |
| 401 | API key missing or invalid |
| 409 | Same idempotency key reused with a different body |
| 422 | Request validation error |
| 502 | Odoo integration or business operation failed |
| 503 | Request storage/authentication infrastructure unavailable |

Use the same idempotency key for a retry of the same logical operation. Use a new key for a new logical operation. Do not reuse a key with a changed payload.

## 6. `POST /hubspot/webhook`

Receives HubSpot webhook event arrays. It is authenticated using HubSpot Signature V3, not the Website/App API key.

Required headers:

```http
Content-Type: application/json
X-HubSpot-Signature-v3: <signature>
X-HubSpot-Request-Timestamp: <unix-time-milliseconds>
```

The signature input uses the configured `HUBSPOT_WEBHOOK_PUBLIC_URL`, HTTP method, request body and timestamp according to the implementation. The URL configured in HubSpot and `HUBSPOT_WEBHOOK_PUBLIC_URL` must match the public URL used for signature verification.

Example event shape (synthetic values):

```json
[
  {
    "eventId": 123456789,
    "subscriptionId": 999999,
    "portalId": 999999,
    "appId": 999999,
    "occurredAt": 1796724000000,
    "subscriptionType": "contact.creation",
    "attemptNumber": 0,
    "objectId": 1234567890,
    "changeFlag": "CREATED",
    "changeSource": "CRM_UI",
    "sourceId": "synthetic-test"
  }
]
```

Current validation includes:

- JSON content type.
- Maximum request body size 1,000,000 bytes.
- Non-empty event array with a maximum of 1,000 events.
- `portalId` and `eventId` required.
- `subscriptionType`, if supplied, must be a string up to 120 characters.
- Signature V3 verification and timestamp freshness.

Example response `202`:

```json
{
  "status": "accepted",
  "received_events": 1,
  "inserted_events": 1,
  "duplicate_events": 0
}
```

A repeated event returns `202` and increments `duplicate_events` rather than inserting the same provider/event key again.

Relevant status codes:

| HTTP | Meaning |
|---:|---|
| 202 | Events persisted or recognized as duplicates |
| 400 | Invalid JSON or event structure |
| 401 | Invalid/missing Signature V3 |
| 413 | Request too large or too many events |
| 415 | Unsupported content type |
| 503 | Signature configuration or event storage unavailable |

The webhook endpoint acknowledges persistence, not completion of downstream processing. Check Worker logs and PostgreSQL event status for processing outcomes.

## 7. Postman usage

Import the collection and local environment from `postman/`. Fill in `apiKey`, `idempotencyKey`, `hubspotWebhookClientSecret`, `hubspotWebhookPublicUrl`, `hubspotPortalId` and `hubspotContactId` locally. Do not export or share an environment containing real secrets.

The webhook request uses a Postman pre-request script to calculate Signature V3. For a real HubSpot webhook subscription, configure the actual public HTTPS callback and required event subscriptions in HubSpot; Postman is only a testing client.

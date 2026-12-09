# Architecture

## 1. Context

Saigon Trade Middleware is an integration boundary between Website/App clients, HubSpot, Odoo 19 and Google Sheets. API requests and webhook ingestion are separated from asynchronous webhook processing.

## 2. Logical architecture

```mermaid
flowchart TD
    WA[Website / App] --> API[FastAPI API]
    HS[HubSpot] --> WH[Webhook Receiver]
    WH --> SIG[Signature V3 + Validation]
    SIG --> PG[(PostgreSQL)]
    API --> AUTH[API Key + Request Validation]
    AUTH --> IDEM[API Idempotency]
    IDEM --> ODOO[Odoo JSON-2]
    PG --> WORKER[Background Worker]
    WORKER --> HSC[HubSpot Contacts API]
    HSC --> ODOO2[Odoo Contact Upsert]
    ODOO2 --> GS[Google Sheets API]
    WORKER --> LOGS[Webhook Logs worksheet]
```

## 3. Runtime components

### API container

- Serves FastAPI routes.
- Validates Website/App API keys.
- Validates Deal payloads and idempotency keys.
- Verifies HubSpot webhook Signature V3.
- Persists accepted webhook events before acknowledging them.

### PostgreSQL

- `api_requests` stores Website/App request idempotency and outcomes.
- `webhook_events` stores HubSpot event payloads, deduplication identifiers, attempt counts, next retry time and lease ownership.
- Unique constraints prevent duplicate request/event insertion.

### Worker container

- Polls the database for eligible HubSpot events.
- Claims events with `FOR UPDATE SKIP LOCKED` inside a short transaction.
- Sets `processing`, increments the attempt count and assigns `locked_at` and `locked_by`.
- Fetches the latest Contact state from HubSpot rather than relying on a single property-change value in the webhook.
- Upserts the Contact in Odoo and Google Sheets.
- Marks the event `success`, `retry` or `failed` only when the Worker owns the lease.

### External integrations

- HubSpot API: retrieves Contact properties by `objectId`.
- Odoo JSON-2: `res.partner.middleware_upsert_hubspot_contact` and `crm.lead.middleware_create_deal`.
- Google Sheets API v4: upsert Contacts and webhook processing logs.

## 4. Sequence: Website/App Deal

```mermaid
sequenceDiagram
    participant Client as Website / App
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Odoo as Odoo 19
    Client->>API: POST /api/v1/deals + API key + idempotency key
    API->>API: Validate payload and calculate hash
    API->>DB: Insert/recover api_requests record
    API->>Odoo: middleware_create_deal
    Odoo->>Odoo: Match/create Contact and create Opportunity
    Odoo-->>API: Contact ID + Deal ID
    API->>DB: Store successful response
    API-->>Client: 201 or replay response 200
```

## 5. Sequence: HubSpot Contact webhook

```mermaid
sequenceDiagram
    participant HS as HubSpot
    participant API as FastAPI
    participant DB as PostgreSQL
    participant W as Worker
    participant H as HubSpot Contacts API
    participant O as Odoo 19
    participant G as Google Sheets
    HS->>API: Signed webhook event array
    API->>API: Verify Signature V3 and validate event
    API->>DB: Insert with provider/event unique key
    API-->>HS: 202 Accepted
    W->>DB: Claim eligible event (lease)
    W->>G: Upsert Webhook Logs row
    W->>H: Fetch latest Contact by objectId
    H-->>W: Contact properties
    W->>O: middleware_upsert_hubspot_contact
    O-->>W: Odoo Contact ID/status
    W->>G: Upsert Contacts row
    W->>DB: Mark success
```

## 6. Idempotency and duplicate prevention

- Webhook event uniqueness: `(provider, dedupe_key)`, with HubSpot dedupe key constructed from `portalId:eventId`.
- Website/App request uniqueness: `(source, idempotency_key)` with a canonical payload hash.
- Odoo Contact identity: unique `res.partner.hubspot_contact_id`.
- Google Sheets Contacts key: HubSpot Contact ID in column A.
- Google Sheets Webhook Logs key: Portal ID plus Event ID.

These controls reduce duplicate creation on retries. Google Sheets is not a transactional database; a process interruption between an append and a subsequent database status update must be handled by the upsert/lookup strategy and verified operationally.

## 7. Retry and lease behavior

Eligible states are `received`, due `retry`, and stale `processing` events whose lease has expired. A claimed event is set to `processing`; the attempt count is incremented. Transient failures are scheduled using capped exponential backoff. Permanent errors or exhausted attempts become `failed`.

The current default values are:

| Setting | Default |
|---|---:|
| Poll interval | 2 seconds |
| Batch size | 1 |
| Maximum attempts | 5 |
| Lease duration | 300 seconds |
| Base retry delay | 30 seconds |
| Maximum retry delay | 1800 seconds |

Ensure a long-running external API operation cannot outlive the lease without appropriate timeout/lease coordination. The current deployment should start with one Worker instance.

## 8. Readiness and failure domains

- `/health` is an API liveness endpoint.
- `/ready` verifies PostgreSQL connectivity; it does not test HubSpot, Odoo or Google Sheets.
- API and Worker are separate containers. API can accept and persist an event while an external integration is unavailable; the Worker retries transient failures.
- PostgreSQL is a critical dependency for both API and Worker.

## 9. Current scope and known boundaries

- Current Worker processor supports `contact.creation` and `contact.propertyChange`.
- Other subscription types are logged and become permanent failures in the current implementation.
- The current HubSpot-to-Odoo mapping includes name, email, phone, mobile, company name, website, job function and the configured properties in the service. Custom HubSpot `event` and `event_location` properties were not present in the inspected HubSpot portal at the time of integration testing.
- Google Sheets contains operational projection/log data, not the source of truth.
- Multi-Worker scale-out, production observability, alerting, and operational replay tooling require further validation before production scale.

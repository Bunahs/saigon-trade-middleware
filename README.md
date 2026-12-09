# Saigon Trade Middleware

Central integration service for Website/App, HubSpot, Odoo 19 and Google Sheets.

> **Delivery status:** Local Docker-based end-to-end integration and recovery tests were completed successfully. Deployment to the Saigon Trade production server, public HTTPS webhook registration, production secrets, monitoring and operational acceptance remain separate tasks. Do not interpret local test success as production deployment approval.

## 1. Capabilities

- FastAPI endpoints for Website/App clients.
- HubSpot webhook receiver with Signature V3 verification.
- PostgreSQL storage for API idempotency and webhook event processing.
- Background Worker with event claiming, leases, retries and failure states.
- HubSpot Contacts API integration.
- Odoo 19 JSON-2 integration for Contact upsert and CRM Opportunity creation.
- Google Sheets API v4 integration for Contact upsert and webhook logs.
- Docker Compose runtime with separate API, Worker and PostgreSQL services.

## 2. Architecture

See [docs/architecture.md](docs/architecture.md) for component boundaries, event flow and retry behavior.

## 3. API overview

Local base URL: `http://localhost:8080`

| Method | Endpoint | Purpose | Authentication |
|---|---|---|---|
| GET | `/health` | API liveness | None |
| GET | `/ready` | API and PostgreSQL readiness | None |
| GET | `/api/v1/auth/check` | Validate Website/App API key | `X-API-Key` |
| POST | `/api/v1/deals` | Create/recover Odoo Contact and CRM Opportunity | `X-API-Key`, `Idempotency-Key` |
| POST | `/hubspot/webhook` | Receive signed HubSpot webhook events | HubSpot Signature V3 |

Full request/response examples and status codes: [docs/api-reference.md](docs/api-reference.md).

Swagger UI in local development: `http://localhost:8080/docs`.

## 4. Services

| Compose service | Container | Responsibility |
|---|---|---|
| `api` | `saigon-trade-middleware-api` | FastAPI routes and request handling |
| `worker` | `saigon-trade-middleware-worker` | Processes persisted HubSpot events |
| `db` | `saigon-trade-middleware-db` | PostgreSQL 16 database |

The Worker uses a separate process and shares PostgreSQL with the API. The current recommended deployment is one Worker instance with batch size 1.

## 5. Prerequisites

- Docker Desktop or Docker Engine with Docker Compose.
- Odoo 19 with the required custom addons installed.
- HubSpot private app/API access with Contacts read permissions.
- HubSpot webhook client secret and a configured webhook subscription.
- Google Sheets API enabled.
- Google Service Account with access to the target spreadsheet.

The API image uses Python 3.12. Dependencies are listed in `requirements.txt`.

## 6. Configuration and secrets

1. Copy `.env.example` to `.env` and fill in environment-specific values.
2. Create `.secrets/` and place the required secret files there.
3. Never commit `.env`, `.secrets/`, credential JSON files or database backups.

Required secret files:

| File | Purpose |
|---|---|
| `.secrets/odoo_api_key` | Odoo JSON-2 API key |
| `.secrets/middleware_client_api_key` | API key issued to Website/App clients |
| `.secrets/hubspot_access_token` | HubSpot API access token |
| `.secrets/hubspot_client_secret` | HubSpot webhook signature secret |
| `.secrets/google_service_account.json` | Google Service Account credentials |

Relevant non-secret variables:

| Variable | Purpose |
|---|---|
| `APP_ENV` | Application environment label |
| `LOG_LEVEL` | Logging level |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Middleware PostgreSQL configuration |
| `ODOO_URL`, `ODOO_DB`, `ODOO_TIMEOUT_SECONDS` | Odoo JSON-2 connection |
| `HUBSPOT_API_VERSION` | HubSpot CRM API version |
| `HUBSPOT_WEBHOOK_PUBLIC_URL` | Exact public HTTPS URL used for Signature V3 verification |
| `GOOGLE_SHEET_ID` | Target spreadsheet ID |
| `WORKER_ID` | Worker lease identity |
| `WORKER_POLL_INTERVAL_SECONDS` | Queue polling interval |
| `WORKER_BATCH_SIZE` | Number of events claimed per batch |
| `WORKER_MAX_ATTEMPTS` | Maximum processing attempts |
| `WORKER_LEASE_SECONDS` | Lease expiry interval |

For local Docker access to Odoo on the Windows host, the configured URL used in this project was `http://host.docker.internal:8070`. Production must use the actual secured Odoo URL.

### PostgreSQL password and persistent volumes

`POSTGRES_PASSWORD` is applied automatically when the PostgreSQL data directory is initialized for the first time. Changing the variable later does **not** automatically change the password of an existing PostgreSQL role. When rotating credentials, update the database role and the API/Worker configuration in a controlled maintenance window. Do not remove the PostgreSQL volume to fix authentication issues.

## 7. Odoo prerequisites

The target Odoo database requires these modules:

- `crm`
- `crm_contact_fields`
- `crm_event_fields`
- `crm_middleware_idempotency`

The middleware addon exposes:

- `crm.lead.middleware_create_deal`
- `res.partner.middleware_upsert_hubspot_contact`
- `res.partner.hubspot_contact_id`

The custom `hubspot_contact_id` field has a unique constraint. The Odoo API user must have the model permissions needed to read, create and write the relevant Contacts and CRM records.

## 8. Local startup

Run commands from the repository root.

```powershell
Copy-Item .env.example .env
# Edit .env and create the secret files described above.

docker compose --env-file .env config --services
docker compose --env-file .env build api worker
docker compose --env-file .env run --rm api alembic upgrade head
docker compose --env-file .env up -d api worker
```

Check runtime state:

```powershell
docker compose --env-file .env ps
docker compose --env-file .env logs --tail 100 api
docker compose --env-file .env logs --tail 100 worker
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/ready
```

`/ready` currently checks PostgreSQL connectivity. It does not guarantee that Odoo, HubSpot or Google Sheets are reachable.

## 9. Worker behavior

The Worker claims eligible events from PostgreSQL using row-level locking with `FOR UPDATE SKIP LOCKED`, assigns a lease and processes events sequentially. Event states:

| State | Meaning |
|---|---|
| `received` | Persisted and awaiting processing |
| `processing` | Claimed by a Worker |
| `retry` | Temporary failure; scheduled for another attempt |
| `success` | Processing completed |
| `failed` | Permanent error or retry limit reached |

Current defaults are poll interval 2 seconds, batch size 1, maximum 5 attempts, lease duration 300 seconds, base retry delay 30 seconds and capped exponential backoff of up to 1800 seconds. Confirm actual `.env` values before deployment.

Only one Worker instance is recommended initially. Before scaling horizontally, verify unique `WORKER_ID` values, lease ownership behavior, concurrent Sheets writes and recovery from long-running tasks.

## 10. Google Sheets contract

The integration expects these exact worksheet headers:

**Contacts:** `Contact ID`, `First Name`, `Last Name`, `Email`, `Phone`, `Company`, `Lifecycle Stage`, `Last Modified`.

**Webhook Logs:** `Event ID`, `Object ID`, `Subscription Type`, `Property Name`, `Property Value`, `Occurred At`, `Portal ID`, `Attempt Number`.

Contacts are matched by HubSpot Contact ID. Webhook logs are matched by the event and portal identifiers. The current implementation masks email and phone values when the webhook property name identifies those fields. Review the logging/privacy policy for other property types before production use.

## 11. Testing

Useful scripts under `scripts/` include:

```powershell
python -m py_compile .\app\workers\main.py

docker compose --env-file .env run --rm api python -m scripts.check_odoo_connection
docker compose --env-file .env run --rm api python -m scripts.check_hubspot_client
docker compose --env-file .env run --rm api python -m scripts.test_odoo_create_deal
docker compose --env-file .env run --rm api python -m scripts.test_odoo_hubspot_upsert
docker compose --env-file .env run --rm api python -m scripts.test_hubspot_contact_sync
docker compose --env-file .env run --rm api python -m scripts.test_google_sheets_client
docker compose --env-file .env run --rm api python -m scripts.test_webhook_processor
docker compose --env-file .env run --rm api python -m scripts.verify_e2e_sync
```

Some scripts create synthetic records or write to the real Google spreadsheet before cleaning up. Read a script before running it against a production environment. Do not run synthetic acceptance scripts against production data without an approved test plan.

## 12. Postman

Import:

- `postman/Saigon-Trade-Middleware.postman_collection.json`
- `postman/Saigon-Trade-Middleware.Local.postman_environment.json`

Fill in the API key and other local variables in Postman. The collection includes a Signature V3 pre-request script for the webhook request; `hubspotWebhookPublicUrl` must exactly match `HUBSPOT_WEBHOOK_PUBLIC_URL` configured in the API container. See [docs/api-reference.md](docs/api-reference.md).

## 13. Operations and production

See:

- [docs/operations-runbook.md](docs/operations-runbook.md)
- [docs/deployment.md](docs/deployment.md)
- [docs/security.md](docs/security.md)
- [deploy/production-checklist.md](deploy/production-checklist.md)

Production requirements include a Linux host, HTTPS ingress/reverse proxy, public DNS, secure secret provisioning, actual HubSpot webhook registration, tested backups and monitoring. Local E2E success alone is not production acceptance.

## 14. Data protection

- Keep API keys and tokens in Docker Secrets, not source code or Postman collection files.
- Do not expose PostgreSQL publicly.
- Treat webhook payloads and database backups as potentially containing personal data.
- Restrict access to logs and spreadsheets.
- Back up PostgreSQL before schema or addon upgrades.
- Never run `docker compose down -v` as a routine troubleshooting step; it removes named volumes.

---

**Project:** Saigon Trade Middleware  
**Framework:** FastAPI  
**Database:** PostgreSQL 16  
**CRM:** Odoo 19  
**Webhook provider:** HubSpot  
**Spreadsheet:** Google Sheets API v4  
**Runtime:** Docker Compose

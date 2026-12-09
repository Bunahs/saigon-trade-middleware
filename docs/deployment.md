# Deployment Guide

> This is a deployment procedure/checklist, not evidence that production deployment has already occurred. Validate it against the target Saigon Trade server, network topology, security requirements and Odoo endpoint before execution.

## 1. Target topology

Recommended initial topology:

- Linux host running Docker Engine and Docker Compose.
- `api` container behind an HTTPS reverse proxy.
- One `worker` container on the internal Docker network.
- `db` container on an internal network with a persistent volume.
- Odoo reachable over a secured network path using JSON-2.
- HubSpot calling the public HTTPS webhook endpoint.
- Google Sheets reachable over outbound HTTPS.

Do not publish PostgreSQL port 5432 to the public internet. Only the reverse proxy should expose the API publicly.

## 2. Pre-deployment prerequisites

1. Confirm server ownership, OS support, firewall policy and maintenance window.
2. Confirm a DNS name and TLS certificate for the middleware API.
3. Confirm the production Odoo URL, database name and API user permissions.
4. Install/upgrade the custom Odoo addons in the target Odoo database after taking an Odoo database backup.
5. Confirm HubSpot private app scopes and the exact webhook subscription types.
6. Confirm Google Sheets API is enabled and the Service Account has edit access to the target spreadsheet.
7. Decide log retention, database backup retention, monitoring and incident ownership.

## 3. Configure environment and secrets

- Create `.env` on the host from `.env.example` and set production values.
- Provision secret files through the approved secret-management process.
- Do not copy local development secrets or local API keys into production.
- Set `ODOO_URL` to the actual production Odoo HTTPS/internal URL.
- Set `ODOO_DB` to the production Odoo database.
- Set `HUBSPOT_WEBHOOK_PUBLIC_URL` to the exact public HTTPS callback URL, including path `/hubspot/webhook`.
- Set `GOOGLE_SHEET_ID` to the approved production spreadsheet.
- Use a unique strong API key for each trusted client or an agreed key rotation process.
- Use unique production PostgreSQL credentials and keep the role password synchronized with the application environment.

Required Docker Secret filenames are documented in the root README.

## 4. Network and HTTPS

1. Configure DNS to resolve the public middleware hostname to the approved ingress.
2. Configure TLS at the reverse proxy/load balancer.
3. Forward only the required API path/traffic to the FastAPI container on the private Docker network.
4. Preserve request method, body and required HubSpot signature headers.
5. Ensure the signature verification URL equals `HUBSPOT_WEBHOOK_PUBLIC_URL` exactly.
6. Configure request body limits consistent with the application limit (1 MB).
7. Do not expose Docker daemon, PostgreSQL or internal Odoo administration ports publicly.

The exact reverse proxy configuration depends on the Saigon Trade server's chosen proxy and network topology; it must be reviewed separately rather than copied from a generic example.

## 5. Database and startup

1. Take and verify a PostgreSQL backup.
2. Provision PostgreSQL storage with persistent backups and restricted access.
3. Run Compose configuration validation:

```bash
docker compose --env-file .env config --services
```

4. Build images from the reviewed commit/tag:

```bash
docker compose --env-file .env build api worker
```

5. Apply Alembic migrations as a controlled deployment step:

```bash
docker compose --env-file .env run --rm api alembic upgrade head
```

6. Start API and one Worker:

```bash
docker compose --env-file .env up -d api worker
```

7. Verify containers, logs, `/health`, `/ready` and Worker initialization.

## 6. Register HubSpot webhook

1. Configure the production callback URL in the HubSpot app/webhook subscription.
2. Configure the same public URL in `HUBSPOT_WEBHOOK_PUBLIC_URL`.
3. Provision the corresponding webhook client secret as a Docker Secret.
4. Subscribe only to supported Contact event types initially: `contact.creation` and `contact.propertyChange`.
5. Verify one test event and confirm signature verification, PostgreSQL persistence, Worker processing, Odoo upsert and Sheets update.
6. Confirm HubSpot retry behavior and alerting ownership.

## 7. Production acceptance

- [ ] API liveness and readiness checks pass.
- [ ] API key authentication passes and rejects invalid keys.
- [ ] Deal creation and idempotent replay pass against production-safe test data.
- [ ] Invalid webhook signature is rejected.
- [ ] Valid webhook is persisted once despite duplicate delivery.
- [ ] Worker processes supported Contact events.
- [ ] Odoo Contact is linked by HubSpot Contact ID.
- [ ] Google Sheets Contact row is upserted once.
- [ ] Webhook Log is written and retry attempt is updated.
- [ ] Temporary Odoo/HubSpot/Google failures follow the agreed retry policy.
- [ ] Backup and restore procedure is tested.
- [ ] Monitoring, log retention, alert routing and incident ownership are documented.

## 8. Rollback

- Stop or scale down the Worker first if event processing must be paused.
- Preserve PostgreSQL volume and current event rows.
- Roll application images back to the last approved version if needed.
- Database migrations may require a separately tested rollback or restore plan. Do not assume application image rollback reverses schema changes.
- Restore from backup only under an approved incident/change procedure.

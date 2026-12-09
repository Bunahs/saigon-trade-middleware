# Production Deployment Checklist

## Ownership and infrastructure

- [ ] Production owner and operational support owner identified.
- [ ] Linux host provisioned and patched.
- [ ] Docker Engine and Compose installed and version recorded.
- [ ] DNS and TLS certificate configured.
- [ ] Firewall and ingress rules approved.
- [ ] PostgreSQL storage, backup and restore procedures verified.

## Configuration and secrets

- [ ] Production `.env` created from `.env.example`.
- [ ] Development credentials replaced with production credentials.
- [ ] All five Docker Secret files provisioned securely.
- [ ] `.env` and `.secrets/` excluded from source control and image build context.
- [ ] `ODOO_URL` and `ODOO_DB` point to the approved production database.
- [ ] HubSpot API version/scopes and webhook client secret confirmed.
- [ ] Public HTTPS `HUBSPOT_WEBHOOK_PUBLIC_URL` matches HubSpot callback URL.
- [ ] Google Service Account can edit the approved spreadsheet.

## Odoo

- [ ] Backup of target Odoo database created and verified.
- [ ] Required custom addons installed/upgraded.
- [ ] `hubspot_contact_id` unique constraint verified.
- [ ] Integration user has least-privilege read/create/write permissions.
- [ ] JSON-2 connectivity test passes.

## Middleware deployment

- [ ] Reviewed source commit/tag selected.
- [ ] Compose configuration validates.
- [ ] PostgreSQL backup completed and verified.
- [ ] Alembic migrations applied under change control.
- [ ] API and one Worker started.
- [ ] `/health` and `/ready` return expected responses.
- [ ] Worker initializes all integrations.
- [ ] PostgreSQL is not publicly exposed.

## Acceptance tests

- [ ] Valid API key accepted; invalid key rejected.
- [ ] Deal creation and same-key replay verified.
- [ ] Reusing idempotency key with a different body returns conflict.
- [ ] Invalid HubSpot Signature V3 rejected.
- [ ] Valid webhook accepted and persisted once.
- [ ] Duplicate webhook is deduplicated.
- [ ] Supported Contact event creates/updates Odoo Contact.
- [ ] Google Sheets Contacts row upserted once.
- [ ] Webhook Logs row created and attempt count updated on retry.
- [ ] Temporary dependency outage and recovery verified.
- [ ] Permanent unsupported event becomes failed without retry.
- [ ] No test Contact or PII is left unintentionally in production.

## Operations

- [ ] Log collection and retention configured.
- [ ] Alerts for failed events, retry backlog and service health configured.
- [ ] Backup schedule and restore runbook approved.
- [ ] Secret rotation process documented.
- [ ] Operator procedure for failed event investigation/replay documented.
- [ ] Change rollback plan approved.
- [ ] Production owner signs off acceptance evidence.

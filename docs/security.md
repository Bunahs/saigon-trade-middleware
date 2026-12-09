# Security Notes and Review Checklist

## Implemented controls observed in the local project

- Website/App API key is read from a Docker Secret file and compared with constant-time comparison.
- Deal endpoint requires an idempotency key and calculates a canonical payload hash.
- HubSpot webhook Signature V3 is verified before JSON processing and persistence.
- Webhook body size and event-array size are limited.
- PostgreSQL unique constraints protect API request and webhook event deduplication.
- Odoo HubSpot Contact ID has a unique constraint.
- API/Worker credentials are mounted from Docker Secrets.
- `.gitignore` and `.dockerignore` exclude `.env` and `.secrets/`.

## Required production review

1. Rotate all development credentials before production.
2. Keep Postman environment secrets local; never commit populated environments.
3. Restrict access to PostgreSQL, Docker socket, host filesystem, logs and backups.
4. Enforce HTTPS on the public API endpoint.
5. Define rate limits and ingress controls for Website/App and webhook endpoints.
6. Review PII retention in PostgreSQL webhook JSONB payloads and Google Sheets.
7. Current Sheets code masks email and phone when the webhook's `propertyName` identifies those fields. Review arbitrary `propertyValue` handling for all subscribed properties; consider an allowlist or omitting property values from logs.
8. Confirm exception/log output cannot expose access tokens, Authorization headers or full Contact payloads.
9. Define secret rotation for HubSpot, Odoo, Google Service Account and client API keys.
10. Define database backup encryption, retention and restore tests.
11. Keep production Swagger/OpenAPI exposure consistent with the organization's security policy; disable or restrict it if required.
12. Validate Odoo permissions using a least-privilege integration user.
13. Confirm database credential changes update the PostgreSQL role as well as `.env`; changing `POSTGRES_PASSWORD` alone does not alter an initialized data volume.

## Known limits to address before production scale

- `/ready` checks PostgreSQL only, not external integrations.
- The current Worker implementation is designed for one Worker instance initially; horizontal scale requires more concurrency and lease tests.
- Google Sheets is not transactional with PostgreSQL. Test append/update behavior around process interruption and simultaneous writes.
- An operator replay/dead-letter management workflow should be documented and access-controlled before production operations.

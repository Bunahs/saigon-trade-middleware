# Operations Runbook

## 1. Service status

```powershell
docker compose --env-file .env ps
```

Expected services: `api`, `worker`, `db`.

## 2. Health and readiness

```powershell
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/ready
```

`/health` checks API liveness. `/ready` checks PostgreSQL only.

## 3. Logs

```powershell
docker compose --env-file .env logs --tail 100 api
docker compose --env-file .env logs --tail 100 worker
docker compose --env-file .env logs --tail 100 db
```

Avoid logging API keys, access tokens, full webhook payloads or Contact property values. Restrict access to Docker logs.

## 4. Queue inspection

```sql
SELECT status, COUNT(*) AS event_count
FROM webhook_events
GROUP BY status
ORDER BY status;
```

Inspect an individual event using its exact provider and deduplication key. Do not paste raw event payloads into tickets or chat; they may contain personal data.

## 5. Common incidents

### API `/ready` returns 503

1. Check Compose status and database health.
2. Execute a connection check from the API container using the application's SQLAlchemy engine.
3. Confirm `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` and the database role credentials are synchronized.
4. Remember that changing `POSTGRES_PASSWORD` in `.env` does not rotate an existing database role password automatically.
5. Do not delete the PostgreSQL volume.

### Worker event becomes `retry`

1. Inspect `last_error`, `attempt_count` and `next_attempt_at`.
2. Check HubSpot, Odoo and Google Sheets reachability from the Worker container.
3. Restore the failed dependency.
4. Allow the Worker to process the event when it becomes due; do not insert a second event manually.

### Worker event becomes `failed`

A permanent failure or exhausted retry policy was reached. Review the event type and safe error message, correct the underlying data/configuration, then use an approved replay procedure. The current project does not provide a general-purpose operator replay API; do not change database status manually without a documented recovery procedure.

### Google Sheets rows appear duplicated

1. Compare HubSpot Contact ID for Contacts rows.
2. Compare Portal ID and Event ID for Webhook Logs rows.
3. Do not delete unrelated rows. Investigate whether multiple Worker instances or an interrupted append caused a race.
4. Current recommendation is one Worker instance until concurrent writes and recovery are separately load-tested.

## 6. Backup

Back up PostgreSQL before migrations, Odoo addon upgrades or production changes. Verify a custom-format dump with `pg_restore -l`. Store backup files outside the Git repository and protect them as sensitive data.

## 7. Safe maintenance

- Do not run `docker compose down -v` during normal maintenance.
- Do not remove `middleware_pgdata` to resolve connection/authentication issues.
- Back up before schema changes.
- Rebuild/recreate API and Worker when their code or environment configuration changes.
- Verify `/ready`, Worker initialization and queue status after maintenance.


import os
import socket
from uuid import UUID

from sqlalchemy import update
from datetime import timedelta, datetime, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import WebhookEvent
from app.db.session import SessionLocal


WORKER_ID = os.getenv(
    "WORKER_ID",
    socket.gethostname(),
)

WORKER_LEASE_SECONDS = int(
    os.getenv("WORKER_LEASE_SECONDS", "300")
)

WORKER_BATCH_SIZE = int(
    os.getenv("WORKER_BATCH_SIZE", "10")
)



def claim_events(
    session: Session,
    batch_size: int = WORKER_BATCH_SIZE,
    provider: str | None = None,
) -> list[WebhookEvent]:
    """Atomically claim eligible webhook events."""
    now = datetime.now(timezone.utc)

    stale_lease_time = now - timedelta(
        seconds=WORKER_LEASE_SECONDS
    )

    eligible = or_(
        and_(
            WebhookEvent.status == "received",
            or_(
                WebhookEvent.next_attempt_at.is_(None),
                WebhookEvent.next_attempt_at <= now,
            ),
        ),
        and_(
            WebhookEvent.status == "retry",
            or_(
                WebhookEvent.next_attempt_at.is_(None),
                WebhookEvent.next_attempt_at <= now,
            ),
        ),
        and_(
            WebhookEvent.status == "processing",
            WebhookEvent.locked_at < stale_lease_time,
        ),
    )

    statement = (
        select(WebhookEvent)
        .where(
            eligible,
            *(
                [WebhookEvent.provider == provider]
                if provider
                else []
            ),
        )
        .order_by(WebhookEvent.received_at.asc())
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    events = list(session.scalars(statement).all())

    for event in events:
        event.status = "processing"
        event.attempt_count += 1
        event.locked_at = now
        event.locked_by = WORKER_ID
        event.last_error = None

    session.flush()

    return events


def claim_event_batch(
    batch_size: int = WORKER_BATCH_SIZE,
    provider: str | None = None,
) -> list[dict]:
    """
    Claim events in a short transaction and return
    detached payload data for subsequent processing.
    """
    with SessionLocal() as session:
        with session.begin():
            events = claim_events(
                session=session,
                batch_size=batch_size,
		provider=provider,
            )

            claimed = [
                {
                    "id": str(event.id),
                    "provider": event.provider,
                    "dedupe_key": event.dedupe_key,
                    "event_type": event.event_type,
                    "payload": event.payload,
                    "attempt_count": event.attempt_count,
                    "locked_by": event.locked_by,
                }
                for event in events
            ]

        return claimed

def mark_event_success(event_id: str) -> bool:
    """Mark an event successful only if this worker owns its lease."""
    now = datetime.now(timezone.utc)

    try:
        event_uuid = UUID(event_id)
    except ValueError:
        return False

    with SessionLocal() as session:
        with session.begin():
            result = session.execute(
                update(WebhookEvent)
                .where(
                    WebhookEvent.id == event_uuid,
                    WebhookEvent.status == "processing",
                    WebhookEvent.locked_by == WORKER_ID,
                )
                .values(
                    status="success",
                    processed_at=now,
                    next_attempt_at=None,
                    locked_at=None,
                    locked_by=None,
                    last_error=None,
                )
            )

            return result.rowcount == 1


def mark_event_failure(
    event_id: str,
    error_message: str,
    retryable: bool = True,
    max_attempts: int = 5,
    base_delay_seconds: int = 30,
    max_delay_seconds: int = 1800,
) -> bool:
    """
    Retry transient failures with exponential backoff.
    Permanent failures and exhausted events become failed.
    """
    now = datetime.now(timezone.utc)

    try:
        event_uuid = UUID(event_id)
    except ValueError:
        return False

    with SessionLocal() as session:
        with session.begin():
            event = session.scalar(
                select(WebhookEvent)
                .where(
                    WebhookEvent.id == event_uuid,
                    WebhookEvent.status == "processing",
                    WebhookEvent.locked_by == WORKER_ID,
                )
                .with_for_update()
            )

            if event is None:
                return False

            should_retry = (
                retryable
                and event.attempt_count < max_attempts
            )

            if should_retry:
                delay = min(
                    base_delay_seconds
                    * (2 ** max(event.attempt_count - 1, 0)),
                    max_delay_seconds,
                )

                new_status = "retry"
                next_attempt = now + timedelta(seconds=delay)
                processed_at = None
            else:
                new_status = "failed"
                next_attempt = None
                processed_at = now

            event.status = new_status
            event.last_error = str(error_message)[:2000]
            event.next_attempt_at = next_attempt
            event.processed_at = processed_at
            event.locked_at = None
            event.locked_by = None

            return True


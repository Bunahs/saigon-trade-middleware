
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.db.models import WebhookEvent
from app.db.session import SessionLocal
from app.workers import webhook_worker as worker


def check_event(event_id):
    with SessionLocal() as session:
        event = session.scalar(
            select(WebhookEvent).where(
                WebhookEvent.id == uuid.UUID(event_id)
            )
        )

        if event is None:
            raise AssertionError("Test event was not found.")

        return {
            "status": event.status,
            "attempt_count": event.attempt_count,
            "locked_by": event.locked_by,
            "next_attempt_at": event.next_attempt_at,
            "processed_at": event.processed_at,
        }


def main():
    provider = "worker_test"
    dedupe_key = f"test-{uuid.uuid4()}"
    event_id = None

    original_worker_id = worker.WORKER_ID

    try:
        # 1. Insert a synthetic webhook event.
        with SessionLocal() as session:
            with session.begin():
                event = WebhookEvent(
                    provider=provider,
                    dedupe_key=dedupe_key,
                    event_type="contact.creation",
                    payload={
                        "eventId": 999999,
                        "objectId": "999999999",
                        "subscriptionType": "contact.creation",
                        "portalId": 999999,
                    },
                )

                session.add(event)
                session.flush()
                event_id = str(event.id)

        print("[PASS] Synthetic event created.")

        # 2. Claim the event.
        claimed = worker.claim_event_batch(
            batch_size=1,
            provider=provider,
        )

        assert len(claimed) == 1
        assert claimed[0]["id"] == event_id
        assert claimed[0]["attempt_count"] == 1

        state = check_event(event_id)

        assert state["status"] == "processing"
        assert state["locked_by"] == original_worker_id

        print("[PASS] Event claimed and lease recorded.")

        # 3. Ensure another worker cannot claim it.
        second_claim = worker.claim_event_batch(
            batch_size=1,
            provider=provider,
        )

        assert len(second_claim) == 0

        print("[PASS] Active lease prevents duplicate claim.")

        # 4. Ensure a different worker cannot mark it successful.
        worker.WORKER_ID = "unauthorized-test-worker"

        unauthorized_result = worker.mark_event_success(event_id)

        assert unauthorized_result is False

        worker.WORKER_ID = original_worker_id

        state = check_event(event_id)

        assert state["status"] == "processing"

        print("[PASS] Non-owner cannot update the event.")

        # 5. Simulate a temporary failure.
        retry_result = worker.mark_event_failure(
            event_id=event_id,
            error_message="Synthetic temporary test failure",
            retryable=True,
            max_attempts=5,
            base_delay_seconds=30,
        )

        assert retry_result is True

        state = check_event(event_id)

        assert state["status"] == "retry"
        assert state["next_attempt_at"] is not None
        assert state["locked_by"] is None

        print("[PASS] Temporary failure scheduled for retry.")

        # 6. Make the retry due for testing.
        with SessionLocal() as session:
            with session.begin():
                event = session.get(
                    WebhookEvent,
                    uuid.UUID(event_id),
                )

                event.next_attempt_at = (
                    datetime.now(timezone.utc) - timedelta(seconds=1)
                )

        # 7. Claim the retry.
        retry_claim = worker.claim_event_batch(
            batch_size=1,
            provider=provider,
        )

        assert len(retry_claim) == 1
        assert retry_claim[0]["id"] == event_id
        assert retry_claim[0]["attempt_count"] == 2

        print("[PASS] Retry event claimed for second attempt.")

        # 8. Mark the event successful.
        success_result = worker.mark_event_success(event_id)

        assert success_result is True

        state = check_event(event_id)

        assert state["status"] == "success"
        assert state["processed_at"] is not None
        assert state["locked_by"] is None
        assert state["next_attempt_at"] is None

        print("[PASS] Event marked successful and lease released.")

        print("\n[SUCCESS] All webhook worker tests passed.")

    finally:
        worker.WORKER_ID = original_worker_id

        if event_id:
            with SessionLocal() as session:
                with session.begin():
                    session.execute(
                        delete(WebhookEvent).where(
                            WebhookEvent.id == uuid.UUID(event_id),
                            WebhookEvent.provider == provider,
                        )
                    )

            print("[CLEANUP] Synthetic test event removed.")


if __name__ == "__main__":
    main()

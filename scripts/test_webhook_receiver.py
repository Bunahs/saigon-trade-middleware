import os
import json
import hmac
import hashlib
import base64
import time
import uuid
import sys

from pathlib import Path

import httpx

from sqlalchemy import select, func, delete

from app.db.models import WebhookEvent
from app.db.session import SessionLocal


WEBHOOK_URL = "http://127.0.0.1:8000/hubspot/webhook"
PUBLIC_URL = os.getenv("HUBSPOT_WEBHOOK_PUBLIC_URL")

SECRET_PATH = os.getenv("HUBSPOT_CLIENT_SECRET_FILE")


def load_secret():
    if not PUBLIC_URL or not SECRET_PATH:
        raise RuntimeError("Webhook configuration is missing.")

    return Path(SECRET_PATH).read_text(
        encoding="utf-8"
    ).strip()


def generate_signature(secret, body, timestamp):
    source = (
        "POST"
        + PUBLIC_URL
        + body.decode("utf-8")
        + timestamp
    )

    digest = hmac.new(
        secret.encode("utf-8"),
        source.encode("utf-8"),
        hashlib.sha256,
    ).digest()

    return base64.b64encode(digest).decode("ascii")


def count_events(dedupe_key):
    with SessionLocal() as db:
        return db.scalar(
            select(func.count())
            .select_from(WebhookEvent)
            .where(
                WebhookEvent.provider == "hubspot",
                WebhookEvent.dedupe_key == dedupe_key,
            )
        )


def send_webhook(body, signature):
    timestamp = str(int(time.time() * 1000))

    return timestamp


def main():
    secret = load_secret()

    # Unique synthetic event to avoid collision with real events.
    event_id = uuid.uuid4().int % (10 ** 15)
    portal_id = 999999999
    dedupe_key = f"{portal_id}:{event_id}"

    event = {
        "eventId": event_id,
        "subscriptionId": 999999,
        "portalId": portal_id,
        "appId": 999999,
        "occurredAt": int(time.time() * 1000),
        "subscriptionType": "contact.creation",
        "attemptNumber": 0,
        "objectId": 987654321,
        "changeFlag": "CREATED",
        "changeSource": "CRM_UI",
        "sourceId": "middleware-synthetic-test",
    }

    body = json.dumps(
        [event],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    try:
        with httpx.Client(timeout=20) as client:

            # Test 1: Invalid signature.
            timestamp = str(int(time.time() * 1000))

            invalid_response = client.post(
                WEBHOOK_URL,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-HubSpot-Signature-v3": "invalid-signature",
                    "X-HubSpot-Request-Timestamp": timestamp,
                },
            )

            assert invalid_response.status_code == 401
            assert count_events(dedupe_key) == 0

            print("[PASS] Invalid signature rejected (401).")
            print("[PASS] Invalid request was not persisted.")

            # Test 2: Valid signature.
            timestamp = str(int(time.time() * 1000))

            signature = generate_signature(
                secret,
                body,
                timestamp,
            )

            valid_response = client.post(
                WEBHOOK_URL,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-HubSpot-Signature-v3": signature,
                    "X-HubSpot-Request-Timestamp": timestamp,
                },
            )

            assert valid_response.status_code == 202

            result = valid_response.json()

            assert result["received_events"] == 1
            assert result["inserted_events"] == 1
            assert result["duplicate_events"] == 0

            print("[PASS] Valid signature accepted (202).")
            print("[PASS] Event inserted into PostgreSQL.")

            # Test 3: Same event delivered again.
            timestamp = str(int(time.time() * 1000))

            signature = generate_signature(
                secret,
                body,
                timestamp,
            )

            duplicate_response = client.post(
                WEBHOOK_URL,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-HubSpot-Signature-v3": signature,
                    "X-HubSpot-Request-Timestamp": timestamp,
                },
            )

            assert duplicate_response.status_code == 202

            duplicate_result = duplicate_response.json()

            assert duplicate_result["inserted_events"] == 0
            assert duplicate_result["duplicate_events"] == 1

            print("[PASS] Duplicate webhook acknowledged (202).")

            # Test 4: Verify PostgreSQL state.
            assert count_events(dedupe_key) == 1

            with SessionLocal() as db:
                record = db.scalar(
                    select(WebhookEvent).where(
                        WebhookEvent.provider == "hubspot",
                        WebhookEvent.dedupe_key == dedupe_key,
                    )
                )

                assert record is not None
                assert record.status == "received"

            print("[PASS] Exactly one event exists in PostgreSQL.")

    finally:
        # Remove only this synthetic test event.
        with SessionLocal() as db:
            db.execute(
                delete(WebhookEvent).where(
                    WebhookEvent.provider == "hubspot",
                    WebhookEvent.dedupe_key == dedupe_key,
                )
            )
            db.commit()

        print("[INFO] Synthetic test event cleaned up.")
        secret = None

    print("\nWebhook Receiver acceptance test: SUCCESS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            f"Webhook test failed: {type(exc).__name__}",
            file=sys.stderr,
        )
        sys.exit(1)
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


def load_secret():
    secret_path = os.getenv("HUBSPOT_CLIENT_SECRET_FILE")
    public_url = os.getenv("HUBSPOT_WEBHOOK_PUBLIC_URL")

    if not secret_path or not public_url:
        raise RuntimeError("Webhook configuration is missing.")

    secret = Path(secret_path).read_text(
        encoding="utf-8"
    ).strip()

    return secret, public_url


def generate_signature(secret, public_url, body, timestamp):
    source = (
        "POST"
        + public_url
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


def safe_response(response):
    try:
        data = response.json()
    except ValueError:
        return {"response": "Non-JSON response"}

    allowed = [
        "status",
        "received_events",
        "inserted_events",
        "duplicate_events",
        "detail",
    ]

    return {
        key: data[key]
        for key in allowed
        if key in data
    }


def main():
    secret, public_url = load_secret()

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

            invalid = client.post(
                WEBHOOK_URL,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-HubSpot-Signature-v3": "invalid-signature",
                    "X-HubSpot-Request-Timestamp": timestamp,
                },
            )

            print(f"Invalid signature HTTP: {invalid.status_code}")
            assert invalid.status_code == 401
            assert count_events(dedupe_key) == 0
            print("[PASS] Invalid signature rejected.")

            # Test 2: Valid signature.
            timestamp = str(int(time.time() * 1000))

            signature = generate_signature(
                secret,
                public_url,
                body,
                timestamp,
            )

            valid = client.post(
                WEBHOOK_URL,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-HubSpot-Signature-v3": signature,
                    "X-HubSpot-Request-Timestamp": timestamp,
                },
            )

            print(f"\nValid signature HTTP: {valid.status_code}")
            print("Valid response:", safe_response(valid))

            if valid.status_code != 202:
                raise AssertionError(
                    "Valid webhook was not accepted."
                )

            result = valid.json()

            assert result.get("inserted_events") == 1
            assert result.get("duplicate_events") == 0

            print("[PASS] Valid event inserted.")

            # Test 3: Same event delivered again.
            timestamp = str(int(time.time() * 1000))

            signature = generate_signature(
                secret,
                public_url,
                body,
                timestamp,
            )

            duplicate = client.post(
                WEBHOOK_URL,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-HubSpot-Signature-v3": signature,
                    "X-HubSpot-Request-Timestamp": timestamp,
                },
            )

            print(f"\nDuplicate webhook HTTP: {duplicate.status_code}")
            print("Duplicate response:", safe_response(duplicate))

            assert duplicate.status_code == 202

            duplicate_result = duplicate.json()

            assert duplicate_result.get("inserted_events") == 0
            assert duplicate_result.get("duplicate_events") == 1

            assert count_events(dedupe_key) == 1

            print("[PASS] Duplicate event not inserted twice.")

            with SessionLocal() as db:
                record = db.scalar(
                    select(WebhookEvent).where(
                        WebhookEvent.provider == "hubspot",
                        WebhookEvent.dedupe_key == dedupe_key,
                    )
                )

                assert record is not None
                assert record.status == "received"

            print("[PASS] PostgreSQL contains exactly one event.")

    finally:
        with SessionLocal() as db:
            db.execute(
                delete(WebhookEvent).where(
                    WebhookEvent.provider == "hubspot",
                    WebhookEvent.dedupe_key == dedupe_key,
                )
            )
            db.commit()

        print("\n[INFO] Synthetic event cleanup completed.")

    print("\nWebhook diagnostic test: SUCCESS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            f"\nWebhook diagnostic failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

import base64
import hashlib
import hmac
import json
import os
import sys
import time
import uuid

from pathlib import Path

import httpx


WEBHOOK_URL = "http://127.0.0.1:8000/hubspot/webhook"


def load_configuration():
    secret_path = os.getenv("HUBSPOT_CLIENT_SECRET_FILE", "").strip()
    public_url = os.getenv("HUBSPOT_WEBHOOK_PUBLIC_URL", "").strip()
    portal_id = os.getenv("HUBSPOT_TEST_PORTAL_ID", "").strip()
    contact_id = os.getenv("HUBSPOT_TEST_CONTACT_ID", "").strip()

    if not all([secret_path, public_url, portal_id, contact_id]):
        raise RuntimeError("HubSpot test configuration is incomplete.")

    if not portal_id.isdigit() or not contact_id.isdigit():
        raise RuntimeError("Invalid HubSpot test identifiers.")

    secret = Path(secret_path).read_text(encoding="utf-8").strip()

    if not secret:
        raise RuntimeError("HubSpot Client Secret is empty.")

    return secret, public_url, int(portal_id), contact_id


def generate_signature(secret, public_url, body, timestamp):
    source = "POST" + public_url + body.decode("utf-8") + timestamp

    digest = hmac.new(
        secret.encode("utf-8"),
        source.encode("utf-8"),
        hashlib.sha256,
    ).digest()

    return base64.b64encode(digest).decode("ascii")


def post_signed_event(client, secret, public_url, body):
    timestamp = str(int(time.time() * 1000))
    signature = generate_signature(
        secret, public_url, body, timestamp
    )

    return client.post(
        WEBHOOK_URL,
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-HubSpot-Signature-v3": signature,
            "X-HubSpot-Request-Timestamp": timestamp,
        },
    )


def response_summary(response):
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

    return {key: data[key] for key in allowed if key in data}


def main():
    secret, public_url, portal_id, contact_id = load_configuration()

    event_id = uuid.uuid4().int % (10 ** 15)

    event = {
        "eventId": event_id,
        "subscriptionId": 999999,
        "portalId": portal_id,
        "appId": 999999,
        "occurredAt": int(time.time() * 1000),
        "subscriptionType": "contact.creation",
        "attemptNumber": 0,
        "objectId": int(contact_id),
        "changeFlag": "CREATED",
        "changeSource": "CRM_UI",
        "sourceId": "middleware-e2e-test",
    }

    body = json.dumps(
        [event],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    with httpx.Client(timeout=30) as client:
        response = post_signed_event(
            client, secret, public_url, body
        )

        print(f"Webhook HTTP: {response.status_code}")
        print("Webhook response:", response_summary(response))

        if response.status_code != 202:
            raise RuntimeError("Middleware did not accept webhook.")

        result = response.json()

        if (
            result.get("inserted_events") != 1
            or result.get("duplicate_events") != 0
        ):
            raise AssertionError("Webhook insertion failed.")

        print("[PASS] Signed webhook accepted and persisted.")

        duplicate = post_signed_event(
            client, secret, public_url, body
        )

        print(f"Duplicate HTTP: {duplicate.status_code}")
        print("Duplicate response:", response_summary(duplicate))

        if duplicate.status_code != 202:
            raise RuntimeError("Duplicate webhook was not acknowledged.")

        duplicate_result = duplicate.json()

        if (
            duplicate_result.get("inserted_events") != 0
            or duplicate_result.get("duplicate_events") != 1
        ):
            raise AssertionError("Webhook deduplication failed.")

        print("[PASS] Duplicate webhook rejected by deduplication.")

    print("\nE2E webhook trigger: SUCCESS")
    print(f"Event ID: {event_id}")
    print(f"Contact ID: {contact_id}")
    print("Event cleanup: intentionally skipped.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            f"E2E webhook trigger failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

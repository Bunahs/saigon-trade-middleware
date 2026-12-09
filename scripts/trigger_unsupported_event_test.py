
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


def main():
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

    event_id = uuid.uuid4().int % (10 ** 15)
    timestamp = str(int(time.time() * 1000))

    event = {
        "eventId": event_id,
        "subscriptionId": 999999,
        "portalId": int(portal_id),
        "appId": 999999,
        "occurredAt": int(time.time() * 1000),
        "subscriptionType": "contact.deletion",
        "attemptNumber": 0,
        "objectId": int(contact_id),
        "changeFlag": "DELETED",
        "changeSource": "middleware-negative-test",
        "sourceId": "middleware-negative-test",
    }

    body = json.dumps(
        [event],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    source = (
        "POST" + public_url + body.decode("utf-8") + timestamp
    )

    digest = hmac.new(
        secret.encode("utf-8"),
        source.encode("utf-8"),
        hashlib.sha256,
    ).digest()

    signature = base64.b64encode(digest).decode("ascii")

    with httpx.Client(timeout=30) as client:
        response = client.post(
            WEBHOOK_URL,
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-HubSpot-Signature-v3": signature,
                "X-HubSpot-Request-Timestamp": timestamp,
            },
        )

    print(f"Webhook HTTP: {response.status_code}")

    if response.status_code != 202:
        raise RuntimeError("Middleware did not accept synthetic event.")

    result = response.json()

    if result.get("inserted_events") != 1:
        raise AssertionError("Synthetic event was not inserted.")

    print("[PASS] Unsupported event persisted.")
    print(f"Event ID: {event_id}")
    print(f"Portal ID: {portal_id}")
    print("Expected Worker result: failed (permanent error)")
    print("Odoo Contact data: NOT MODIFIED")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            f"Negative test failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

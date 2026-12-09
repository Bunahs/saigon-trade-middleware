import asyncio
import sys

from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
)


TEST_KEY = "middleware-local-acceptance-20261207-001"

TEST_PAYLOAD = {
    "deal_name": "Middleware Local Acceptance Test",
    "firstname": "Middleware",
    "lastname": "Test Contact",
    "email": "middleware.local.acceptance.20261207@example.invalid",
    "phone": "",
    "source": "Facebook",
    "event": "Middleware Integration Test",
    "note": "Synthetic test record created by local acceptance test.",
}


async def main():
    async with OdooJson2Client.from_environment() as client:

        # Test 1: Create or recover the same test request.
        first = await client.call(
            model="crm.lead",
            method="middleware_create_deal",
            params={
                "idempotency_key": TEST_KEY,
                "payload": TEST_PAYLOAD,
            },
        )

        if first.get("status") not in ("created", "already_processed"):
            raise RuntimeError("Initial request was not successful.")

        contact_id = first.get("contact_id")
        deal_id = first.get("deal_id")

        if not contact_id or not deal_id:
            raise RuntimeError("Contact or Deal ID is missing.")

        print(f"First request: {first.get('status')}")
        print(f"Contact ID: {contact_id}")
        print(f"Deal ID: {deal_id}")

        # Test 2: Repeat exactly the same request.
        second = await client.call(
            model="crm.lead",
            method="middleware_create_deal",
            params={
                "idempotency_key": TEST_KEY,
                "payload": TEST_PAYLOAD,
            },
        )

        assert second.get("status") == "already_processed"
        assert second.get("contact_id") == contact_id
        assert second.get("deal_id") == deal_id

        print("[PASS] Repeated request recovered the same records.")

        # Test 3: Reuse the key with a different payload.
        changed_payload = dict(TEST_PAYLOAD)
        changed_payload["deal_name"] = (
            "Different Middleware Acceptance Test"
        )

        third = await client.call(
            model="crm.lead",
            method="middleware_create_deal",
            params={
                "idempotency_key": TEST_KEY,
                "payload": changed_payload,
            },
        )

        assert third.get("status") == "conflict"

        print("[PASS] Different payload with same key rejected.")

        # Test 4: Count records linked to this request key.
        records = await client.call(
            model="crm.lead",
            method="search_read",
            params={
                "domain": [
                    ["middleware_request_key", "=", TEST_KEY]
                ],
                "fields": ["id", "partner_id"],
                "limit": 2,
            },
        )

        assert len(records) == 1
        assert records[0]["id"] == deal_id
        assert records[0]["partner_id"][0] == contact_id

        print("[PASS] Exactly one Opportunity exists.")
        print("[PASS] Opportunity links to the expected Contact.")
        print("\nOdoo CRM acceptance test: SUCCESS")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (OdooClientError, AssertionError, RuntimeError) as exc:
        print(f"Acceptance test failed: {exc}", file=sys.stderr)
        sys.exit(1)
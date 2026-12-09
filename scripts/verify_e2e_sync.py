
import asyncio
import os
import sys

from app.integrations.odoo.client import OdooJson2Client
from app.integrations.google_sheets.client import GoogleSheetsClient


def load_test_config():
    contact_id = os.getenv("HUBSPOT_TEST_CONTACT_ID", "").strip()
    event_id = os.getenv("HUBSPOT_TEST_EVENT_ID", "").strip()
    portal_id = os.getenv("HUBSPOT_TEST_PORTAL_ID", "").strip()

    try:
        expected_attempt = int(
            os.getenv("HUBSPOT_TEST_EXPECTED_ATTEMPT", "1")
        )
    except ValueError as exc:
        raise RuntimeError("Invalid expected attempt number.") from exc

    if not all([contact_id, event_id, portal_id]):
        raise RuntimeError("E2E verification identifiers are missing.")

    if not all(value.isdigit() for value in [
        contact_id, event_id, portal_id
    ]):
        raise RuntimeError("Invalid E2E verification identifiers.")

    if expected_attempt < 1:
        raise RuntimeError("Expected attempt must be positive.")

    return contact_id, event_id, portal_id, expected_attempt


async def verify_odoo(contact_id):
    async with OdooJson2Client.from_environment() as client:
        ids = await client.call(
            model="res.partner",
            method="search",
            params={
                "domain": [
                    ["hubspot_contact_id", "=", contact_id]
                ],
                "limit": 2,
            },
        )

    if not isinstance(ids, list) or len(ids) != 1:
        raise AssertionError(
            "Expected exactly one Odoo Contact linked to HubSpot."
        )

    print("[PASS] Exactly one Odoo Contact linked to HubSpot.")
    print(f"Odoo Contact ID: {ids[0]}")


def verify_google_sheets(
    contact_id,
    event_id,
    portal_id,
    expected_attempt,
):
    with GoogleSheetsClient.from_environment() as client:
        client.verify_worksheet(
            "Contacts",
            [
                "Contact ID",
                "First Name",
                "Last Name",
                "Email",
                "Phone",
                "Company",
                "Lifecycle Stage",
                "Last Modified",
            ],
        )

        contact_rows = client.get_values("'Contacts'!A2:A")

        matched_contacts = [
            row for row in contact_rows
            if row and str(row[0]).strip() == contact_id
        ]

        if len(matched_contacts) != 1:
            raise AssertionError(
                "Expected exactly one matching Contact row."
            )

        print("[PASS] Exactly one matching Contact row in Sheets.")

        client.verify_worksheet(
            "Webhook Logs",
            [
                "Event ID",
                "Object ID",
                "Subscription Type",
                "Property Name",
                "Property Value",
                "Occurred At",
                "Portal ID",
                "Attempt Number",
            ],
        )

        log_rows = client.get_values("'Webhook Logs'!A2:H")

        matched_logs = [
            row for row in log_rows
            if (
                len(row) >= 7
                and str(row[0]).strip() == event_id
                and str(row[6]).strip() == portal_id
            )
        ]

        if len(matched_logs) != 1:
            raise AssertionError(
                "Expected exactly one matching Webhook Log."
            )

        if (
            len(matched_logs[0]) < 8
            or str(matched_logs[0][7]) != str(expected_attempt)
        ):
            raise AssertionError(
                "Unexpected webhook attempt number."
            )

        print("[PASS] Exactly one matching Webhook Log.")
        print("[PASS] Webhook attempt number is correct.")


async def main():
    (
        contact_id,
        event_id,
        portal_id,
        expected_attempt,
    ) = load_test_config()

    await verify_odoo(contact_id)

    verify_google_sheets(
        contact_id,
        event_id,
        portal_id,
        expected_attempt,
    )

    print("\nE2E data verification: SUCCESS")
    print("Customer values: NOT DISPLAYED")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(
            f"E2E verification failed: {type(exc).__name__}",
            file=sys.stderr,
        )
        sys.exit(1)

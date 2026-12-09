
import asyncio
import secrets
import sys

from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
)


def assert_equal(actual, expected, description):
    if actual != expected:
        raise AssertionError(
            f"{description}: expected {expected!r}, got {actual!r}"
        )


async def find_test_contact(client, hubspot_id):
    return await client.call(
        model="res.partner",
        method="search",
        params={
            "domain": [
                ["hubspot_contact_id", "=", hubspot_id]
            ],
            "limit": 2,
        },
    )


async def read_test_contact(client, hubspot_id):
    records = await client.call(
        model="res.partner",
        method="search_read",
        params={
            "domain": [
                ["hubspot_contact_id", "=", hubspot_id]
            ],
            "fields": [
                "id",
                "name",
                "hubspot_contact_id",
                "email",
                "phone",
                "mobile",
                "company_name",
                "website",
                "function",
                "event",
                "event_location",
                "active",
            ],
            "limit": 2,
        },
    )

    return records


async def cleanup_test_contact(client, hubspot_id):
    ids = await find_test_contact(client, hubspot_id)

    if not ids:
        print("[CLEANUP] No synthetic Contact remains.")
        return

    can_delete = await client.call(
        model="res.partner",
        method="check_access_rights",
        params={
            "operation": "unlink",
            "raise_exception": False,
        },
    )

    if can_delete:
        try:
            await client.call(
                model="res.partner",
                method="unlink",
                params={"ids": ids},
            )
            print("[CLEANUP] Synthetic Contact deleted.")
            return
        except OdooClientError:
            print("[CLEANUP] Delete unavailable; trying archive.")

    await client.call(
        model="res.partner",
        method="write",
        params={
            "ids": ids,
            "vals": {"active": False},
        },
    )

    print("[CLEANUP] Synthetic Contact archived.")


async def main():
    # Generate a numeric HubSpot-like ID that is unlikely to exist.
    hubspot_id = str(
        8_000_000_000_000_000_000
        + secrets.randbelow(999_999_999_999_999_999)
    )

    token = secrets.token_hex(8)

    email_initial = (
        f"middleware.upsert.{token}@example.invalid"
    )
    email_updated = (
        f"middleware.updated.{token}@example.invalid"
    )

    phone_initial = f"+8499{secrets.randbelow(10**8):08d}"
    mobile_initial = f"+8498{secrets.randbelow(10**8):08d}"

    phone_updated = f"+8497{secrets.randbelow(10**8):08d}"
    mobile_updated = f"+8496{secrets.randbelow(10**8):08d}"

    created_contact_id = None

    async with OdooJson2Client.from_environment() as client:
        try:
            # 1. Create a new Contact.
            payload = {
                "hubspot_contact_id": hubspot_id,
                "properties": {
                    "firstname": "Middleware",
                    "lastname": "Upsert Test",
                    "email": email_initial,
                    "phone": phone_initial,
                    "mobilephone": mobile_initial,
                    "company": "Middleware QA",
                    "website": "https://example.invalid",
                    "jobtitle": "Integration Test",
                    "event": "Middleware Acceptance Test",
                    "event_location": "Local QA",
                },
            }

            first = await client.call(
                model="res.partner",
                method="middleware_upsert_hubspot_contact",
                params={"payload": payload},
            )

            assert_equal(
                first.get("status"),
                "created",
                "Initial Contact creation",
            )

            created_contact_id = first.get("contact_id")

            if not created_contact_id:
                raise AssertionError("Odoo Contact ID is missing.")

            print(
                f"[PASS] Contact created. Odoo ID: "
                f"{created_contact_id}"
            )

            # Verify mapped fields.
            records = await read_test_contact(
                client,
                hubspot_id,
            )

            assert_equal(len(records), 1, "Initial Contact count")

            record = records[0]

            assert_equal(
                record["name"],
                "Middleware Upsert Test",
                "Contact name mapping",
            )
            assert_equal(
                record["email"],
                email_initial,
                "Email mapping",
            )
            assert_equal(
                record["phone"],
                phone_initial,
                "Phone mapping",
            )
            assert_equal(
                record["mobile"],
                mobile_initial,
                "Mobile mapping",
            )
            assert_equal(
                record["company_name"],
                "Middleware QA",
                "Company mapping",
            )

            print("[PASS] Initial Contact field mapping verified.")

            # 2. Send the same HubSpot ID and payload again.
            second = await client.call(
                model="res.partner",
                method="middleware_upsert_hubspot_contact",
                params={"payload": payload},
            )

            assert_equal(
                second.get("contact_id"),
                created_contact_id,
                "Duplicate request Contact ID",
            )

            records = await read_test_contact(
                client,
                hubspot_id,
            )

            assert_equal(
                len(records),
                1,
                "Contact count after duplicate request",
            )

            print("[PASS] Repeated HubSpot ID did not create a duplicate.")

            # 3. Update the same Contact with new properties.
            updated_payload = {
                "hubspot_contact_id": hubspot_id,
                "properties": {
                    "firstname": "Middleware Updated",
                    "lastname": "Acceptance Test",
                    "email": email_updated,
                    "phone": phone_updated,
                    "mobilephone": mobile_updated,
                    "company": "Middleware Updated QA",
                    "website": "https://updated.example.invalid",
                    "jobtitle": "Senior Integration Test",
                    "event": "Updated Middleware Test",
                    "event_location": "Updated Local QA",
                },
            }

            third = await client.call(
                model="res.partner",
                method="middleware_upsert_hubspot_contact",
                params={"payload": updated_payload},
            )

            assert_equal(
                third.get("contact_id"),
                created_contact_id,
                "Updated Contact ID",
            )

            records = await read_test_contact(
                client,
                hubspot_id,
            )

            assert_equal(len(records), 1, "Updated Contact count")

            record = records[0]

            assert_equal(
                record["name"],
                "Middleware Updated Acceptance Test",
                "Updated name",
            )
            assert_equal(
                record["email"],
                email_updated,
                "Updated email",
            )
            assert_equal(
                record["phone"],
                phone_updated,
                "Updated phone",
            )
            assert_equal(
                record["company_name"],
                "Middleware Updated QA",
                "Updated company",
            )
            assert_equal(
                record["function"],
                "Senior Integration Test",
                "Updated job title",
            )

            print("[PASS] Existing Contact updated successfully.")

            # 4. Try to link this email to another HubSpot ID.
            conflict_payload = {
                "hubspot_contact_id": str(
                    int(hubspot_id) + 1
                ),
                "properties": {
                    "firstname": "Conflict",
                    "lastname": "Test",
                    "email": email_updated,
                },
            }

            conflict_rejected = False

            try:
                await client.call(
                    model="res.partner",
                    method="middleware_upsert_hubspot_contact",
                    params={"payload": conflict_payload},
                )
            except OdooClientError:
                conflict_rejected = True

            if not conflict_rejected:
                raise AssertionError(
                    "Expected conflicting HubSpot ID to be rejected."
                )

            # Ensure the original Contact was not modified.
            records = await read_test_contact(
                client,
                hubspot_id,
            )

            assert_equal(len(records), 1, "Contact count after conflict")
            assert_equal(
                records[0]["id"],
                created_contact_id,
                "Original Contact after conflict",
            )
            assert_equal(
                records[0]["email"],
                email_updated,
                "Original email after conflict",
            )

            conflict_records = await find_test_contact(
                client,
                conflict_payload["hubspot_contact_id"],
            )

            assert_equal(
                len(conflict_records),
                0,
                "Conflicting HubSpot Contact count",
            )

            print("[PASS] Conflicting HubSpot ID was rejected.")
            print("[PASS] Original Contact remained unchanged.")

            print("\nOdoo HubSpot Contact Upsert: SUCCESS")

        finally:
            await cleanup_test_contact(
                client,
                hubspot_id,
            )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (
        OdooClientError,
        AssertionError,
        RuntimeError,
        ValueError,
    ) as exc:
        print(
            f"Contact Upsert acceptance test failed: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

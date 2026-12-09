
import asyncio
import os
import sys

from app.integrations.hubspot.client import (
    HubSpotClient,
    HubSpotApiError,
)


async def main():
    contact_id = os.getenv(
        "HUBSPOT_TEST_CONTACT_ID",
        "",
    ).strip()

    if not contact_id.isdigit():
        raise RuntimeError(
            "HUBSPOT_TEST_CONTACT_ID is not configured."
        )

    async with HubSpotClient.from_environment() as client:
        contact = await client.get_contact(
            contact_id=contact_id,
            properties=["hs_object_id"],
        )

        returned_id = str(contact.get("id") or "")

        if returned_id != contact_id:
            raise RuntimeError(
                "Returned Contact ID does not match."
            )

        print("Contact lookup: FOUND")
        print(f"Contact ID: {returned_id}")
        print("Contact values: NOT DISPLAYED")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except HubSpotApiError as exc:
        print(
            f"Contact lookup failed: HTTP {exc.status_code}",
            file=sys.stderr,
        )
        sys.exit(1)
    except (RuntimeError, ValueError) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        sys.exit(1)

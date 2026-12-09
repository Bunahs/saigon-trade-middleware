import asyncio
import sys

from app.integrations.hubspot.client import (
    HubSpotClient,
    HubSpotApiError,
)


CONTACT_PROPERTIES = [
    "firstname",
    "lastname",
    "email",
    "phone",
    "mobilephone",
    "company",
    "website",
    "jobtitle",
    "lifecyclestage",
    "lastmodifieddate",
    "event",
    "event_location",
]


async def main():
    async with HubSpotClient.from_environment() as client:

        records = await client.list_contacts(
            limit=1,
            properties=["hs_object_id"],
        )

        print(f"HubSpot API version: {client.api_version}")
        print("List Contacts: SUCCESS")
        print(f"Records returned: {len(records)}")

        if not records:
            print("No Contact is available for detail testing.")
            return

        contact_id = records[0].get("id")

        if not contact_id:
            raise RuntimeError("HubSpot Contact ID is missing.")

        contact = await client.get_contact(
            contact_id=contact_id,
            properties=CONTACT_PROPERTIES,
        )

        properties = contact.get("properties", {})

        if not isinstance(properties, dict):
            raise RuntimeError("Invalid Contact properties response.")

        print("Get Contact by ID: SUCCESS")
        print("Contact ID: NOT DISPLAYED")
        print(
            "Available properties: "
            + ", ".join(sorted(properties.keys()))
        )

        missing = [
            name for name in CONTACT_PROPERTIES
            if name not in properties
        ]

        if missing:
            print("Missing properties: " + ", ".join(missing))

        print("Contact values: NOT DISPLAYED")
        print("HubSpot Client test: SUCCESS")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except HubSpotApiError as exc:
        print(
            f"HubSpot Client failed: HTTP {exc.status_code}; "
            f"retryable={exc.retryable}",
            file=sys.stderr,
        )
        sys.exit(1)
    except (RuntimeError, ValueError) as exc:
        print(f"HubSpot Client failed: {exc}", file=sys.stderr)
        sys.exit(1)
import asyncio
import sys

from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
)


async def main():
    async with OdooJson2Client.from_environment() as client:

        print("===== CRM DEAL CONFIGURATION =====")

        fields = await client.call(
            model="crm.lead",
            method="fields_get",
            params={
                "allfields": [
                    "type",
                    "source_id",
                    "team_id",
                    "stage_id",
                    "partner_id",
                    "event",
                    "event_location",
                    "description",
                ],
                "attributes": [
                    "type",
                    "relation",
                    "required",
                    "readonly",
                    "selection",
                ],
            },
        )

        for name, metadata in fields.items():
            print(f"\n{name}:")
            print(f"  type: {metadata.get('type')}")
            print(f"  relation: {metadata.get('relation')}")
            print(f"  required: {metadata.get('required')}")
            print(f"  readonly: {metadata.get('readonly')}")

            selection = metadata.get("selection")
            if selection:
                print(f"  selection: {selection}")

        print("\n===== EXISTING UTM SOURCES =====")

        sources = await client.call(
            model="utm.source",
            method="search_read",
            params={
                "domain": [],
                "fields": ["id", "name"],
                "limit": 30,
                "order": "name asc",
            },
        )

        if not isinstance(sources, list):
            raise OdooClientError(
                "Unexpected UTM source response."
            )

        if not sources:
            print("No UTM sources found.")
        else:
            for source in sources:
                print(
                    f"ID: {source['id']} | "
                    f"Name: {source['name']}"
                )

        print("\nCRM configuration inspection: SUCCESS")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except OdooClientError as exc:
        print(f"Inspection failed: {exc}", file=sys.stderr)
        sys.exit(1)
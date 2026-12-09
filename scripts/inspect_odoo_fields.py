
import asyncio
import sys

from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
)


FIELDS_TO_CHECK = {
    "res.partner": [
        "name",
        "firstname",
        "lastname",
        "email",
        "phone",
        "mobile",
        "event",
        "event_location",
        "ref",
        "company_name",
        "company_type",
        "parent_id",
        "website",
        "function",
        "title",
        "industry_id",
        "comment",
        "active",
    ],
    "crm.lead": [
        "name",
        "partner_name",
        "contact_name",
        "email_from",
        "phone",
        "mobile",
        "partner_id",
        "source_id",
        "description",
        "event",
        "note",
        "event_location",
    ],
}


async def inspect_model(client, model, requested_fields):
    result = await client.call(
        model=model,
        method="fields_get",
        params={
            "allfields": requested_fields,
            "attributes": [
                "string",
                "type",
                "relation",
                "required",
                "readonly",
                "selection",
            ],
        },
    )

    if not isinstance(result, dict):
        raise OdooClientError(
            f"Unexpected fields_get response for {model}."
        )

    print(f"\n===== {model} =====")

    for field_name in requested_fields:
        metadata = result.get(field_name)

        if metadata is None:
            print(f"{field_name}: NOT FOUND")
            continue

        field_type = metadata.get("type", "unknown")
        relation = metadata.get("relation")
        readonly = metadata.get("readonly")
        required = metadata.get("required")

        detail = (
            f"{field_name}: EXISTS"
            f" | type={field_type}"
            f" | required={required}"
            f" | readonly={readonly}"
        )

        if relation:
            detail += f" | relation={relation}"

        if field_name == "company_type":
            detail += f" | selection={metadata.get('selection')}"

        print(detail)


async def main():
    async with OdooJson2Client.from_environment() as client:
        for model, fields in FIELDS_TO_CHECK.items():
            await inspect_model(client, model, fields)

        print("\nOdoo field inspection: SUCCESS")
        print(f"Database: {client.database}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except OdooClientError as exc:
        print(f"Inspection failed: {exc}", file=sys.stderr)
        sys.exit(1)

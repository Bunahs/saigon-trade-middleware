import asyncio
import sys

from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
)


async def check_model(client, model):
    result = await client.call(
        model=model,
        method="search_read",
        params={
            "domain": [["id", "=", 0]],
            "fields": ["id"],
            "limit": 1,
        },
    )

    if not isinstance(result, list):
        raise OdooClientError(
            f"Unexpected response from {model}."
        )

    if result:
        raise OdooClientError(
            f"Unexpected record returned from {model}."
        )

    print(f"{model}: READ permission available")


async def check_connection():
    async with OdooJson2Client.from_environment() as client:
        await check_model(client, "res.partner")
        await check_model(client, "crm.lead")

        print("Odoo JSON-2 permission check: SUCCESS")
        print(f"Database: {client.database}")


if __name__ == "__main__":
    try:
        asyncio.run(check_connection())
    except OdooClientError as exc:
        print(f"Odoo permission check failed: {exc}", file=sys.stderr)
        sys.exit(1)
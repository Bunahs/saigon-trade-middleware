import asyncio

from app.integrations.odoo.client import OdooJson2Client


async def main():
    candidates = [
        "middleware_request_key",
        "x_middleware_request_key",
        "ref",
        "external_id",
    ]

    async with OdooJson2Client.from_environment() as client:
        fields = await client.call(
            model="crm.lead",
            method="fields_get",
            params={
                "allfields": candidates,
                "attributes": ["string", "type", "readonly"],
            },
        )

        print("===== IDEMPOTENCY FIELD CHECK =====")

        for name in candidates:
            metadata = fields.get(name)

            if metadata:
                print(
                    f"{name}: EXISTS | "
                    f"type={metadata.get('type')} | "
                    f"readonly={metadata.get('readonly')}"
                )
            else:
                print(f"{name}: NOT FOUND")


if __name__ == "__main__":
    asyncio.run(main())
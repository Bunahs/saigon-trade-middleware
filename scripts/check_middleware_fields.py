import asyncio

from app.integrations.odoo.client import OdooJson2Client


async def main():
    async with OdooJson2Client.from_environment() as client:
        fields = await client.call(
            model="crm.lead",
            method="fields_get",
            params={
                "allfields": [
                    "middleware_request_key",
                    "middleware_payload_hash",
                ],
                "attributes": ["type", "readonly"],
            },
        )

        for name in [
            "middleware_request_key",
            "middleware_payload_hash",
        ]:
            metadata = fields.get(name)

            if not metadata:
                raise RuntimeError(f"Field not found: {name}")

            print(
                f"{name}: EXISTS | "
                f"type={metadata['type']} | "
                f"readonly={metadata['readonly']}"
            )

        print("Odoo middleware fields: SUCCESS")


if __name__ == "__main__":
    asyncio.run(main())
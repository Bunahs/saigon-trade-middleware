
import asyncio
import sys

from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
)

from app.services.odoo_crm import (
    OdooCRMService,
    OdooBusinessError,
)


async def main():
    async with OdooJson2Client.from_environment() as client:
        service = OdooCRMService(client)

        print("===== ACCESS PERMISSIONS =====")

        permissions_ok = True

        for model in ["res.partner", "crm.lead"]:
            for operation in ["create", "write"]:
                allowed = await client.call(
                    model=model,
                    method="check_access_rights",
                    params={
                        "operation": operation,
                        "raise_exception": False,
                    },
                )

                if not isinstance(allowed, bool):
                    raise OdooClientError(
                        f"Unexpected permission response for {model}."
                    )

                print(
                    f"{model}: {operation.upper()} "
                    f"{'ALLOWED' if allowed else 'DENIED'}"
                )

                if not allowed:
                    permissions_ok = False

        if not permissions_ok:
            raise OdooClientError(
                "One or more required Odoo permissions are denied."
            )

        print("\n===== UTM SOURCE =====")

        source_id = await service.resolve_source_id("Facebook")
        print(f"Facebook source: FOUND (ID: {source_id})")

        print("\n===== CONTACT MATCHING =====")

        contact_id = await service.find_matching_contact(
            email="middleware-probe-20261207@invalid.example",
            phone=None,
        )

        print(
            "Synthetic email probe: "
            f"{'MATCH FOUND' if contact_id else 'NO MATCH'}"
        )

        print("\nOdoo CRM service inspection: SUCCESS")
        print(f"Database: {client.database}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (OdooClientError, OdooBusinessError) as exc:
        print(
            f"Odoo CRM service check failed: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

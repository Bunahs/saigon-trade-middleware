from app.integrations.odoo.client import (
    OdooJson2Client,
    OdooClientError,
)


class OdooBusinessError(Exception):
    """Business-level Odoo integration error."""


class OdooCRMService:

    def __init__(self, client: OdooJson2Client):
        self.client = client

    async def check_create_permission(self, model: str) -> bool:
        result = await self.client.call(
            model=model,
            method="check_access_rights",
            params={
                "operation": "create",
                "raise_exception": False,
            },
        )

        if not isinstance(result, bool):
            raise OdooClientError(
                f"Unexpected access-check response for {model}."
            )

        return result

    async def resolve_source_id(self, source_name: str | None):
        if not source_name:
            return None

        ids = await self.client.call(
            model="utm.source",
            method="search",
            params={
                "domain": [
                    ["name", "=ilike", source_name]
                ],
                "limit": 2,
            },
        )

        if not isinstance(ids, list):
            raise OdooClientError(
                "Unexpected UTM source search response."
            )

        if not ids:
            raise OdooBusinessError(
                f"Configured source '{source_name}' was not found in Odoo."
            )

        if len(ids) > 1:
            raise OdooBusinessError(
                f"Source '{source_name}' is ambiguous in Odoo."
            )

        return ids[0]

    async def find_matching_contact(
        self,
        email: str | None,
        phone: str | None,
    ):
        matched_ids = set()

        if email:
            email_ids = await self.client.call(
                model="res.partner",
                method="search",
                params={
                    "domain": [
                        ["email", "=ilike", email]
                    ],
                    "limit": 2,
                },
            )

            if len(email_ids) > 1:
                raise OdooBusinessError(
                    "Multiple Contacts match the supplied email."
                )

            matched_ids.update(email_ids)

        if phone:
            phone_ids = await self.client.call(
                model="res.partner",
                method="search",
                params={
                    "domain": [
                        "|",
                        ["phone", "=", phone],
                        ["mobile", "=", phone],
                    ],
                    "limit": 2,
                },
            )

            if len(phone_ids) > 1:
                raise OdooBusinessError(
                    "Multiple Contacts match the supplied phone."
                )

            matched_ids.update(phone_ids)

        if len(matched_ids) > 1:
            raise OdooBusinessError(
                "Email and phone match different Odoo Contacts. "
                "Manual review is required."
            )

        return next(iter(matched_ids), None)
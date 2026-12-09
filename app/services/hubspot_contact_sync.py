
from app.integrations.hubspot.client import (
    HubSpotApiError,
    HubSpotClient,
)
from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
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
]


class HubSpotContactSyncError(Exception):
    """Safe exception for HubSpot-to-Odoo Contact synchronization."""

    def __init__(
        self,
        message: str,
        retryable: bool = False,
    ):
        self.retryable = retryable
        super().__init__(message)


class HubSpotContactSyncService:

    def __init__(
        self,
        hubspot_client: HubSpotClient,
        odoo_client: OdooJson2Client,
    ):
        self.hubspot = hubspot_client
        self.odoo = odoo_client

    async def sync_contact(self, contact_id: str) -> dict:
        """Fetch the latest HubSpot Contact and upsert it into Odoo."""

        contact_id = str(contact_id).strip()

        if not contact_id or not contact_id.isdigit():
            raise HubSpotContactSyncError(
                "Invalid HubSpot Contact ID.",
                retryable=False,
            )

        # 1. Fetch the latest Contact from HubSpot.
        try:
            contact = await self.hubspot.get_contact(
                contact_id=contact_id,
                properties=CONTACT_PROPERTIES,
            )
        except HubSpotApiError as exc:
            raise HubSpotContactSyncError(
                f"HubSpot Contact request failed "
                f"(HTTP {exc.status_code}).",
                retryable=exc.retryable,
            ) from exc

        if not isinstance(contact, dict):
            raise HubSpotContactSyncError(
                "Invalid HubSpot Contact response.",
                retryable=False,
            )

        returned_id = str(contact.get("id") or "").strip()

        if returned_id != contact_id:
            raise HubSpotContactSyncError(
                "HubSpot returned an unexpected Contact ID.",
                retryable=False,
            )

        hubspot_properties = contact.get("properties")

        if not isinstance(hubspot_properties, dict):
            raise HubSpotContactSyncError(
                "HubSpot Contact properties are invalid.",
                retryable=False,
            )

        # 2. Normalize the supported HubSpot properties.
        normalized_properties = {}

        for property_name in CONTACT_PROPERTIES:
            value = hubspot_properties.get(property_name)

            if value is None:
                normalized_properties[property_name] = None
                continue

            if not isinstance(value, (str, int, float)):
                raise HubSpotContactSyncError(
                    f"Invalid HubSpot property: {property_name}.",
                    retryable=False,
                )

            normalized_properties[property_name] = str(
                value
            ).strip()

        # 3. Build the payload expected by the Odoo addon.
        payload = {
            "hubspot_contact_id": returned_id,
            "properties": normalized_properties,
        }

        # 4. Upsert the Contact in Odoo.
        try:
            result = await self.odoo.call(
                model="res.partner",
                method="middleware_upsert_hubspot_contact",
                params={
                    "payload": payload,
                },
            )
        except OdooClientError as exc:
            error_message = str(exc)

            permanent_statuses = (
                "HTTP 400",
                "HTTP 401",
                "HTTP 403",
                "HTTP 404",
            )

            retryable = not any(
                status in error_message
                for status in permanent_statuses
            )

            raise HubSpotContactSyncError(
                "Odoo Contact synchronization failed.",
                retryable=retryable,
            ) from exc

        # 5. Validate the Odoo response.
        if not isinstance(result, dict):
            raise HubSpotContactSyncError(
                "Invalid Odoo Contact synchronization response.",
                retryable=True,
            )

        if result.get("status") not in ("created", "updated"):
            raise HubSpotContactSyncError(
                "Odoo did not confirm Contact synchronization.",
                retryable=False,
            )

        if not result.get("contact_id"):
            raise HubSpotContactSyncError(
                "Odoo Contact ID is missing from the response.",
                retryable=True,
            )

        if str(result.get("hubspot_contact_id")) != returned_id:
            raise HubSpotContactSyncError(
                "Odoo returned an unexpected HubSpot Contact ID.",
                retryable=False,
            )

        # Return normalized properties for Google Sheets.
        # Do not log this result because it contains Contact data.
        return {
            "status": result["status"],
            "odoo_contact_id": result["contact_id"],
            "hubspot_contact_id": returned_id,
            "matched_by": result.get("matched_by"),
            "properties": normalized_properties,
        }

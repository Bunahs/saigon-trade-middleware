
import asyncio

from app.integrations.google_sheets.client import (
    GoogleSheetsApiError,
    GoogleSheetsClient,
)
from app.services.hubspot_contact_sync import (
    HubSpotContactSyncError,
    HubSpotContactSyncService,
)


class WebhookProcessingError(Exception):
    """Safe exception for webhook processing failures."""

    def __init__(
        self,
        message: str,
        retryable: bool = False,
    ):
        self.retryable = retryable
        super().__init__(message)


class HubSpotWebhookProcessor:

    SUPPORTED_EVENT_TYPES = {
        "contact.creation",
        "contact.propertyChange",
    }

    def __init__(
        self,
        contact_sync: HubSpotContactSyncService,
        google_sheets: GoogleSheetsClient,
    ):
        self.contact_sync = contact_sync
        self.google_sheets = google_sheets

    async def process_event(self, event: dict) -> dict:
        """Process one claimed HubSpot webhook event."""

        if not isinstance(event, dict):
            raise WebhookProcessingError(
                "Invalid webhook event.",
                retryable=False,
            )

        if event.get("provider") != "hubspot":
            raise WebhookProcessingError(
                "Unsupported webhook provider.",
                retryable=False,
            )

        payload = event.get("payload")

        if not isinstance(payload, dict):
            raise WebhookProcessingError(
                "Invalid webhook payload.",
                retryable=False,
            )

        event_id = str(payload.get("eventId") or "").strip()
        portal_id = str(payload.get("portalId") or "").strip()

        if not event_id or not portal_id:
            raise WebhookProcessingError(
                "Webhook identifiers are missing.",
                retryable=False,
            )

        try:
            attempt_number = int(event.get("attempt_count", 0))
        except (ValueError, TypeError):
            attempt_number = 0

        if attempt_number < 1:
            raise WebhookProcessingError(
                "Invalid webhook attempt number.",
                retryable=False,
            )

        # 1. Write or update the webhook log first.
        # A retry updates the existing row rather than appending another.
        try:
            await asyncio.to_thread(
                self.google_sheets.upsert_webhook_log,
                payload,
                attempt_number,
            )

        except GoogleSheetsApiError as exc:
            raise WebhookProcessingError(
                "Could not write the Google Sheets webhook log.",
                retryable=exc.retryable,
            ) from exc

        # 2. Validate the HubSpot Contact event type.
        event_type = payload.get("subscriptionType")

        if event_type not in self.SUPPORTED_EVENT_TYPES:
            raise WebhookProcessingError(
                "Unsupported HubSpot subscription type.",
                retryable=False,
            )

        # 3. Validate the Contact ID.
        object_id = str(payload.get("objectId") or "").strip()

        if not object_id or not object_id.isdigit():
            raise WebhookProcessingError(
                "Invalid HubSpot Contact objectId.",
                retryable=False,
            )

        # 4. Fetch latest HubSpot data and upsert into Odoo.
        try:
            sync_result = await self.contact_sync.sync_contact(
                object_id
            )

        except HubSpotContactSyncError as exc:
            raise WebhookProcessingError(
                "HubSpot-to-Odoo Contact synchronization failed.",
                retryable=exc.retryable,
            ) from exc

        # 5. Upsert Contact into Google Sheets.
        try:
            sheet_result = await asyncio.to_thread(
                self.google_sheets.upsert_contact,
                sync_result["hubspot_contact_id"],
                sync_result["properties"],
            )

        except GoogleSheetsApiError as exc:
            raise WebhookProcessingError(
                "Could not synchronize Contact to Google Sheets.",
                retryable=exc.retryable,
            ) from exc

        # Return metadata only. Do not log Contact properties.
        return {
            "event_id": event_id,
            "hubspot_contact_id": sync_result[
                "hubspot_contact_id"
            ],
            "odoo_contact_id": sync_result[
                "odoo_contact_id"
            ],
            "odoo_status": sync_result["status"],
            "sheets_status": sheet_result["status"],
        }

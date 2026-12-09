
import asyncio
import sys

from app.integrations.google_sheets.client import (
    GoogleSheetsApiError,
)
from app.services.hubspot_contact_sync import (
    HubSpotContactSyncError,
)
from app.services.webhook_processor import (
    HubSpotWebhookProcessor,
    WebhookProcessingError,
)


class FakeContactSync:

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.call_count = 0
        self.last_contact_id = None

    async def sync_contact(self, contact_id):
        self.call_count += 1
        self.last_contact_id = contact_id

        if self.error:
            raise self.error

        return self.result


class FakeGoogleSheets:

    def __init__(self, log_error=None, contact_error=None):
        self.log_error = log_error
        self.contact_error = contact_error
        self.log_calls = []
        self.contact_calls = []

    def upsert_webhook_log(self, event, attempt_number):
        if self.log_error:
            raise self.log_error

        self.log_calls.append({
            "event_id": event.get("eventId"),
            "attempt_number": attempt_number,
        })

        return {"status": "created"}

    def upsert_contact(self, contact_id, properties):
        if self.contact_error:
            raise self.contact_error

        self.contact_calls.append({
            "contact_id": contact_id,
            "properties": properties,
        })

        return {
            "status": "created",
            "contact_id": contact_id,
        }


def make_event(
    event_type="contact.creation",
    object_id="987654321",
    attempt=1,
):
    return {
        "provider": "hubspot",
        "event_type": event_type,
        "attempt_count": attempt,
        "payload": {
            "eventId": 123456,
            "portalId": 999999,
            "objectId": object_id,
            "subscriptionType": event_type,
            "occurredAt": 1796724000000,
            "propertyName": "email",
            "propertyValue": "test@example.invalid",
        },
    }


async def expect_error(service, event, retryable, description):
    try:
        await service.process_event(event)

    except WebhookProcessingError as exc:
        assert exc.retryable is retryable
        print(f"[PASS] {description}")

    else:
        raise AssertionError(
            f"Expected failure: {description}"
        )


async def main():
    contact_result = {
        "status": "created",
        "odoo_contact_id": 123,
        "hubspot_contact_id": "987654321",
        "matched_by": "new",
        "properties": {
            "firstname": "Middleware",
            "lastname": "Processor Test",
            "email": "test@example.invalid",
            "phone": "+84981234567",
            "company": "Saigon Trade QA",
            "lifecyclestage": "lead",
            "lastmodifieddate": "2026-12-08T10:00:00Z",
        },
    }

    # 1. Successful end-to-end orchestration with fake connectors.
    sync = FakeContactSync(result=contact_result)
    sheets = FakeGoogleSheets()

    processor = HubSpotWebhookProcessor(sync, sheets)

    result = await processor.process_event(make_event())

    assert result["event_id"] == "123456"
    assert result["hubspot_contact_id"] == "987654321"
    assert result["odoo_contact_id"] == 123
    assert result["odoo_status"] == "created"
    assert result["sheets_status"] == "created"

    assert sync.call_count == 1
    assert sync.last_contact_id == "987654321"
    assert len(sheets.log_calls) == 1
    assert len(sheets.contact_calls) == 1

    print("[PASS] Webhook-to-HubSpot-to-Odoo-to-Sheets flow.")
    print("[PASS] Webhook log written with attempt number.")
    print("[PASS] Contact written after successful Odoo sync.")

    # 2. Retry updates the same log and Contact.
    retry_event = make_event(attempt=2)

    await processor.process_event(retry_event)

    assert len(sheets.log_calls) == 2
    assert sheets.log_calls[-1]["attempt_number"] == 2
    assert len(sheets.contact_calls) == 2

    print("[PASS] Reprocessing sends the updated attempt number.")

    # 3. Unsupported subscription is permanent.
    unsupported_sheets = FakeGoogleSheets()
    unsupported_sync = FakeContactSync(result=contact_result)

    unsupported_processor = HubSpotWebhookProcessor(
        unsupported_sync,
        unsupported_sheets,
    )

    await expect_error(
        unsupported_processor,
        make_event(event_type="contact.deletion"),
        False,
        "Unsupported event rejected permanently",
    )

    assert len(unsupported_sheets.log_calls) == 1
    assert unsupported_sync.call_count == 0

    # 4. Invalid objectId is permanent.
    invalid_object_sync = FakeContactSync(
        result=contact_result
    )
    invalid_object_sheets = FakeGoogleSheets()

    invalid_object_processor = HubSpotWebhookProcessor(
        invalid_object_sync,
        invalid_object_sheets,
    )

    await expect_error(
        invalid_object_processor,
        make_event(object_id="invalid"),
        False,
        "Invalid Contact objectId rejected",
    )

    assert invalid_object_sync.call_count == 0

    # 5. HubSpot/Odoo temporary failure is retriable.
    temporary_sync = FakeContactSync(
        error=HubSpotContactSyncError(
            "Synthetic temporary failure",
            retryable=True,
        )
    )

    temporary_processor = HubSpotWebhookProcessor(
        temporary_sync,
        FakeGoogleSheets(),
    )

    await expect_error(
        temporary_processor,
        make_event(),
        True,
        "Temporary Contact synchronization failure is retryable",
    )

    # 6. Google Sheets API 429 is retriable.
    rate_limited_sheets = FakeGoogleSheets(
        contact_error=GoogleSheetsApiError(
            429,
            retryable=True,
        )
    )

    rate_limited_processor = HubSpotWebhookProcessor(
        FakeContactSync(result=contact_result),
        rate_limited_sheets,
    )

    await expect_error(
        rate_limited_processor,
        make_event(),
        True,
        "Google Sheets HTTP 429 is retryable",
    )

    # 7. Google Sheets permission failure is permanent.
    denied_sheets = FakeGoogleSheets(
        log_error=GoogleSheetsApiError(
            403,
            retryable=False,
        )
    )

    denied_processor = HubSpotWebhookProcessor(
        FakeContactSync(result=contact_result),
        denied_sheets,
    )

    await expect_error(
        denied_processor,
        make_event(),
        False,
        "Google Sheets HTTP 403 is permanent",
    )

    print("\nWebhook Processor tests: SUCCESS")
    print("External API calls: 0")
    print("Real customer records modified: 0")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (
        AssertionError,
        WebhookProcessingError,
        HubSpotContactSyncError,
        GoogleSheetsApiError,
    ) as exc:
        print(
            f"Webhook Processor test failed: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

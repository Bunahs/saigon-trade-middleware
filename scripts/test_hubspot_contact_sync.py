
import asyncio
import sys

from app.integrations.hubspot.client import HubSpotApiError
from app.integrations.odoo.client import OdooClientError
from app.services.hubspot_contact_sync import (
    HubSpotContactSyncError,
    HubSpotContactSyncService,
)


class FakeHubSpotClient:

    def __init__(self, contact=None, error=None):
        self.contact = contact
        self.error = error
        self.call_count = 0
        self.last_contact_id = None
        self.last_properties = None

    async def get_contact(self, contact_id, properties=None):
        self.call_count += 1
        self.last_contact_id = contact_id
        self.last_properties = properties

        if self.error:
            raise self.error

        return self.contact


class FakeOdooClient:

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.call_count = 0
        self.last_model = None
        self.last_method = None
        self.last_params = None

    async def call(self, model, method, params):
        self.call_count += 1
        self.last_model = model
        self.last_method = method
        self.last_params = params

        if self.error:
            raise self.error

        return self.result


async def expect_error(
    description,
    service,
    contact_id,
    expected_retryable,
):
    try:
        await service.sync_contact(contact_id)

    except HubSpotContactSyncError as exc:
        assert exc.retryable is expected_retryable, (
            f"{description}: unexpected retryable={exc.retryable}"
        )

        print(f"[PASS] {description}")

    else:
        raise AssertionError(
            f"{description}: expected an error."
        )


async def main():
    synthetic_contact = {
        "id": "987654321",
        "properties": {
            "firstname": "  Middleware ",
            "lastname": " Integration Test ",
            "email": "middleware.sync@example.invalid",
            "phone": "+84981234567",
            "mobilephone": "+84987654321",
            "company": "Saigon Trade QA",
            "website": "https://example.invalid",
            "jobtitle": "Integration Engineer",
        },
    }

    # 1. Test successful synchronization.
    hubspot = FakeHubSpotClient(
        contact=synthetic_contact,
    )

    odoo = FakeOdooClient(
        result={
            "status": "created",
            "contact_id": 123,
            "hubspot_contact_id": "987654321",
            "matched_by": "new",
        },
    )

    service = HubSpotContactSyncService(
        hubspot_client=hubspot,
        odoo_client=odoo,
    )

    result = await service.sync_contact("987654321")

    assert result["status"] == "created"
    assert result["odoo_contact_id"] == 123
    assert result["hubspot_contact_id"] == "987654321"
    assert result["matched_by"] == "new"

    assert result["properties"]["firstname"] == "Middleware"
    assert result["properties"]["lastname"] == "Integration Test"
    assert result["properties"]["email"] == (
    "middleware.sync@example.invalid"
    )
    assert result["properties"]["company"] == "Saigon Trade QA"

    assert "lifecyclestage" in result["properties"]
    assert "lastmodifieddate" in result["properties"]

    assert hubspot.call_count == 1
    assert odoo.call_count == 1

    assert odoo.last_model == "res.partner"
    assert (
        odoo.last_method
        == "middleware_upsert_hubspot_contact"
    )

    payload = odoo.last_params["payload"]

    assert payload["hubspot_contact_id"] == "987654321"
    assert payload["properties"]["firstname"] == "Middleware"
    assert payload["properties"]["lastname"] == "Integration Test"
    assert payload["properties"]["email"] == (
        "middleware.sync@example.invalid"
    )
    assert payload["properties"]["company"] == "Saigon Trade QA"

    print("[PASS] Successful HubSpot-to-Odoo orchestration.")
    print("[PASS] Contact properties normalized correctly.")
    print("[PASS] Correct Odoo JSON-2 method and payload.")

    # 2. Test invalid Contact ID.
    invalid_hubspot = FakeHubSpotClient()
    invalid_odoo = FakeOdooClient()

    invalid_service = HubSpotContactSyncService(
        hubspot_client=invalid_hubspot,
        odoo_client=invalid_odoo,
    )

    await expect_error(
        "Invalid Contact ID rejected",
        invalid_service,
        "../invalid-id",
        False,
    )

    assert invalid_hubspot.call_count == 0
    assert invalid_odoo.call_count == 0

    # 3. Test retryable HubSpot error.
    rate_limited_service = HubSpotContactSyncService(
        hubspot_client=FakeHubSpotClient(
            error=HubSpotApiError(429, retryable=True)
        ),
        odoo_client=FakeOdooClient(),
    )

    await expect_error(
        "HubSpot HTTP 429 classified as retryable",
        rate_limited_service,
        "987654321",
        True,
    )

    # 4. Test permanent HubSpot error.
    missing_contact_service = HubSpotContactSyncService(
        hubspot_client=FakeHubSpotClient(
            error=HubSpotApiError(404, retryable=False)
        ),
        odoo_client=FakeOdooClient(),
    )

    await expect_error(
        "HubSpot HTTP 404 classified as permanent",
        missing_contact_service,
        "987654321",
        False,
    )

    # 5. Test Odoo permission error.
    permission_service = HubSpotContactSyncService(
        hubspot_client=FakeHubSpotClient(
            contact=synthetic_contact
        ),
        odoo_client=FakeOdooClient(
            error=OdooClientError(
                "Odoo denied access (HTTP 403)."
            )
        ),
    )

    await expect_error(
        "Odoo HTTP 403 classified as permanent",
        permission_service,
        "987654321",
        False,
    )

    # 6. Test temporary Odoo connectivity error.
    connection_service = HubSpotContactSyncService(
        hubspot_client=FakeHubSpotClient(
            contact=synthetic_contact
        ),
        odoo_client=FakeOdooClient(
            error=OdooClientError(
                "Cannot connect to Odoo server."
            )
        ),
    )

    await expect_error(
        "Odoo connection failure classified as retryable",
        connection_service,
        "987654321",
        True,
    )

    # 7. Test unexpected Odoo result.
    invalid_result_service = HubSpotContactSyncService(
        hubspot_client=FakeHubSpotClient(
            contact=synthetic_contact
        ),
        odoo_client=FakeOdooClient(
            result={"status": "unexpected"}
        ),
    )

    await expect_error(
        "Unexpected Odoo response rejected",
        invalid_result_service,
        "987654321",
        False,
    )

    print("\nHubSpot Contact Sync service tests: SUCCESS")
    print("External API calls: 0")
    print("Real Odoo records modified: 0")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (
        AssertionError,
        HubSpotContactSyncError,
        HubSpotApiError,
        OdooClientError,
    ) as exc:
        print(
            f"HubSpot Contact Sync test failed: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

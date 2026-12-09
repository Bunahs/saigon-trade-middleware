
import sys

from app.integrations.google_sheets.client import (
    CONTACT_HEADERS,
    WEBHOOK_LOG_HEADERS,
    GoogleSheetsClient,
)


class FakeGoogleSheetsClient(GoogleSheetsClient):

    def __init__(self):
        self._verified_worksheets = set()

        self.rows = {
            "Contacts": [],
            "Webhook Logs": [],
        }

        self.append_count = 0
        self.update_count = 0

    def get_values(self, a1_range):
        if a1_range == "'Contacts'!1:1":
            return [CONTACT_HEADERS]

        if a1_range == "'Webhook Logs'!1:1":
            return [WEBHOOK_LOG_HEADERS]

        if a1_range == "'Contacts'!A2:A":
            return [[row[0]] for row in self.rows["Contacts"]]

        if a1_range == "'Webhook Logs'!A2:H":
            return [row[:] for row in self.rows["Webhook Logs"]]

        for worksheet in ["Contacts", "Webhook Logs"]:
            prefix = f"'{worksheet}'!A"

            if a1_range.startswith(prefix):
                row_number = int(
                    a1_range[len(prefix):].split(":")[0]
                )

                index = row_number - 2

                if index < len(self.rows[worksheet]):
                    return [self.rows[worksheet][index][:]]

                return []

        raise AssertionError(f"Unexpected range: {a1_range}")

    def append_row(self, a1_range, values):
        worksheet = (
            "Contacts"
            if a1_range.startswith("'Contacts'")
            else "Webhook Logs"
        )

        self.rows[worksheet].append(values[:])
        self.append_count += 1

    def update_row(self, a1_range, values):
        worksheet = (
            "Contacts"
            if a1_range.startswith("'Contacts'")
            else "Webhook Logs"
        )

        row_number = int(
            a1_range.split("!A", 1)[1].split(":", 1)[0]
        )

        index = row_number - 2

        self.rows[worksheet][index] = values[:]
        self.update_count += 1


def test_contacts(client):
    contact_id = "987654321"

    first = client.upsert_contact(
        contact_id,
        {
            "firstname": "Middleware",
            "lastname": "Test",
            "email": "qa@example.invalid",
            "phone": "",
            "mobilephone": "+84981234567",
            "company": "Saigon Trade QA",
            "lifecyclestage": "lead",
            "lastmodifieddate": "2026-12-08T10:00:00Z",
        },
    )

    assert first["status"] == "created"
    assert client.append_count == 1
    assert len(client.rows["Contacts"]) == 1

    row = client.rows["Contacts"][0]

    assert row[0] == contact_id
    assert row[1] == "Middleware"
    assert row[2] == "Test"
    assert row[4] == "+84981234567"

    print("[PASS] Contact inserted with mobile fallback.")

    # Retry with the same ID and some empty properties.
    second = client.upsert_contact(
        contact_id,
        {
            "firstname": "",
            "lastname": "",
            "email": "",
            "phone": "+84987654321",
            "company": "",
            "lifecyclestage": "customer",
        },
    )

    assert second["status"] == "updated"
    assert client.append_count == 1
    assert client.update_count == 1
    assert len(client.rows["Contacts"]) == 1

    row = client.rows["Contacts"][0]

    assert row[1] == "Middleware"
    assert row[2] == "Test"
    assert row[3] == "qa@example.invalid"
    assert row[4] == "+84987654321"
    assert row[5] == "Saigon Trade QA"
    assert row[6] == "customer"

    print("[PASS] Contact updated without duplicate rows.")
    print("[PASS] Empty properties preserve existing values.")


def test_webhook_logs(client):
    event = {
        "eventId": 123456,
        "portalId": 999999,
        "objectId": 987654321,
        "subscriptionType": "contact.propertyChange",
        "propertyName": "email",
        "propertyValue": "customer@example.invalid",
        "occurredAt": 1796724000000,
    }

    first = client.upsert_webhook_log(
        event,
        attempt_number=1,
    )

    assert first["status"] == "created"
    assert len(client.rows["Webhook Logs"]) == 1

    row = client.rows["Webhook Logs"][0]

    assert row[0] == "123456"
    assert row[6] == "999999"
    assert row[7] == "1"
    assert row[4] == "c***@example.invalid"

    print("[PASS] Webhook log inserted.")
    print("[PASS] Email value masked in webhook log.")

    second = client.upsert_webhook_log(
        event,
        attempt_number=2,
    )

    assert second["status"] == "updated"
    assert client.append_count == 2
    assert client.update_count == 2
    assert len(client.rows["Webhook Logs"]) == 1

    assert client.rows["Webhook Logs"][0][7] == "2"

    print("[PASS] Webhook retry updates existing log.")
    print("[PASS] Retry does not create duplicate log rows.")


def main():
    client = FakeGoogleSheetsClient()

    test_contacts(client)
    test_webhook_logs(client)

    print("\nGoogle Sheets Client tests: SUCCESS")
    print("External Google API calls: 0")
    print("Real spreadsheet modified: 0")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, ValueError, RuntimeError) as exc:
        print(
            f"Google Sheets Client test failed: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

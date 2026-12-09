
import secrets
import sys

from app.integrations.google_sheets.client import (
    GoogleSheetsClient,
)


def find_contact_rows(client, contact_id):
    rows = client.get_values("'Contacts'!A2:H")

    return [
        (index + 2, row)
        for index, row in enumerate(rows)
        if row and str(row[0]).strip() == contact_id
    ]


def find_webhook_rows(client, event_id, portal_id):
    rows = client.get_values("'Webhook Logs'!A2:H")

    matches = []

    for index, row in enumerate(rows):
        current_event = str(row[0]).strip() if len(row) > 0 else ""
        current_portal = str(row[6]).strip() if len(row) > 6 else ""

        if current_event == event_id and current_portal == portal_id:
            matches.append((index + 2, row))

    return matches


def main():
    contact_id = str(
        8_500_000_000_000_000_000
        + secrets.randbelow(400_000_000_000_000_000)
    )

    event_id = str(
        700_000_000
        + secrets.randbelow(200_000_000)
    )

    portal_id = "999999987"

    test_email = (
        f"sheets.qa.{secrets.token_hex(8)}@example.invalid"
    )

    contact_row_number = None
    webhook_row_number = None

    with GoogleSheetsClient.from_environment() as client:
        try:
            # Verify the worksheet headers.
            client.verify_worksheet(
                "Contacts",
                [
                    "Contact ID",
                    "First Name",
                    "Last Name",
                    "Email",
                    "Phone",
                    "Company",
                    "Lifecycle Stage",
                    "Last Modified",
                ],
            )

            client.verify_worksheet(
                "Webhook Logs",
                [
                    "Event ID",
                    "Object ID",
                    "Subscription Type",
                    "Property Name",
                    "Property Value",
                    "Occurred At",
                    "Portal ID",
                    "Attempt Number",
                ],
            )

            print("[PASS] Real worksheet headers verified.")

            # 1. Create a synthetic Contact.
            first = client.upsert_contact(
                contact_id,
                {
                    "firstname": "Middleware",
                    "lastname": "Live QA",
                    "email": test_email,
                    "phone": "+84990001111",
                    "company": "Saigon Trade QA",
                    "lifecyclestage": "lead",
                    "lastmodifieddate": "2026-12-08T10:00:00Z",
                },
            )

            assert first["status"] == "created"

            rows = find_contact_rows(client, contact_id)

            assert len(rows) == 1

            contact_row_number = rows[0][0]
            contact_row = rows[0][1]

            assert contact_row[1] == "Middleware"
            assert contact_row[3] == test_email
            assert contact_row[4] == "+84990001111"

            print("[PASS] Synthetic Contact inserted.")

            # 2. Update the same Contact, preserving empty fields.
            second = client.upsert_contact(
                contact_id,
                {
                    "firstname": "",
                    "lastname": "",
                    "email": "",
                    "phone": "+84990002222",
                    "company": "Saigon Trade QA Updated",
                    "lifecyclestage": "customer",
                    "lastmodifieddate": "2026-12-08T11:00:00Z",
                },
            )

            assert second["status"] == "updated"

            rows = find_contact_rows(client, contact_id)

            assert len(rows) == 1

            contact_row_number = rows[0][0]
            contact_row = rows[0][1]

            assert contact_row[3] == test_email
            assert contact_row[4] == "+84990002222"
            assert contact_row[5] == "Saigon Trade QA Updated"
            assert contact_row[6] == "customer"

            print("[PASS] Contact updated without duplicate rows.")
            print("[PASS] Empty values preserved existing data.")

            # 3. Create a synthetic Webhook Log.
            event = {
                "eventId": event_id,
                "portalId": portal_id,
                "objectId": contact_id,
                "subscriptionType": "contact.propertyChange",
                "propertyName": "email",
                "propertyValue": test_email,
                "occurredAt": 1796724000000,
            }

            first_log = client.upsert_webhook_log(
                event,
                attempt_number=1,
            )

            assert first_log["status"] == "created"

            rows = find_webhook_rows(
                client,
                event_id,
                portal_id,
            )

            assert len(rows) == 1

            webhook_row_number = rows[0][0]
            webhook_row = rows[0][1]

            expected_mask = (
                test_email[:1]
                + "***@"
                + test_email.split("@", 1)[1]
            )

            assert webhook_row[4] == expected_mask
            assert webhook_row[7] == "1"

            print("[PASS] Synthetic Webhook Log inserted.")
            print("[PASS] Email masked in Webhook Logs.")

            # 4. Retry the same log.
            second_log = client.upsert_webhook_log(
                event,
                attempt_number=2,
            )

            assert second_log["status"] == "updated"

            rows = find_webhook_rows(
                client,
                event_id,
                portal_id,
            )

            assert len(rows) == 1
            assert rows[0][1][7] == "2"

            webhook_row_number = rows[0][0]

            print("[PASS] Webhook retry updated existing row.")
            print("[PASS] No duplicate Webhook Log created.")

        finally:
            # Clear only the two synthetic test rows.
            cleanup_errors = []

            try:
                contact_rows = find_contact_rows(
                    client,
                    contact_id,
                )

                for row_number, _ in contact_rows:
                    client.clear_values(
                        f"'Contacts'!A{row_number}:H{row_number}"
                    )

                print("[CLEANUP] Synthetic Contact rows cleared.")

            except Exception as exc:
                cleanup_errors.append(
                    f"Contacts cleanup: {type(exc).__name__}"
                )

            try:
                webhook_rows = find_webhook_rows(
                    client,
                    event_id,
                    portal_id,
                )

                for row_number, _ in webhook_rows:
                    client.clear_values(
                        f"'Webhook Logs'!A{row_number}:H{row_number}"
                    )

                print("[CLEANUP] Synthetic Webhook Log rows cleared.")

            except Exception as exc:
                cleanup_errors.append(
                    f"Webhook Logs cleanup: {type(exc).__name__}"
                )

            if cleanup_errors:
                print("[CLEANUP WARNING] " + "; ".join(cleanup_errors))
                raise RuntimeError(
                    "Synthetic test data cleanup was incomplete."
                )

    print("\nGoogle Sheets live integration test: SUCCESS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            f"Google Sheets live test failed: {type(exc).__name__}",
            file=sys.stderr,
        )
        sys.exit(1)

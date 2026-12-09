
import os
from pathlib import Path
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account


BASE_URL = "https://sheets.googleapis.com/v4/spreadsheets"

CONTACT_HEADERS = [
    "Contact ID",
    "First Name",
    "Last Name",
    "Email",
    "Phone",
    "Company",
    "Lifecycle Stage",
    "Last Modified",
]

WEBHOOK_LOG_HEADERS = [
    "Event ID",
    "Object ID",
    "Subscription Type",
    "Property Name",
    "Property Value",
    "Occurred At",
    "Portal ID",
    "Attempt Number",
]


class GoogleSheetsApiError(Exception):
    """Safe exception for Google Sheets API failures."""

    def __init__(self, status_code: int, retryable: bool = False):
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(
            f"Google Sheets API request failed (HTTP {status_code})."
        )


class GoogleSheetsClient:

    def __init__(
        self,
        spreadsheet_id: str,
        credentials_path: str,
        timeout: float = 20.0,
    ):
        if not spreadsheet_id:
            raise ValueError("Spreadsheet ID is required.")

        credentials = service_account.Credentials.from_service_account_file(
            credentials_path,
            scopes=[
                "https://www.googleapis.com/auth/spreadsheets"
            ],
        )

        self.spreadsheet_id = spreadsheet_id
        self.timeout = timeout
        self._session = AuthorizedSession(credentials)
        self._verified_worksheets = set()

    @classmethod
    def from_environment(cls):
        credentials_path = os.getenv(
            "GOOGLE_CREDENTIALS_FILE",
            "",
        ).strip()

        spreadsheet_id = os.getenv(
            "GOOGLE_SHEET_ID",
            "",
        ).strip()

        if not credentials_path or not spreadsheet_id:
            raise RuntimeError(
                "Google Sheets configuration is missing."
            )

        if not Path(credentials_path).is_file():
            raise RuntimeError(
                "Google credentials file is unavailable."
            )

        return cls(
            spreadsheet_id=spreadsheet_id,
            credentials_path=credentials_path,
        )

    def _url(self, a1_range: str, append: bool = False) -> str:
        spreadsheet_id = quote(
            self.spreadsheet_id,
            safe="",
        )

        encoded_range = quote(
            a1_range,
            safe="!':",
        )

        url = (
            f"{BASE_URL}/{spreadsheet_id}/values/"
            f"{encoded_range}"
        )

        if append:
            url += ":append"

        return url

    def _request(self, method: str, url: str, **kwargs):
        kwargs.setdefault("timeout", self.timeout)

        try:
            response = self._session.request(
                method,
                url,
                **kwargs,
            )

        except requests.Timeout:
            raise GoogleSheetsApiError(
                408,
                retryable=True,
            )

        except requests.RequestException:
            raise GoogleSheetsApiError(
                503,
                retryable=True,
            )

        status = response.status_code

        if status == 429:
            raise GoogleSheetsApiError(
                status,
                retryable=True,
            )

        if status >= 500:
            raise GoogleSheetsApiError(
                status,
                retryable=True,
            )

        if status >= 400:
            raise GoogleSheetsApiError(status)

        try:
            data = response.json()
        except ValueError:
            raise GoogleSheetsApiError(
                502,
                retryable=True,
            )

        if not isinstance(data, dict):
            raise GoogleSheetsApiError(
                502,
                retryable=True,
            )

        return data

    def get_values(self, a1_range: str) -> list:
        result = self._request(
            "GET",
            self._url(a1_range),
            params={
                "majorDimension": "ROWS",
            },
        )

        values = result.get("values", [])

        if not isinstance(values, list):
            raise GoogleSheetsApiError(
                502,
                retryable=True,
            )

        return values

    def update_row(
        self,
        a1_range: str,
        values: list,
    ) -> None:
        self._request(
            "PUT",
            self._url(a1_range),
            params={
                "valueInputOption": "RAW",
            },
            json={
                "majorDimension": "ROWS",
                "values": [values],
            },
        )

    def append_row(
        self,
        a1_range: str,
        values: list,
    ) -> None:
        self._request(
            "POST",
            self._url(a1_range, append=True),
            params={
                "valueInputOption": "RAW",
                "insertDataOption": "INSERT_ROWS",
                "includeValuesInResponse": "false",
            },
            json={
                "majorDimension": "ROWS",
                "values": [values],
            },
        )

    def verify_worksheet(
        self,
        worksheet: str,
        expected_headers: list,
    ) -> None:
        if worksheet in self._verified_worksheets:
            return

        rows = self.get_values(
            f"'{worksheet}'!1:1"
        )

        actual_headers = rows[0] if rows else []

        if actual_headers != expected_headers:
            raise GoogleSheetsApiError(
                400,
                retryable=False,
            )

        self._verified_worksheets.add(worksheet)

    @staticmethod
    def _cell(value) -> str:
        if value is None:
            return ""

        if not isinstance(value, (str, int, float)):
            raise ValueError("Invalid Google Sheets cell value.")

        return str(value).strip()

    def upsert_contact(
        self,
        hubspot_contact_id: str,
        properties: dict,
    ) -> dict:
        """Insert or update one Contact by HubSpot Contact ID."""

        contact_id = self._cell(hubspot_contact_id)

        if not contact_id or not contact_id.isdigit():
            raise ValueError("Invalid HubSpot Contact ID.")

        if not isinstance(properties, dict):
            raise ValueError("Contact properties must be an object.")

        self.verify_worksheet(
            "Contacts",
            CONTACT_HEADERS,
        )

        incoming = [
            contact_id,
            self._cell(properties.get("firstname")),
            self._cell(properties.get("lastname")),
            self._cell(properties.get("email")),
            self._cell(
    		properties.get("phone")
    		or properties.get("mobilephone")
	    ),
            self._cell(properties.get("company")),
            self._cell(properties.get("lifecyclestage")),
            self._cell(properties.get("lastmodifieddate")),
        ]

        # Locate the existing Contact ID in column A.
        id_rows = self.get_values(
            "'Contacts'!A2:A"
        )

        matching_rows = [
            index + 2
            for index, row in enumerate(id_rows)
            if row and str(row[0]).strip() == contact_id
        ]

        if len(matching_rows) > 1:
            raise GoogleSheetsApiError(
                409,
                retryable=False,
            )

        if not matching_rows:
            self.append_row(
                "'Contacts'!A:H",
                incoming,
            )

            return {
                "status": "created",
                "contact_id": contact_id,
            }

        row_number = matching_rows[0]

        existing_rows = self.get_values(
            f"'Contacts'!A{row_number}:H{row_number}"
        )

        existing = (
            existing_rows[0]
            if existing_rows
            else []
        )

        existing = (
            existing + [""] * len(CONTACT_HEADERS)
        )[:len(CONTACT_HEADERS)]

        # Preserve existing values when HubSpot sends empty data.
        merged = [contact_id]

        for index in range(1, len(incoming)):
            new_value = incoming[index]
            old_value = existing[index]

            merged.append(
                new_value if new_value else old_value
            )

        self.update_row(
            f"'Contacts'!A{row_number}:H{row_number}",
            merged,
        )

        return {
            "status": "updated",
            "contact_id": contact_id,
            "row_number": row_number,
        }

    @staticmethod
    def _mask_property_value(
        property_name: str,
        value,
    ) -> str:
        value = "" if value is None else str(value)

        if property_name == "email" and "@" in value:
            local, domain = value.split("@", 1)

            if not local:
                return "***@" + domain

            return local[:1] + "***@" + domain

        if property_name in ("phone", "mobilephone"):
            if len(value) <= 4:
                return "***"

            return "***" + value[-4:]

        return value

    def upsert_webhook_log(
        self,
        event: dict,
        attempt_number: int,
    ) -> dict:
        """Insert or update one webhook log by Portal ID and Event ID."""

        if not isinstance(event, dict):
            raise ValueError("Webhook event must be an object.")

        event_id = self._cell(event.get("eventId"))
        portal_id = self._cell(event.get("portalId"))

        if not event_id or not portal_id:
            raise ValueError("Webhook identifiers are required.")

        if attempt_number < 1:
            raise ValueError("Invalid worker attempt number.")

        self.verify_worksheet(
            "Webhook Logs",
            WEBHOOK_LOG_HEADERS,
        )

        property_name = self._cell(
            event.get("propertyName")
        )

        property_value = self._mask_property_value(
            property_name,
            event.get("propertyValue"),
        )

        incoming = [
            event_id,
            self._cell(event.get("objectId")),
            self._cell(event.get("subscriptionType")),
            property_name,
            property_value,
            self._cell(event.get("occurredAt")),
            portal_id,
            str(attempt_number),
        ]

        # Read existing log identifiers.
        existing_rows = self.get_values(
            "'Webhook Logs'!A2:H"
        )

        matching_rows = []

        for index, row in enumerate(existing_rows):
            current_event_id = (
                str(row[0]).strip()
                if len(row) > 0
                else ""
            )

            current_portal_id = (
                str(row[6]).strip()
                if len(row) > 6
                else ""
            )

            if (
                current_event_id == event_id
                and current_portal_id == portal_id
            ):
                matching_rows.append(index + 2)

        if len(matching_rows) > 1:
            raise GoogleSheetsApiError(
                409,
                retryable=False,
            )

        if not matching_rows:
            self.append_row(
                "'Webhook Logs'!A:H",
                incoming,
            )

            return {
                "status": "created",
                "event_id": event_id,
            }

        row_number = matching_rows[0]

        self.update_row(
            f"'Webhook Logs'!A{row_number}:H{row_number}",
            incoming,
        )

        return {
            "status": "updated",
            "event_id": event_id,
            "row_number": row_number,
        }

    def clear_values(self, a1_range: str) -> None:
        """Clear cell values in a specified range without deleting rows."""
        self._request(
            "POST",
            self._url(a1_range) + ":clear",
            json={},
        )

    def close(self):
        self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


import os
import sys
from pathlib import Path
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account


def main():
    credentials_path = os.getenv("GOOGLE_CREDENTIALS_FILE")
    spreadsheet_id = os.getenv("GOOGLE_SHEET_ID")

    if not credentials_path or not spreadsheet_id:
        raise RuntimeError("Google Sheets configuration is missing.")

    if not Path(credentials_path).is_file():
        raise RuntimeError("Google credentials file is unavailable.")

    credentials = service_account.Credentials.from_service_account_file(
        credentials_path,
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )

    session = AuthorizedSession(credentials)

    try:
        for worksheet in ["Contacts", "Webhook Logs"]:
            escaped_range = quote(f"'{worksheet}'!1:1", safe="!:'")
            url = (
                "https://sheets.googleapis.com/v4/spreadsheets/"
                f"{quote(spreadsheet_id, safe='')}/values/{escaped_range}"
            )

            response = session.get(url, timeout=20)

            if response.status_code != 200:
                print(
                    f"{worksheet}: FAILED "
                    f"(HTTP {response.status_code})"
                )
                sys.exit(1)

            rows = response.json().get("values", [])
            headers = rows[0] if rows else []

            print(f"\n===== {worksheet} =====")

            if not headers:
                print("No header row found.")
                continue

            for index, header in enumerate(headers):
                print(f"{index + 1}. {header}")

        print("\nGoogle Sheets header inspection: SUCCESS")
        print("Operation: READ ONLY")

    finally:
        session.close()


if __name__ == "__main__":
    main()

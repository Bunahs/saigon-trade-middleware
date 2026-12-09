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
        scopes=[
            "https://www.googleapis.com/auth/spreadsheets"
        ],
    )

    session = AuthorizedSession(credentials)

    url = (
        "https://sheets.googleapis.com/v4/spreadsheets/"
        f"{quote(spreadsheet_id, safe='')}"
        "?fields=properties.title,sheets.properties"
    )

    try:
        response = session.get(url, timeout=20)
    except requests.RequestException:
        print("Google Sheets API: NETWORK ERROR")
        sys.exit(1)
    finally:
        session.close()

    if response.status_code != 200:
        print(
            f"Google Sheets API: FAILED "
            f"(HTTP {response.status_code})"
        )

        if response.status_code == 403:
            print(
                "Check whether Google Sheets API is enabled "
                "and the service account has spreadsheet access."
            )
        elif response.status_code == 404:
            print(
                "Spreadsheet was not found or is not accessible."
            )
        elif response.status_code == 401:
            print("Google authentication was rejected.")

        sys.exit(1)

    data = response.json()

    title = data.get("properties", {}).get("title")

    worksheets = [
        item.get("properties", {}).get("title")
        for item in data.get("sheets", [])
    ]

    if not title:
        raise RuntimeError("Spreadsheet title was not returned.")

    print("Google Sheets API: SUCCESS")
    print(f"Spreadsheet: {title}")
    print(f"Worksheets found: {len(worksheets)}")

    for name in worksheets:
        print(f"- {name}")

    print("Operation: READ ONLY")


if __name__ == "__main__":
    main()
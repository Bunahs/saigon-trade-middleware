import os
import sys
from pathlib import Path
from urllib.parse import quote

import httpx


PROPERTIES = [
    "firstname",
    "lastname",
    "email",
    "phone",
    "company",
    "lifecyclestage",
    "lastmodifieddate",
]


def check_response(response, operation):
    if response.status_code == 401:
        print(f"{operation}: AUTHENTICATION FAILED (401)")
        sys.exit(1)

    if response.status_code == 403:
        print(f"{operation}: ACCESS DENIED (403)")
        sys.exit(1)

    if response.status_code == 429:
        print(f"{operation}: RATE LIMITED (429)")
        sys.exit(1)

    if response.status_code >= 400:
        print(f"{operation}: FAILED ({response.status_code})")
        print("Response body intentionally not displayed.")
        sys.exit(1)


def main():
    secret_path = os.getenv("HUBSPOT_ACCESS_TOKEN_FILE")
    api_version = os.getenv(
        "HUBSPOT_API_VERSION",
        "2026-09",
    ).strip()

    if not secret_path:
        raise RuntimeError("HubSpot token configuration is missing.")

    token = Path(secret_path).read_text(
        encoding="utf-8"
    ).strip()

    if not token:
        raise RuntimeError("HubSpot token secret is empty.")

    base_url = (
        "https://api.hubapi.com/"
        f"crm/objects/{api_version}/contacts"
    )

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    try:
        with httpx.Client(timeout=20) as client:

            # 1. List at most one Contact.
            list_response = client.get(
                base_url,
                headers=headers,
                params={
                    "limit": 1,
                    "properties": ",".join(PROPERTIES),
                },
            )

            check_response(
                list_response,
                "HubSpot Contact list",
            )

            records = list_response.json().get("results", [])

            print(f"HubSpot API version: {api_version}")
            print("Contact list endpoint: SUCCESS")
            print(f"Records returned: {len(records)}")

            if not records:
                print("No Contact available for detail test.")
                return

            contact_id = str(records[0].get("id", ""))

            if not contact_id:
                raise RuntimeError("Contact ID missing.")

            # 2. Retrieve the Contact by ID.
            detail_response = client.get(
                f"{base_url}/{quote(contact_id, safe='')}",
                headers=headers,
                params={
                    "properties": ",".join(PROPERTIES),
                },
            )

            check_response(
                detail_response,
                "HubSpot Contact detail",
            )

            detail = detail_response.json()
            returned_properties = detail.get("properties", {})

            print("Contact detail endpoint: SUCCESS")
            print(
                "Properties returned: "
                + ", ".join(sorted(returned_properties.keys()))
            )
            print("Contact values: NOT DISPLAYED")
            print("Operation: READ ONLY")

    except httpx.TimeoutException:
        print("HubSpot API: TIMEOUT")
        sys.exit(1)

    except httpx.RequestError:
        print("HubSpot API: NETWORK ERROR")
        sys.exit(1)

    finally:
        token = None


if __name__ == "__main__":
    main()
import os
import sys
from pathlib import Path

import httpx


def main():
    base_url = os.getenv("ODOO_URL", "").rstrip("/")
    database = os.getenv("ODOO_DB", "")
    secret_path = os.getenv("ODOO_API_KEY_FILE", "")

    if not base_url or not database or not secret_path:
        raise RuntimeError("Missing Odoo configuration.")

    api_key = Path(secret_path).read_text(
        encoding="utf-8"
    ).strip()

    if not api_key:
        raise RuntimeError("Odoo API key is empty.")

    url = f"{base_url}/json/2/crm.lead/middleware_create_deal"

    response = httpx.post(
        url,
        headers={
            "Authorization": f"bearer {api_key}",
            "X-Odoo-Database": database,
            "Content-Type": "application/json",
            "User-Agent": "saigon-trade-middleware/0.1.0",
        },
        json={
            "idempotency_key": "",
            "payload": {},
        },
        timeout=15,
    )

    try:
        result = response.json()
    except ValueError:
        result = {}

    message = str(result.get("message", ""))
    error_type = str(result.get("name", ""))

    if response.status_code >= 400 and "Invalid idempotency key" in message:
        print("Custom Odoo method: REGISTERED")
        print("Method execution: SUCCESS")
        print("Validation: INVALID TEST KEY REJECTED")
        print("Database writes: NONE")
        return

    if response.status_code >= 400:
        print("Custom method probe: FAILED")
        print(f"HTTP status: {response.status_code}")
        print(f"Odoo error type: {error_type or 'Unknown'}")
        print(f"Odoo error message: {message[:300]}")
        sys.exit(1)

    print("Unexpected response: invalid test request was not rejected.")
    sys.exit(1)


if __name__ == "__main__":
    main()
import os
import re
from pathlib import Path
from urllib.parse import quote

import httpx


class HubSpotApiError(Exception):
    """Safe exception for HubSpot API failures."""

    def __init__(self, status_code: int, retryable: bool = False):
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(
            f"HubSpot API request failed (HTTP {status_code})."
        )


class HubSpotClient:

    def __init__(
        self,
        access_token: str,
        api_version: str = "2026-09",
        timeout: float = 20.0,
    ):
        if not re.fullmatch(r"\d{4}-\d{2}", api_version):
            raise ValueError("Invalid HubSpot API version.")

        self.api_version = api_version

        self._contacts_url = (
            f"/crm/objects/{api_version}/contacts"
        )

        self._http = httpx.AsyncClient(
            base_url="https://api.hubapi.com",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "User-Agent": "saigon-trade-middleware/0.1.0",
            },
            timeout=httpx.Timeout(timeout),
        )

    @classmethod
    def from_environment(cls):
        secret_path = os.getenv(
            "HUBSPOT_ACCESS_TOKEN_FILE",
            "",
        ).strip()

        api_version = os.getenv(
            "HUBSPOT_API_VERSION",
            "2026-09",
        ).strip()

        if not secret_path:
            raise RuntimeError(
                "HubSpot token configuration is missing."
            )

        try:
            token = Path(secret_path).read_text(
                encoding="utf-8"
            ).strip()
        except OSError:
            raise RuntimeError(
                "HubSpot token secret is unavailable."
            )

        if not token:
            raise RuntimeError(
                "HubSpot token secret is empty."
            )

        return cls(
            access_token=token,
            api_version=api_version,
        )

    async def _request(self, method: str, path: str, **kwargs):
        try:
            response = await self._http.request(
                method,
                path,
                **kwargs,
            )

        except httpx.TimeoutException:
            raise HubSpotApiError(408, retryable=True)

        except httpx.RequestError:
            raise HubSpotApiError(503, retryable=True)

        status = response.status_code

        if status == 401:
            raise HubSpotApiError(401)

        if status == 403:
            raise HubSpotApiError(403)

        if status == 404:
            raise HubSpotApiError(404)

        if status == 429:
            raise HubSpotApiError(429, retryable=True)

        if status >= 500:
            raise HubSpotApiError(status, retryable=True)

        if status >= 400:
            raise HubSpotApiError(status)

        try:
            data = response.json()
        except ValueError:
            raise HubSpotApiError(502)

        if not isinstance(data, dict):
            raise HubSpotApiError(502)

        return data

    async def list_contacts(
        self,
        limit: int = 1,
        properties: list[str] | None = None,
    ):
        if not 1 <= limit <= 100:
            raise ValueError("Contact limit must be between 1 and 100.")

        params = {"limit": limit}

        if properties:
            params["properties"] = ",".join(properties)

        result = await self._request(
            "GET",
            self._contacts_url,
            params=params,
        )

        records = result.get("results")

        if not isinstance(records, list):
            raise HubSpotApiError(502)

        return records

    async def get_contact(
        self,
        contact_id: str,
        properties: list[str] | None = None,
    ):
        contact_id = str(contact_id).strip()

        if not contact_id or not contact_id.isdigit():
            raise ValueError("Invalid HubSpot Contact ID.")

        params = {}

        if properties:
            params["properties"] = ",".join(properties)

        result = await self._request(
            "GET",
            f"{self._contacts_url}/{quote(contact_id, safe='')}",
            params=params,
        )

        if not result.get("id"):
            raise HubSpotApiError(502)

        return result

    async def close(self):
        await self._http.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.close()
import os
from pathlib import Path

import httpx


class OdooClientError(Exception):
    """Safe error raised by the Odoo integration client."""


class OdooJson2Client:

    def __init__(
        self,
        base_url: str,
        database: str,
        api_key: str,
        timeout: float = 15.0,
    ):
        self.database = database

        self._http = httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}/json/2",
            headers={
                "Authorization": f"bearer {api_key}",
                "X-Odoo-Database": database,
                "Content-Type": "application/json",
                "User-Agent": "saigon-trade-middleware/0.1.0",
            },
            timeout=httpx.Timeout(timeout),
        )

    @classmethod
    def from_environment(cls):
        base_url = os.getenv("ODOO_URL", "").strip()
        database = os.getenv("ODOO_DB", "").strip()
        secret_path = os.getenv("ODOO_API_KEY_FILE", "").strip()

        try:
            timeout = float(
                os.getenv("ODOO_TIMEOUT_SECONDS", "15")
            )
        except ValueError:
            raise OdooClientError("Invalid Odoo timeout configuration.")

        if not base_url or not database or not secret_path:
            raise OdooClientError(
                "Missing Odoo connection configuration."
            )

        try:
            api_key = Path(secret_path).read_text(
                encoding="utf-8"
            ).strip()
        except OSError:
            raise OdooClientError(
                "Odoo API Key secret file is unavailable."
            )

        if not api_key:
            raise OdooClientError("Odoo API Key secret is empty.")

        return cls(
            base_url=base_url,
            database=database,
            api_key=api_key,
            timeout=timeout,
        )

    async def call(self, model: str, method: str, params: dict):
        try:
            response = await self._http.post(
                f"/{model}/{method}",
                json=params,
            )

        except httpx.TimeoutException:
            raise OdooClientError(
                "Odoo request timed out."
            )

        except httpx.RequestError:
            raise OdooClientError(
                "Cannot connect to Odoo server."
            )

        if response.status_code == 401:
            raise OdooClientError(
                "Odoo rejected authentication (HTTP 401)."
            )

        if response.status_code == 403:
            raise OdooClientError(
                "Odoo denied access (HTTP 403)."
            )

        if response.status_code >= 400:
            raise OdooClientError(
                f"Odoo returned HTTP {response.status_code}."
            )

        try:
            return response.json()
        except ValueError:
            raise OdooClientError(
                "Odoo returned an invalid JSON response."
            )

    async def close(self):
        await self._http.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.close()
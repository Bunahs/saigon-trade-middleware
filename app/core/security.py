import hmac
import os
from pathlib import Path

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader


api_key_scheme = APIKeyHeader(
    name="X-API-Key",
    scheme_name="MiddlewareApiKey",
    auto_error=False,
)


async def require_client_api_key(
    api_key: str | None = Security(api_key_scheme),
) -> None:
    secret_path = os.getenv("MIDDLEWARE_API_KEY_FILE")

    if not secret_path:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is not configured.",
        )

    try:
        expected_key = Path(secret_path).read_text(
            encoding="utf-8"
        ).strip()
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is unavailable.",
        )

    if not expected_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is unavailable.",
        )

    if not api_key or not hmac.compare_digest(
        api_key,
        expected_key,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )
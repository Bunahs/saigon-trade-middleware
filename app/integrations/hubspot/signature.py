import base64
import hashlib
import hmac
import os
import re
import time

from pathlib import Path
from urllib.parse import urlsplit


MAX_TIMESTAMP_AGE_MS = 300_000

URL_ENCODED_CHARS = {
    "%3A": ":",
    "%2F": "/",
    "%3F": "?",
    "%40": "@",
    "%21": "!",
    "%24": "$",
    "%27": "'",
    "%28": "(",
    "%29": ")",
    "%2A": "*",
    "%2C": ",",
    "%3B": ";",
}

URL_DECODE_PATTERN = re.compile(
    "|".join(re.escape(key) for key in URL_ENCODED_CHARS),
    re.IGNORECASE,
)


def normalize_hubspot_uri(uri: str) -> str:
    """Normalize only HubSpot's specified encoded query characters."""

    uri = uri.split("#", 1)[0]

    query_position = uri.find("?")

    if query_position == -1:
        return uri

    path = uri[:query_position + 1]
    query = uri[query_position + 1:]

    query = URL_DECODE_PATTERN.sub(
        lambda match: URL_ENCODED_CHARS[
            match.group(0).upper()
        ],
        query,
    )

    return path + query


def verify_signature_v3(
    client_secret: str,
    public_url: str,
    request_method: str,
    query_string: bytes,
    request_body: bytes,
    received_signature: str,
    timestamp: str,
    now_ms: int | None = None,
) -> bool:
    """Verify a HubSpot Webhook Signature v3."""

    if not all([
        client_secret,
        public_url,
        request_method,
        received_signature,
        timestamp,
    ]):
        return False

    if not isinstance(request_body, bytes):
        return False

    if not isinstance(query_string, bytes):
        return False

    try:
        if not re.fullmatch(r"[0-9]{1,16}", timestamp):
            return False

        timestamp_ms = int(timestamp)

        current_time_ms = (
            now_ms if now_ms is not None
            else int(time.time() * 1000)
        )

        # Reject stale requests and timestamps too far in the future.
        if abs(current_time_ms - timestamp_ms) > MAX_TIMESTAMP_AGE_MS:
            return False

        uri_parts = urlsplit(public_url)

        if (
            uri_parts.scheme != "https"
            or not uri_parts.netloc
            or uri_parts.query
            or uri_parts.fragment
            or uri_parts.username
            or uri_parts.password
        ):
            return False

        if query_string:
            raw_query = query_string.decode("ascii", errors="strict")
            request_uri = f"{public_url}?{raw_query}"
        else:
            request_uri = public_url

        request_uri = normalize_hubspot_uri(request_uri)

        body_text = request_body.decode("utf-8", errors="strict")

        source_string = (
            request_method.upper()
            + request_uri
            + body_text
            + timestamp
        )

        digest = hmac.new(
            client_secret.encode("utf-8"),
            source_string.encode("utf-8"),
            hashlib.sha256,
        ).digest()

        expected_signature = base64.b64encode(
            digest
        ).decode("ascii")

        return hmac.compare_digest(
            expected_signature,
            received_signature,
        )

    except (ValueError, TypeError, UnicodeError, OverflowError):
        return False


class HubSpotSignatureVerifier:

    def __init__(
        self,
        client_secret: str,
        public_url: str,
    ):
        parts = urlsplit(public_url)

        if not client_secret:
            raise ValueError("HubSpot Client Secret is required.")

        if (
            parts.scheme != "https"
            or not parts.netloc
            or parts.query
            or parts.fragment
            or parts.username
            or parts.password
        ):
            raise ValueError(
                "A valid HTTPS webhook public URL is required."
            )

        self._client_secret = client_secret
        self._public_url = public_url

    @classmethod
    def from_environment(cls):
        secret_path = os.getenv(
            "HUBSPOT_CLIENT_SECRET_FILE",
            "",
        ).strip()

        public_url = os.getenv(
            "HUBSPOT_WEBHOOK_PUBLIC_URL",
            "",
        ).strip()

        if not secret_path or not public_url:
            raise RuntimeError(
                "HubSpot signature configuration is missing."
            )

        try:
            secret = Path(secret_path).read_text(
                encoding="utf-8"
            ).strip()
        except OSError:
            raise RuntimeError(
                "HubSpot Client Secret is unavailable."
            )

        return cls(
            client_secret=secret,
            public_url=public_url,
        )

    def verify(
        self,
        request_method: str,
        query_string: bytes,
        request_body: bytes,
        signature: str | None,
        timestamp: str | None,
    ) -> bool:

        if not signature or not timestamp:
            return False

        return verify_signature_v3(
            client_secret=self._client_secret,
            public_url=self._public_url,
            request_method=request_method,
            query_string=query_string,
            request_body=request_body,
            received_signature=signature,
            timestamp=timestamp,
        )
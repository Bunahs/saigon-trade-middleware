import json
import logging

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import WebhookEvent
from app.db.session import SessionLocal
from app.integrations.hubspot.signature import (
    HubSpotSignatureVerifier,
)
from app.schemas.webhook import HubSpotWebhookResponse


logger = logging.getLogger(__name__)

router = APIRouter(tags=["HubSpot"])

MAX_WEBHOOK_BODY_BYTES = 1_000_000
MAX_EVENTS_PER_REQUEST = 1000


def validate_event(event: dict) -> dict:
    """Validate and normalize one HubSpot webhook event."""

    if not isinstance(event, dict):
        raise ValueError("Each webhook event must be an object.")

    portal_id = event.get("portalId")
    event_id = event.get("eventId")

    if isinstance(portal_id, bool) or portal_id is None:
        raise ValueError("Missing or invalid portalId.")

    if isinstance(event_id, bool) or event_id is None:
        raise ValueError("Missing or invalid eventId.")

    portal_id = str(portal_id).strip()
    event_id = str(event_id).strip()

    if (
        not portal_id
        or not event_id
        or len(portal_id) > 100
        or len(event_id) > 100
    ):
        raise ValueError("Invalid event identifiers.")

    event_type = event.get("subscriptionType")

    if event_type is not None:
        if not isinstance(event_type, str):
            raise ValueError("Invalid subscriptionType.")

        if len(event_type) > 120:
            raise ValueError("subscriptionType is too long.")

    return {
        "provider": "hubspot",
        "dedupe_key": f"{portal_id}:{event_id}",
        "event_type": event_type,
        "payload": event,
    }


@router.post(
    "/hubspot/webhook",
    summary="Receive and persist HubSpot webhook events",
    response_model=HubSpotWebhookResponse,
    status_code=202,
)
async def receive_hubspot_webhook(request: Request):
    # 1. Validate request content type.
    content_type = request.headers.get(
        "content-type",
        "",
    ).split(";")[0].strip().lower()

    if content_type != "application/json":
        raise HTTPException(
            status_code=415,
            detail="Content-Type must be application/json.",
        )

    # 2. Read original request body.
    content_length = request.headers.get("content-length")

    if content_length:
        try:
            if int(content_length) > MAX_WEBHOOK_BODY_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail="Webhook payload is too large.",
                )
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Invalid Content-Length.",
            )

    raw_body = await request.body()

    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Webhook payload is too large.",
        )

    # 3. Verify HubSpot Signature v3 before parsing JSON.
    try:
        verifier = HubSpotSignatureVerifier.from_environment()
    except (RuntimeError, ValueError):
        logger.exception(
            "HubSpot signature configuration unavailable."
        )

        raise HTTPException(
            status_code=503,
            detail="Webhook authentication is unavailable.",
        )

    signature = request.headers.get(
        "X-HubSpot-Signature-v3"
    )

    timestamp = request.headers.get(
        "X-HubSpot-Request-Timestamp"
    )

    is_valid = verifier.verify(
        request_method=request.method,
        query_string=request.scope.get("query_string", b""),
        request_body=raw_body,
        signature=signature,
        timestamp=timestamp,
    )

    if not is_valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid HubSpot webhook signature.",
        )

    # 4. Parse JSON only after successful authentication.
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid JSON webhook payload.",
        )

    if not isinstance(payload, list) or not payload:
        raise HTTPException(
            status_code=400,
            detail="Webhook payload must be a non-empty event array.",
        )

    if len(payload) > MAX_EVENTS_PER_REQUEST:
        raise HTTPException(
            status_code=413,
            detail="Too many webhook events in one request.",
        )

    try:
        rows = [
            validate_event(event)
            for event in payload
        ]
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    # 5. Persist every event atomically.
    try:
        with SessionLocal() as db:
            statement = (
                pg_insert(WebhookEvent)
                .values(rows)
                .on_conflict_do_nothing(
                    constraint="uq_webhook_provider_dedupe"
                )
                .returning(WebhookEvent.id)
            )

            inserted_ids = db.execute(statement).scalars().all()
            db.commit()

            inserted = len(inserted_ids)

    except SQLAlchemyError:
        logger.exception(
            "Could not persist HubSpot webhook events."
        )

        raise HTTPException(
            status_code=503,
            detail=(
                "Webhook storage is temporarily unavailable. "
                "HubSpot may retry this request."
            ),
        )

    duplicate = len(rows) - inserted

    logger.info(
        "HubSpot webhook persisted",
        extra={
            "received_events": len(rows),
            "inserted_events": inserted,
            "duplicate_events": duplicate,
        },
    )

    # 6. Return successful acknowledgment after DB commit.
    return {
        "status": "accepted",
        "received_events": len(rows),
        "inserted_events": inserted,
        "duplicate_events": duplicate,
    }
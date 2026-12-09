import hashlib
import json
import logging
import uuid

from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Response,
)

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.security import require_client_api_key
from app.db.models import ApiRequest
from app.db.session import SessionLocal
from app.integrations.odoo.client import (
    OdooClientError,
    OdooJson2Client,
)
from app.schemas.deal import DealCreateRequest


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["Website / App"],
)


def calculate_payload_hash(payload: dict) -> str:
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )

    return hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()


def get_or_create_request(
    idempotency_key: str,
    payload_hash: str,
):
    with SessionLocal() as db:
        statement = (
            pg_insert(ApiRequest)
            .values(
                source="website_app",
                idempotency_key=idempotency_key,
                payload_hash=payload_hash,
                status="received",
            )
            .on_conflict_do_nothing(
                constraint="uq_api_requests_source_idempotency"
            )
        )

        db.execute(statement)
        db.commit()

        record = db.execute(
            select(ApiRequest).where(
                ApiRequest.source == "website_app",
                ApiRequest.idempotency_key == idempotency_key,
            )
        ).scalar_one()

        if record.payload_hash != payload_hash:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Idempotency key was previously used "
                    "with a different request body."
                ),
            )

        if record.status == "success" and record.response_data:
            return (
                str(record.id),
                dict(record.response_data),
            )

        record.status = "processing"
        record.error_code = None
        record.error_message = None

        db.commit()

        return str(record.id), None


def mark_request_success(
    request_id: str,
    response_data: dict,
):
    with SessionLocal() as db:
        record = db.execute(
            select(ApiRequest).where(
                ApiRequest.id == uuid.UUID(request_id)
            )
        ).scalar_one()

        record.status = "success"
        record.response_data = response_data
        record.completed_at = datetime.now(timezone.utc)

        db.commit()


def mark_request_failed(
    request_id: str,
    error_code: str,
    error_message: str,
):
    try:
        with SessionLocal() as db:
            record = db.execute(
                select(ApiRequest).where(
                    ApiRequest.id == uuid.UUID(request_id)
                )
            ).scalar_one_or_none()

            if record:
                record.status = "failed"
                record.error_code = error_code
                record.error_message = error_message[:1000]
                db.commit()

    except SQLAlchemyError:
        logger.exception(
            "Could not update failed API request status."
        )


@router.post(
    "/deals",
    summary="Create or recover an Odoo Contact and Opportunity",
    status_code=201,
)
async def create_deal(
    payload: DealCreateRequest,
    response: Response,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=8,
        max_length=255,
    ),
    _=Depends(require_client_api_key),
):
    idempotency_key = idempotency_key.strip()

    if not idempotency_key:
        raise HTTPException(
            status_code=422,
            detail="Idempotency-Key cannot be empty.",
        )

    payload_data = payload.model_dump(
        mode="json",
        exclude_none=True,
    )

    payload_hash = calculate_payload_hash(payload_data)

    try:
        request_id, previous_response = get_or_create_request(
            idempotency_key,
            payload_hash,
        )

    except HTTPException:
        raise

    except SQLAlchemyError:
        logger.exception("Could not register API request.")

        raise HTTPException(
            status_code=503,
            detail="Request storage is temporarily unavailable.",
        )

    if previous_response is not None:
        previous_response["idempotent_replay"] = True
        response.status_code = 200
        return previous_response

    try:
        async with OdooJson2Client.from_environment() as client:
            result = await client.call(
                model="crm.lead",
                method="middleware_create_deal",
                params={
                    "idempotency_key": idempotency_key,
                    "payload": payload_data,
                },
            )

    except OdooClientError:
        logger.exception("Odoo integration request failed.")

        mark_request_failed(
            request_id,
            "ODOO_INTEGRATION_ERROR",
            "Odoo request failed. Retry with the same Idempotency-Key.",
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Odoo integration failed. "
                "Retry with the same Idempotency-Key."
            ),
        )

    except Exception:
        logger.exception("Unexpected error during Odoo integration.")

        mark_request_failed(
            request_id,
            "INTERNAL_INTEGRATION_ERROR",
            "Unexpected integration error.",
        )

        raise HTTPException(
            status_code=500,
            detail="Unexpected integration error.",
        )

    if not isinstance(result, dict):
        mark_request_failed(
            request_id,
            "INVALID_ODOO_RESPONSE",
            "Odoo returned an invalid response.",
        )

        raise HTTPException(
            status_code=502,
            detail="Odoo returned an invalid response.",
        )

    if result.get("status") == "conflict":
        mark_request_failed(
            request_id,
            "ODOO_IDEMPOTENCY_CONFLICT",
            "Odoo rejected the reused Idempotency-Key.",
        )

        raise HTTPException(
            status_code=409,
            detail="Idempotency conflict detected by Odoo.",
        )

    if result.get("status") not in (
        "created",
        "already_processed",
    ):
        mark_request_failed(
            request_id,
            "ODOO_BUSINESS_ERROR",
            "Odoo did not complete the request.",
        )

        raise HTTPException(
            status_code=502,
            detail="Odoo could not complete the request.",
        )

    contact_id = result.get("contact_id")
    deal_id = result.get("deal_id")

    if (
        not isinstance(contact_id, int)
        or not isinstance(deal_id, int)
    ):
        mark_request_failed(
            request_id,
            "INVALID_ODOO_RESPONSE",
            "Contact or Deal ID is missing.",
        )

        raise HTTPException(
            status_code=502,
            detail="Odoo returned incomplete record identifiers.",
        )

    response_data = {
        "status": result["status"],
        "request_id": request_id,
        "contact_id": contact_id,
        "deal_id": deal_id,
        "idempotent_replay": (
            result["status"] == "already_processed"
        ),
    }

    try:
        mark_request_success(
            request_id,
            response_data,
        )

    except SQLAlchemyError:
        logger.exception(
            "Odoo operation completed, but request result could not be stored."
        )

        raise HTTPException(
            status_code=503,
            detail=(
                "Odoo operation completed, but its result could not "
                "be stored. Retry using the same Idempotency-Key."
            ),
        )

    response.status_code = (
        201 if result["status"] == "created" else 200
    )

    return response_data
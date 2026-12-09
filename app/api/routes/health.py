from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import check_database_connection


router = APIRouter(tags=["System"])


@router.get("/health", summary="Check API health")
async def health_check():
    return {
        "status": "ok",
        "service": "saigon-trade-middleware"
    }


@router.get("/ready", summary="Check service readiness")
def readiness_check():
    try:
        check_database_connection()
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "not_ready",
                "database": "unavailable"
            }
        )

    return {
        "status": "ready",
        "service": "saigon-trade-middleware",
        "database": "connected"
    }

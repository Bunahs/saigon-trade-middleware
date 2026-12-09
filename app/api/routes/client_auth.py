from fastapi import APIRouter, Depends

from app.core.security import require_client_api_key


router = APIRouter(
    prefix="/api/v1",
    tags=["Website / App"],
)


@router.get("/auth/check")
async def check_client_authentication(
    _=Depends(require_client_api_key),
):
    return {
        "status": "ok",
        "authenticated": True,
        "service": "saigon-trade-middleware",
    }
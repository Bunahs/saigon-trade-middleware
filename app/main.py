from fastapi import FastAPI

from app.api.routes.health import router as health_router
from app.api.routes.client_auth import router as client_auth_router
from app.api.routes.deals import router as deals_router
from app.api.routes.webhook import router as webhook_router


app = FastAPI(
    title="Saigon Trade Middleware",
    description=(
        "Central integration API for Website, "
        "HubSpot and Odoo."
    ),
    version="0.1.0",
)

app.include_router(health_router)
app.include_router(client_auth_router)
app.include_router(deals_router)
app.include_router(webhook_router)


@app.get("/", tags=["System"])
async def root():
    return {
        "service": "Saigon Trade Middleware",
        "version": "0.1.0",
        "documentation": "/docs",
        "health": "/health",
    }
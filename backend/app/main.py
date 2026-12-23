from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.auth import router as auth_router
from app.api.broker.routes import router as broker_router
from app.api.portal.routes import router as portal_router
from app.api.webhooks import router as webhook_router
from app.core.config import get_settings
from app.core.db import engine
from app.core.errors import install_error_handlers
from app.core.logging import RequestLogMiddleware, configure_logging
from app.integrations import available_providers


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    app = FastAPI(
        title="PolicyDesk API",
        version="1.0.0",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
    )
    app.add_middleware(RequestLogMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,  # bearer tokens, not cookies, cross the API boundary
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )
    install_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(broker_router)
    app.include_router(portal_router)
    app.include_router(webhook_router)

    @app.get("/api/ping")
    def ping():
        """Liveness only: no database access. Used by Render's health check and by uptime monitors,
        so keeping the API awake never keeps the serverless database (Neon) awake as well."""
        return {"status": "ok"}

    @app.get("/api/health")
    def health():
        """Readiness: also proves the database answers. Called when a page loads (see /api/wake)."""
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "environment": settings.environment,
            "providers": [p["name"] for p in available_providers()],
            "demo_reset_enabled": settings.enable_demo_reset,
        }

    return app


app = create_app()

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.services.webhooks import handle_webhook

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


async def _handle(provider: str, request: Request, db: Session) -> JSONResponse:
    body = await request.body()  # raw bytes: required for signature verification
    status, payload = handle_webhook(db, provider, dict(request.headers), body)
    return JSONResponse(status_code=status, content=payload)


@router.post("/stripe")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    return await _handle("stripe", request, db)


@router.post("/paypal")
async def paypal_webhook(request: Request, db: Session = Depends(get_db)):
    return await _handle("paypal", request, db)

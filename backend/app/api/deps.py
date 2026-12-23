"""Authentication and role-based authorization dependencies.

The JWT only proves identity. The user's role and customer link are re-read from the
database on every request, so deactivating a user or changing a role takes effect
immediately. Portal endpoints never accept a customer id from the client: it always comes
from the authenticated user.
"""

from __future__ import annotations

import uuid

import jwt
from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import BusinessRuleError, Forbidden, Unauthorized
from app.core.security import decode_access_token
from app.models import User
from app.services.common import Actor


def _token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    raise Unauthorized("Authentication required")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    try:
        claims = decode_access_token(_token(request))
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise Unauthorized("Invalid or expired session") from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Invalid or expired session")
    return user


def to_actor(user: User) -> Actor:
    return Actor(user_id=user.id, label=user.email, role=user.role, customer_id=user.customer_id,
                 full_name=user.full_name)


def broker(user: User = Depends(current_user)) -> Actor:
    if user.role != "broker":
        raise Forbidden("Broker access required")
    return to_actor(user)


def policyholder(user: User = Depends(current_user)) -> Actor:
    if user.role != "policyholder" or user.customer_id is None:
        raise Forbidden("Policyholder access required")
    return to_actor(user)


def idempotency_key(idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> str:
    """Required on every money-moving POST. The frontend generates one per user action."""
    if not idempotency_key or not (8 <= len(idempotency_key) <= 80):
        raise BusinessRuleError("An Idempotency-Key header (8-80 chars) is required", code="idempotency_key_required")
    return idempotency_key


def parse_uuid(value: str, what: str = "resource") -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        from app.core.errors import NotFound

        raise NotFound(f"{what.capitalize()} not found") from None

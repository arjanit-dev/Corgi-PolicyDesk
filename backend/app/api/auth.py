from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import BusinessRuleError, Forbidden, Unauthorized
from app.core.security import DUMMY_HASH, create_access_token, hash_password, verify_password
from app.models import Customer, Policy, PolicyEvent, User
from app.schemas import LoginRequest, PasswordChangeIn
from app.services.common import audit
from app.services.views import event_view

from .deps import current_user, to_actor

router = APIRouter(prefix="/api/auth", tags=["auth"])


def user_view(user: User, db: Session) -> dict:
    customer = db.get(Customer, user.customer_id) if user.customer_id else None
    return {
        "id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role,
        "customer_id": str(user.customer_id) if user.customer_id else None,
        "customer_name": customer.legal_name if customer else None,
        "is_shared_demo_account": _is_shared_demo_account(user.email),
    }


@router.post("/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(func.lower(User.email) == body.email.lower())).scalar_one_or_none()
    # Always run bcrypt so response time does not reveal whether the e-mail exists.
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not ok or not user.is_active:
        raise Unauthorized("Incorrect e-mail or password")
    return {"access_token": create_access_token(str(user.id), user.role), "token_type": "bearer",
            "user": user_view(user, db)}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_view(user, db)


# Seeded demo logins are shared by everyone who opens the demo, so nobody may lock the others out.

def _is_shared_demo_account(email: str) -> bool:
    from scripts.seed import BROKER_EMAIL, CUSTOMER_LOGINS

    email = email.lower()
    return email == BROKER_EMAIL or email in {e.lower() for e in CUSTOMER_LOGINS.values()}


@router.post("/password")
def change_password(body: PasswordChangeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Change your own password, e.g. replace the temporary one a broker set for a new portal login."""
    if _is_shared_demo_account(user.email):
        raise Forbidden("Shared demo accounts can't change their password. Create your own portal login to try this.")
    if not verify_password(body.current_password, user.password_hash):
        raise BusinessRuleError("Your current password is incorrect", code="wrong_password")
    if body.new_password == body.current_password:
        raise BusinessRuleError("Choose a password different from the current one", code="same_password")
    user.password_hash = hash_password(body.new_password)
    audit(db, actor=to_actor(user), action="user.password_changed", entity_type="user", entity_id=user.id)
    db.commit()
    return {"ok": True}


@router.get("/notifications")
def notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Latest policy events the signed-in user may see: all policies for a broker, own policies for a
    policyholder. Read/unread is tracked in the browser (last-opened time), so no extra table."""
    stmt = (select(PolicyEvent, Policy.policy_number, Customer.legal_name)
            .join(Policy, Policy.id == PolicyEvent.policy_id).join(Customer, Customer.id == Policy.customer_id)
            .order_by(PolicyEvent.occurred_at.desc()).limit(20))
    for_customer = user.role == "policyholder"
    if for_customer:
        stmt = stmt.where(Policy.customer_id == user.customer_id)
    rows = db.execute(stmt).all()
    ids = {e.actor_user_id for e, _, _ in rows if e.actor_user_id}
    users = {u.id: u for u in db.execute(select(User).where(User.id.in_(ids))).scalars()} if ids else {}
    out = []
    for e, number, customer in rows:
        view = event_view(e, users, for_customer=for_customer)
        view.pop("details", None)
        out.append({**view, "policy_number": number, "customer_name": None if for_customer else customer,
                    "target": notification_target(e)})
    return out


def notification_target(e: PolicyEvent) -> dict:
    """Where a notification leads: the policy tab plus the record to highlight there."""
    d = e.details or {}
    if e.event_type.startswith("payment_") and d.get("payment_id"):
        return {"tab": "payments", "focus": f"payment:{d['payment_id']}"}
    if e.event_type in ("refund_succeeded", "refund_failed") and d.get("refund_id"):
        return {"tab": "payments", "focus": f"refund:{d['refund_id']}"}
    if e.event_type == "refund_requested" and d.get("refund_ids"):
        return {"tab": "payments", "focus": f"refund:{d['refund_ids'][0]}"}
    # Charges, corrections and cancellation credits are posted in the same transaction as the event.
    return {"tab": "statement", "focus": f"ledger:{e.occurred_at.isoformat()}"}

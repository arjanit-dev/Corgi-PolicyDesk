"""Request schemas. Every money field is an integer number of cents; floats are rejected."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictInt, field_validator

Cents = Annotated[StrictInt, Field(gt=0, le=100_000_000_00)]  # up to $100M
AnnualPremium = Annotated[StrictInt, Field(ge=100_00, le=10_000_000_00)]  # $100 .. $10M
Reason = Annotated[str, Field(min_length=3, max_length=500)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginRequest(_Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class PasswordChangeIn(_Strict):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


class CustomerIn(_Strict):
    legal_name: str = Field(min_length=2, max_length=200)
    industry: str = Field(min_length=2, max_length=100)
    contact_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    phone: str = Field(default="", max_length=40)
    address_line1: str = Field(default="", max_length=200)
    city: str = Field(default="", max_length=100)
    state: str = Field(pattern=r"^[A-Z]{2}$")
    postal_code: str = Field(default="", pattern=r"^(\d{5}(-\d{4})?)?$")


class PortalAccessIn(_Strict):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)


class CoverageIn(_Strict):
    code: str = Field(min_length=2, max_length=40)
    limit_cents: Cents | None = None
    annual_premium_cents: AnnualPremium | None = None


class PolicyIn(_Strict):
    customer_id: str
    product_code: str
    start_date: date
    end_date: date
    base_coverage: CoverageIn
    additional_coverages: list[CoverageIn] = Field(default_factory=list, max_length=10)

    @field_validator("end_date")
    @classmethod
    def _after_start(cls, v: date, info):
        start = info.data.get("start_date")
        if start and v <= start:
            raise ValueError("end_date must be after start_date (end date is exclusive)")
        return v


class AddCoverageIn(_Strict):
    coverage: CoverageIn
    effective_date: date
    reason: Reason = "Coverage added at customer request"


class CorrectionPreviewIn(_Strict):
    effective_date: date
    annual_premium_cents: AnnualPremium | None = None


class CorrectionIn(CorrectionPreviewIn):
    reason: Reason
    expected_version: StrictInt
    #: Required when the effective date moves earlier (retroactive coverage): the broker confirms
    #: the known-loss check for the added days was done. A documented demo business rule.
    acknowledged_no_known_losses: bool = False


class CancellationPreviewIn(_Strict):
    cancellation_date: date


class CancellationIn(CancellationPreviewIn):
    reason: Reason
    expected_version: StrictInt
    issue_refund: bool = True


class RefundIn(_Strict):
    amount_cents: Cents | None = None
    reason: Reason


class PaymentIn(_Strict):
    policy_id: str
    provider: Literal["stripe", "paypal", "simulated"]
    amount_cents: Cents | None = None


class SimulateIn(_Strict):
    outcome: Literal["succeeded", "failed"]

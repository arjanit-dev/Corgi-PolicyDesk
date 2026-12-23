from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (see .env.example).

    Secrets (JWT secret, provider keys) are only ever read server-side.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"  # development | test | production
    database_url: str = "postgresql+psycopg://policydesk:policydesk@localhost:5433/policydesk"

    jwt_secret: str = Field(default="dev-only-insecure-secret-change-me-0123456789")
    jwt_ttl_minutes: int = 8 * 60

    frontend_url: str = "http://localhost:3100"
    cors_origins: str = "http://localhost:3100"

    # Stripe (test mode only)
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    # PayPal (sandbox only)
    paypal_client_id: str = ""
    paypal_client_secret: str = ""
    paypal_webhook_id: str = ""
    paypal_base_url: str = "https://api-m.sandbox.paypal.com"

    # Clearly-labelled simulated payment provider for local demos and CI without credentials.
    enable_simulated_payments: bool = True
    # Allows brokers to reset the demo dataset from the UI. Never enable on real data.
    enable_demo_reset: bool = False

    demo_broker_password: str = "Broker!Demo2026"
    demo_customer_password: str = "Customer!Demo2026"

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosted Postgres (Neon, Supabase, Render) hands out postgres:// or postgresql:// URLs;
        # SQLAlchemy needs the explicit psycopg 3 driver.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @field_validator("stripe_secret_key")
    @classmethod
    def _stripe_test_only(cls, v: str) -> str:
        if v and not (v.startswith("sk_test_") or v.startswith("rk_test_")):
            raise ValueError("Only Stripe TEST mode keys (sk_test_/rk_test_) are allowed")
        return v

    @field_validator("paypal_base_url")
    @classmethod
    def _paypal_sandbox_only(cls, v: str) -> str:
        if "sandbox" not in v:
            raise ValueError("Only the PayPal sandbox API is allowed")
        return v.rstrip("/")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def stripe_enabled(self) -> bool:
        return bool(self.stripe_secret_key)

    @property
    def paypal_enabled(self) -> bool:
        return bool(self.paypal_client_id and self.paypal_client_secret)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_production and settings.jwt_secret.startswith("dev-only"):
        raise RuntimeError("JWT_SECRET must be set in production")
    return settings

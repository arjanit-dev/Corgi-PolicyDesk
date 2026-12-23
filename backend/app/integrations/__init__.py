"""Provider registry. Providers are only available when their credentials are configured."""

from __future__ import annotations

from app.core.config import get_settings
from app.core.errors import BusinessRuleError

from .base import PaymentProvider
from .paypal_provider import PayPalProvider
from .simulated import SimulatedProvider
from .stripe_provider import StripeProvider

_overrides: dict[str, PaymentProvider] = {}
_cache: dict[str, PaymentProvider] = {}


def set_provider_override(name: str, provider: PaymentProvider | None) -> None:
    """Test hook: replace a provider with a fake."""
    if provider is None:
        _overrides.pop(name, None)
    else:
        _overrides[name] = provider


def available_providers() -> list[dict]:
    s = get_settings()
    providers = []
    if s.stripe_enabled or "stripe" in _overrides:
        providers.append({"name": "stripe", "label": "Card (Stripe test mode)", "simulated": False})
    if s.paypal_enabled or "paypal" in _overrides:
        providers.append({"name": "paypal", "label": "PayPal (sandbox)", "simulated": False})
    if s.enable_simulated_payments:
        providers.append({"name": "simulated", "label": "Simulated payment (no real money)", "simulated": True})
    return providers


def get_provider(name: str) -> PaymentProvider:
    """The configured provider, wrapped so every outbound call is written to the integration log."""
    from app.services.integration_log import InstrumentedProvider

    if name in _overrides:
        return InstrumentedProvider(_overrides[name])  # type: ignore[return-value]
    if name in _cache:
        return _cache[name]
    s = get_settings()
    if name == "stripe" and s.stripe_enabled:
        provider: PaymentProvider = StripeProvider(s.stripe_secret_key, s.stripe_webhook_secret)
    elif name == "paypal" and s.paypal_enabled:
        provider = PayPalProvider(s.paypal_client_id, s.paypal_client_secret, s.paypal_webhook_id, s.paypal_base_url)
    elif name == "simulated" and s.enable_simulated_payments:
        provider = SimulatedProvider(s.frontend_url)
    else:
        raise BusinessRuleError(f"Payment provider '{name}' is not configured", code="provider_not_configured")
    _cache[name] = InstrumentedProvider(provider)  # type: ignore[assignment]
    return _cache[name]

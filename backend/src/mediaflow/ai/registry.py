"""Provider selection.

The application builds exactly one provider at startup and stores it on
application state. Nothing imports a concrete provider directly, and there is
no module-level singleton, so a test can supply its own instance.
"""

from __future__ import annotations

from mediaflow.ai.provider import AIProvider
from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.ai.providers.gemini import GeminiProvider
from mediaflow.core.config import Settings
from mediaflow.core.errors import ConfigurationError
from mediaflow.core.logging import get_logger

logger = get_logger(__name__)


def build_provider(settings: Settings) -> AIProvider:
    """Construct the configured provider.

    AI_PROVIDER=fake is a supported production setting, not only a test hook:
    it lets the whole application be exercised offline without spending quota.
    """
    if settings.ai_provider == "fake":
        logger.warning("ai.provider.fake_selected", reason="AI_PROVIDER=fake")
        return FakeProvider(settings=settings)

    if settings.ai_provider == "gemini":
        provider = GeminiProvider(settings)
        if not settings.gemini_api_key.get_secret_value():
            # Boot is allowed to proceed so the rest of the application stays
            # usable; the first AI call then fails clearly with
            # CONFIGURATION_ERROR rather than a confusing SDK exception.
            logger.warning("ai.provider.missing_api_key", provider="gemini")
        return provider

    raise ConfigurationError(f"Unknown AI_PROVIDER: {settings.ai_provider!r}")

"""WhatsApp provider layer: one interface, several providers chosen by `WHATSAPP_PROVIDER`."""

from app.config import BASE_DIR, ConfigError, Settings, secret_value
from app.whatsapp.base import WhatsAppError, WhatsAppProvider
from app.whatsapp.console import ConsoleProvider
from app.whatsapp.meta import MetaCloudProvider

__all__ = ["WhatsAppError", "WhatsAppProvider", "build_provider"]


def build_provider(settings: Settings) -> WhatsAppProvider:
    if settings.whatsapp_provider == "meta":
        return MetaCloudProvider(
            token=secret_value(settings.whatsapp_token),
            app_secret=secret_value(settings.whatsapp_app_secret),
            api_version=settings.whatsapp_api_version,
        )
    if settings.whatsapp_provider == "console":
        return ConsoleProvider(
            media_root=BASE_DIR, app_secret=secret_value(settings.whatsapp_app_secret) or None
        )
    raise ConfigError(f"WhatsApp provider {settings.whatsapp_provider!r} is not implemented yet")

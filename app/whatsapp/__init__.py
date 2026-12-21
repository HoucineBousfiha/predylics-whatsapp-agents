"""WhatsApp provider layer: one interface, several providers chosen by `WHATSAPP_PROVIDER`."""

from app.config import BASE_DIR, ConfigError, Settings, secret_value
from app.whatsapp.base import WhatsAppError, WhatsAppProvider
from app.whatsapp.console import ConsoleProvider
from app.whatsapp.hybrid import HybridProvider
from app.whatsapp.infobip import InfobipProvider
from app.whatsapp.media_links import MediaLinkSigner
from app.whatsapp.meta import MetaCloudProvider
from app.whatsapp.twilio import TwilioProvider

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
    if settings.whatsapp_provider == "twilio":
        token = secret_value(settings.twilio_auth_token)
        if not (settings.twilio_account_sid and token and settings.public_base_url):
            raise ConfigError(
                "Twilio needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and PUBLIC_BASE_URL"
            )
        return TwilioProvider(
            account_sid=settings.twilio_account_sid,
            auth_token=token,
            public_base_url=settings.public_base_url,
            media_links=MediaLinkSigner(token),
        )
    if settings.whatsapp_provider in ("infobip", "hybrid"):
        key = secret_value(settings.infobip_api_key)
        secret = secret_value(settings.infobip_webhook_secret)
        if not (key and settings.infobip_base_url and secret and settings.public_base_url):
            raise ConfigError(
                "Infobip needs INFOBIP_API_KEY, INFOBIP_BASE_URL, INFOBIP_WEBHOOK_SECRET"
                " and PUBLIC_BASE_URL"
            )
        infobip = InfobipProvider(
            api_key=key,
            base_url=settings.infobip_base_url,
            webhook_secret=secret,
            public_base_url=settings.public_base_url,
            media_links=MediaLinkSigner(key),
        )
        if settings.whatsapp_provider == "infobip":
            return infobip
        return HybridProvider(
            media_root=BASE_DIR,
            app_secret=secret_value(settings.whatsapp_app_secret) or None,
            outbound=infobip,
        )
    raise ConfigError(f"unknown WhatsApp provider {settings.whatsapp_provider!r}")

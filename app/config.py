"""Application configuration.

Two sources, both editable without touching code:
- environment variables / `.env`  -> secrets and deployment settings
- YAML files in `config/`         -> business data (PIOLET catalogue, doctor setup)

Everything is validated at startup so a bad config fails fast with a clear message.
"""

from __future__ import annotations

import logging
import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
logger = logging.getLogger(__name__)


class ConfigError(RuntimeError):
    """Configuration is missing or invalid."""


# --------------------------------------------------------------------------- settings


class Settings(BaseSettings):
    """Secrets and deployment settings, read from the environment or `.env`."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["local", "test", "prod"] = "local"
    log_level: str = "INFO"

    # WhatsApp
    whatsapp_provider: Literal["meta", "console", "twilio", "infobip", "hybrid"] = "meta"
    whatsapp_api_version: str = "v25.0"
    whatsapp_token: SecretStr | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    ex1_phone_number_id: str | None = None
    twilio_account_sid: str | None = None
    twilio_auth_token: SecretStr | None = None
    # Infobip
    infobip_api_key: SecretStr | None = None
    infobip_base_url: str | None = None  # per account, e.g. https://xxxxxx.api.infobip.com
    # Checked against ?token= in the subscription URL and/or the Basic auth password.
    infobip_webhook_secret: SecretStr | None = None
    # Public HTTPS address of this server (ngrok or Cloud Run). Twilio signs webhooks with it
    # and downloads the PDFs we send from it.
    public_base_url: str | None = None

    # AI
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-haiku-5-5"
    whisper_model: str = "small"

    # Data
    database_url: str = "sqlite:///./local.db"
    catalog_path: Path = Path("config/catalog.yaml")
    doctor_config_path: Path = Path("config/doctor.yaml")

    def resolve(self, path: Path) -> Path:
        """Relative paths are resolved from the project root, not the current directory."""
        return path if path.is_absolute() else BASE_DIR / path

    def missing_settings(self) -> list[str]:
        """Names of required settings that are empty for the selected provider."""
        required = ["anthropic_api_key", "ex1_phone_number_id"]
        if self.whatsapp_provider == "meta":
            required += ["whatsapp_token", "whatsapp_app_secret", "whatsapp_verify_token"]
        elif self.whatsapp_provider == "twilio":
            required += ["twilio_account_sid", "twilio_auth_token", "public_base_url"]
        elif self.whatsapp_provider in ("infobip", "hybrid"):
            required += [
                "infobip_api_key",
                "infobip_base_url",
                "infobip_webhook_secret",
                "public_base_url",
            ]
        return [name.upper() for name in required if not _is_set(getattr(self, name))]


def secret_value(value: SecretStr | None) -> str:
    """Plain value of an optional secret ("" when unset)."""
    return value.get_secret_value().strip() if value else ""


def _is_set(value: object) -> bool:
    if isinstance(value, SecretStr):
        return bool(value.get_secret_value().strip())
    return bool(value and str(value).strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


# --------------------------------------------------------------------------- catalogue (Ex1)


class Product(BaseModel):
    ref: str = Field(pattern=r"^[A-Z0-9_]+$")
    name: str
    surface_m2: Decimal = Field(gt=0, description="Area covered by one plate")
    unit_price: Decimal = Field(gt=0, description="Price of one plate, EUR")
    stock: int = Field(ge=0)
    aliases: list[str] = Field(default_factory=list)


class Catalog(BaseModel):
    currency: Literal["EUR"] = "EUR"
    products: list[Product] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_refs(self) -> Catalog:
        refs = [p.ref for p in self.products]
        duplicates = sorted({r for r in refs if refs.count(r) > 1})
        if duplicates:
            raise ValueError(f"duplicate product refs: {duplicates}")
        return self


# --------------------------------------------------------------------------- doctor (Ex2)

_PHONE_RE = re.compile(r"^\d{8,15}$")


class Patient(BaseModel):
    patient_id: str = Field(min_length=1)
    whatsapp: str = Field(description="International format, digits only after normalisation")
    prescription: Path
    authorized: bool = False

    @field_validator("whatsapp", mode="before")
    @classmethod
    def _normalise_phone(cls, value: object) -> str:
        digits = re.sub(r"[\s\-().+]", "", str(value))
        if not _PHONE_RE.match(digits):
            raise ValueError(f"invalid WhatsApp number: {value!r}")
        return digits


class Doctor(BaseModel):
    name: str
    phone_number_id: str = Field(min_length=1)


class DoctorConfig(BaseModel):
    doctor: Doctor
    patients: list[Patient]

    @model_validator(mode="after")
    def _unique_patients(self) -> DoctorConfig:
        for field in ("patient_id", "whatsapp"):
            values = [getattr(p, field) for p in self.patients]
            duplicates = sorted({v for v in values if values.count(v) > 1})
            if duplicates:
                raise ValueError(f"duplicate {field}: {duplicates}")
        return self

    def by_whatsapp(self, number: str) -> Patient | None:
        return next((p for p in self.patients if p.whatsapp == number), None)


# --------------------------------------------------------------------------- loaders


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        hint = ""
        example = path.with_name(path.stem + ".example" + path.suffix)
        if example.exists():
            hint = f" (copy {example.name} to {path.name})"
        raise ConfigError(f"config file not found: {path}{hint}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a YAML mapping")
    return data


def load_catalog(settings: Settings) -> Catalog:
    path = settings.resolve(settings.catalog_path)
    try:
        return Catalog.model_validate(_load_yaml(path))
    except ValidationError as exc:
        raise ConfigError(f"invalid catalogue {path}:\n{exc}") from exc


def load_doctor_config(settings: Settings) -> DoctorConfig:
    path = settings.resolve(settings.doctor_config_path)
    try:
        config = DoctorConfig.model_validate(_load_yaml(path))
    except ValidationError as exc:
        raise ConfigError(f"invalid doctor config {path}:\n{exc}") from exc
    for patient in config.patients:
        patient.prescription = settings.resolve(patient.prescription)
        if not patient.prescription.is_file():
            raise ConfigError(
                f"prescription for {patient.patient_id} not found: {patient.prescription}"
            )
    return config


def validate_startup(settings: Settings) -> tuple[Catalog, DoctorConfig]:
    """Fail fast on invalid config. Missing secrets are fatal in prod, a warning elsewhere."""
    if settings.app_env == "prod" and settings.whatsapp_provider in ("console", "hybrid"):
        raise ConfigError(
            f"WHATSAPP_PROVIDER={settings.whatsapp_provider} is for local development only"
        )
    catalog = load_catalog(settings)
    doctor = load_doctor_config(settings)
    logger.info(
        "config ok: %d products, %d patients, provider=%s",
        len(catalog.products),
        len(doctor.patients),
        settings.whatsapp_provider,
    )
    missing = settings.missing_settings()
    if missing and settings.app_env == "prod":
        raise ConfigError(f"missing required settings: {', '.join(missing)}")
    if missing:
        logger.warning("missing settings (ok for local dev): %s", ", ".join(missing))
    return catalog, doctor

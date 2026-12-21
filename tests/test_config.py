from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.config import (
    Catalog,
    ConfigError,
    Patient,
    get_settings,
    load_catalog,
    load_doctor_config,
    validate_startup,
)


def test_catalog_matches_the_test_spec():
    catalog = {p.ref: p for p in load_catalog(get_settings()).products}
    assert set(catalog) == {"STD", "HYD", "MINI"}
    assert catalog["STD"].unit_price == Decimal("9.20") and catalog["STD"].stock == 40
    assert catalog["HYD"].unit_price == Decimal("14.80") and catalog["HYD"].stock == 12
    assert catalog["MINI"].surface_m2 == Decimal("1.5") and catalog["MINI"].stock == 20


def test_catalog_rejects_duplicate_refs():
    product = {"ref": "STD", "name": "x", "surface_m2": "3", "unit_price": "1", "stock": 1}
    with pytest.raises(ValidationError, match="duplicate product refs"):
        Catalog.model_validate({"products": [product, product]})


def test_doctor_example_config_loads_and_prescriptions_exist():
    config = load_doctor_config(get_settings())
    assert [p.patient_id for p in config.patients] == ["P01", "P02"]
    assert all(p.prescription.is_file() for p in config.patients)
    assert config.by_whatsapp("212600000001").patient_id == "P01"
    assert config.by_whatsapp("212699999999") is None


@pytest.mark.parametrize("raw", ["+212 6 00-00-00-01", "212600000001", "(212) 600000001"])
def test_patient_phone_is_normalised(raw):
    patient = Patient(patient_id="P01", whatsapp=raw, prescription="x.pdf")
    assert patient.whatsapp == "212600000001"


def test_missing_config_file_gives_a_helpful_hint(monkeypatch):
    monkeypatch.setenv("DOCTOR_CONFIG_PATH", "config/doctor.yaml-does-not-exist")
    get_settings.cache_clear()
    with pytest.raises(ConfigError, match="config file not found"):
        load_doctor_config(get_settings())


def test_prod_refuses_to_start_without_secrets(monkeypatch):
    monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
    monkeypatch.setenv("APP_ENV", "prod")
    for name in (
        "ANTHROPIC_API_KEY",
        "EX1_PHONE_NUMBER_ID",
        "WHATSAPP_TOKEN",
        "WHATSAPP_APP_SECRET",
        "WHATSAPP_VERIFY_TOKEN",
    ):
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    with pytest.raises(ConfigError, match="WHATSAPP_TOKEN"):
        validate_startup(get_settings())


def test_prod_refuses_console_provider(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    get_settings.cache_clear()
    with pytest.raises(ConfigError, match="console"):
        validate_startup(get_settings())

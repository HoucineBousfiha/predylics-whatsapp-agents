import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def test_settings(monkeypatch: pytest.MonkeyPatch):
    """Tests never depend on a developer's local .env or doctor.yaml."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("CATALOG_PATH", "config/catalog.yaml")
    monkeypatch.setenv("DOCTOR_CONFIG_PATH", "config/doctor.example.yaml")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()

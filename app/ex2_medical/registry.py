"""The doctor's configuration (config/doctor.yaml), reloaded when the file changes.

The doctor edits the file (number, patients, prescriptions, authorisations): changes apply on
the next message, without restarting or touching code. An invalid edit is rejected and the
last valid configuration stays in use.
"""

from __future__ import annotations

import logging
import threading

from app.config import ConfigError, DoctorConfig, Settings, load_doctor_config

logger = logging.getLogger(__name__)


class DoctorRegistry:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.resolve(settings.doctor_config_path)
        self._lock = threading.Lock()
        self._config = load_doctor_config(settings)  # invalid at startup -> fail fast
        self._mtime = self._current_mtime()

    def _current_mtime(self) -> float | None:
        try:
            return self.path.stat().st_mtime
        except OSError:
            return None

    def current(self) -> DoctorConfig:
        mtime = self._current_mtime()
        if mtime is not None and mtime != self._mtime:
            with self._lock:
                if mtime != self._mtime:
                    self._reload(mtime)
        return self._config

    def _reload(self, mtime: float) -> None:
        try:
            self._config = load_doctor_config(self.settings)
            logger.info("doctor config reloaded: %d patients", len(self._config.patients))
        except ConfigError as exc:
            logger.error("doctor config change REJECTED, keeping the previous one: %s", exc)
        self._mtime = mtime

"""Per-user settings saved in the application data folder (``settings.json``).

Only choices the user makes in the Settings dialog live here; everything else is
resolved from the platform and environment (:mod:`app_config`). The file is
written atomically (temporary file, then rename) so a crash never leaves half a
file. An unreadable file is reported, never silently replaced by defaults,
because a saved choice of R must not be swapped for another R without notice.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from pyr_stateplot.bootstrap.app_config import AppConfig
from pyr_stateplot.infrastructure.storage.json_files import write_json_atomic
from pyr_stateplot.shared.errors import ConfigurationError

SETTINGS_FILE = "settings.json"
SETTINGS_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class UserSettings:
    """Saved choices. ``rscript`` None means: search for R automatically."""

    rscript: Path | None = None


def settings_path(config: AppConfig) -> Path:
    return config.data_dir / SETTINGS_FILE


def _checked_rscript(value: object, source: str) -> Path | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(
            f"The Rscript path in {source} must be text", details={"value": repr(value)}
        )
    path = Path(value.strip()).expanduser()
    if not path.is_absolute():
        raise ConfigurationError(
            f"The Rscript path in {source} must be an absolute path", details={"value": value}
        )
    return path


def load_settings(path: Path) -> UserSettings:
    """Read saved settings; a missing file means nothing has been saved yet."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return UserSettings()
    except OSError as exc:
        raise ConfigurationError(
            f"The settings file could not be read: {exc}", details={"path": str(path)}
        ) from exc
    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise ConfigurationError(
            f"The settings file is not valid JSON: {exc}", details={"path": str(path)}
        ) from exc
    if not isinstance(raw, dict):
        raise ConfigurationError(
            "The settings file must hold an object", details={"path": str(path)}
        )
    version = raw.get("schema_version")
    if version != SETTINGS_SCHEMA_VERSION:
        raise ConfigurationError(
            f"The settings file has schema version {version!r}; "
            f"this version reads {SETTINGS_SCHEMA_VERSION}",
            details={"path": str(path)},
        )
    return UserSettings(rscript=_checked_rscript(raw.get("rscript"), "the settings file"))


def save_settings(path: Path, settings: UserSettings) -> None:
    """Write settings atomically, creating the data folder if needed."""
    rscript = _checked_rscript(
        None if settings.rscript is None else str(settings.rscript), "Settings"
    )
    payload = {
        "schema_version": SETTINGS_SCHEMA_VERSION,
        "rscript": None if rscript is None else str(rscript),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, payload)

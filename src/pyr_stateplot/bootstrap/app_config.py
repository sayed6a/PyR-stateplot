"""Application configuration resolved from the platform and environment variables.

A frozen dataclass is used for the P0 skeleton because Pydantic is not installed
yet (see ADR-004); the fields are simple and validated here. Paths follow each
platform's convention for per-user application data.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from pyr_stateplot import APP_DISPLAY_NAME, APP_ID, __version__
from pyr_stateplot.shared.errors import ConfigurationError

RSCRIPT_ENV_VAR = "PYR_STATEPLOT_RSCRIPT"
DATA_DIR_ENV_VAR = "PYR_STATEPLOT_DATA_DIR"


@dataclass(frozen=True)
class AppConfig:
    """Resolved, immutable application settings."""

    display_name: str
    app_id: str
    version: str
    data_dir: Path
    log_dir: Path
    rscript_override: Path | None


def _default_data_dir(platform: str, env: Mapping[str, str], home: Path) -> Path:
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP_DISPLAY_NAME
    if platform.startswith("win"):
        base = env.get("APPDATA")
        return (Path(base) if base else home / "AppData" / "Roaming") / APP_DISPLAY_NAME
    base = env.get("XDG_DATA_HOME")
    return (Path(base) if base else home / ".local" / "share") / APP_ID


def load_config(
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> AppConfig:
    """Resolve configuration. Arguments default to the real process environment."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    home = Path.home() if home is None else home

    data_dir_text = env.get(DATA_DIR_ENV_VAR, "").strip()
    if data_dir_text:
        data_dir = Path(data_dir_text).expanduser()
        if not data_dir.is_absolute():
            raise ConfigurationError(
                f"{DATA_DIR_ENV_VAR} must be an absolute path",
                details={"value": data_dir_text},
            )
    else:
        data_dir = _default_data_dir(platform, env, home)

    rscript_text = env.get(RSCRIPT_ENV_VAR, "").strip()
    rscript = Path(rscript_text).expanduser() if rscript_text else None
    if rscript is not None and not rscript.is_absolute():
        raise ConfigurationError(
            f"{RSCRIPT_ENV_VAR} must be an absolute path to the Rscript executable",
            details={"value": rscript_text},
        )

    return AppConfig(
        display_name=APP_DISPLAY_NAME,
        app_id=APP_ID,
        version=__version__,
        data_dir=data_dir,
        log_dir=data_dir / "logs",
        rscript_override=rscript,
    )

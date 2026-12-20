"""The recent-projects list (File › Open Recent), kept in the application data folder.

A convenience list only: it never decides anything about a project, and a project
is always opened and checked through :class:`ProjectService`. Entries are kept
newest first, at most :data:`MAX_RECENT`, one per folder however its path is spelled
(letter case, links). A folder that no longer exists stays listed until the user
removes it, so a disconnected disk does not silently erase the list. ADR-016.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pyr_stateplot.bootstrap.app_config import AppConfig
from pyr_stateplot.infrastructure.storage.json_files import write_json_atomic
from pyr_stateplot.shared.errors import ConfigurationError

RECENT_FILE = "recent-projects.json"
RECENT_SCHEMA_VERSION = 1
MAX_RECENT = 10


@dataclass(frozen=True)
class RecentProject:
    path: Path
    name: str
    opened_at: str

    @property
    def available(self) -> bool:
        return self.path.is_dir()


def recent_projects_path(config: AppConfig) -> Path:
    return config.data_dir / RECENT_FILE


def _same_folder(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:  # one of them is missing: compare the spelling
        return os.path.normcase(str(first)) == os.path.normcase(str(second))


def remember(
    entries: Sequence[RecentProject], path: Path, name: str, opened_at: str
) -> list[RecentProject]:
    """Put ``path`` first, dropping older entries for the same folder."""
    path = Path(path).resolve()
    kept = [entry for entry in entries if not _same_folder(entry.path, path)]
    return [RecentProject(path, name, opened_at), *kept][:MAX_RECENT]


def forget(entries: Sequence[RecentProject], path: Path) -> list[RecentProject]:
    return [entry for entry in entries if not _same_folder(entry.path, Path(path))]


def load_recent(path: Path) -> list[RecentProject]:
    """Read the list; a missing file is an empty list, a damaged one is reported."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise ConfigurationError(
            f"The recent-projects list could not be read: {exc}", details={"path": str(path)}
        ) from exc
    if not isinstance(raw, dict) or raw.get("schema_version") != RECENT_SCHEMA_VERSION:
        raise ConfigurationError(
            "The recent-projects list has an unknown format", details={"path": str(path)}
        )
    entries = []
    for item in raw.get("projects", []):
        try:
            folder = Path(item["path"])
            if not folder.is_absolute():
                continue
            entries.append(RecentProject(folder, str(item["name"]), str(item["opened_at"])))
        except (KeyError, TypeError):
            continue  # one damaged entry does not hide the others
    return entries[:MAX_RECENT]


def save_recent(path: Path, entries: Sequence[RecentProject]) -> None:
    payload = {
        "schema_version": RECENT_SCHEMA_VERSION,
        "projects": [
            {"path": str(entry.path), "name": entry.name, "opened_at": entry.opened_at}
            for entry in entries[:MAX_RECENT]
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, payload)

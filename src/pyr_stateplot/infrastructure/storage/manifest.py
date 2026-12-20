"""Building ``manifest.json`` (manifest version 1, ADR-006 and ADR-007).

The manifest lists ``project.json`` (hashed from disk), the database (no hash:
it changes on every write and SQLite verifies it) and every file the database
registers, with the checksum and size recorded in the database. Using the
database values means a damaged file can never be "blessed" by rebuilding the
manifest from what is currently on disk.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pyr_stateplot.infrastructure.database.dataset_repository import RegisteredFile
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.json_files import write_json_atomic

PROJECT_FILE = "project.json"
DATABASE_FILE = "project.sqlite"
MANIFEST_FILE = "manifest.json"
MANIFEST_VERSION = 1
FIXED_FILES = frozenset({PROJECT_FILE, DATABASE_FILE})


def write_manifest(
    root: Path, project_id: str, generated_at: str, registered: Iterable[RegisteredFile]
) -> None:
    project_file = root / PROJECT_FILE
    files: list[dict[str, Any]] = [
        {
            "path": PROJECT_FILE,
            "role": "project_identity",
            "sha256": sha256_file(project_file),
            "size_bytes": project_file.stat().st_size,
        },
        {"path": DATABASE_FILE, "role": "project_database", "sha256": None},
    ]
    for item in sorted(registered, key=lambda f: f.relative_path):
        files.append(
            {
                "path": item.relative_path,
                "role": item.role,
                "sha256": item.sha256,
                "size_bytes": item.size_bytes,
            }
        )
    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "project_id": project_id,
        "generated_at": generated_at,
        "files": files,
    }
    write_json_atomic(root / MANIFEST_FILE, manifest)

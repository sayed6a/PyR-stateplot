"""Portable project archives: contents, manifest and entry-name rules (P6, ADR-013).

Standard library only. An archive is a ZIP file holding::

    archive.json     what the archive contains, with a checksum for every other file
    README.txt       how to open it
    environment/     software versions and lock files
    project/         the project folder
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

ARCHIVE_FORMAT = "pyr-stateplot-archive"
ARCHIVE_VERSION = 1
MANIFEST_NAME = "archive.json"
README_NAME = "README.txt"
ENVIRONMENT_PREFIX = "environment/"
PROJECT_PREFIX = "project/"
MAX_ENTRIES = 100_000
MAX_MANIFEST_BYTES = 64 * 1024 * 1024
MAX_NAME_LENGTH = 1_000

_FORBIDDEN_CHARACTERS = frozenset('<>:"\\|?*')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"{port}{n}" for port in ("COM", "LPT") for n in range(1, 10)
}
_HEX = frozenset("0123456789abcdef")


@dataclass(frozen=True)
class ArchiveOptions:
    include_exports: bool = True  # files already exported from graphs, figures and reports
    hide_local_folders: bool = True  # leave out where files were on this computer

    def to_dict(self) -> dict[str, bool]:
        return {
            "include_exports": self.include_exports,
            "hide_local_folders": self.hide_local_folders,
        }


@dataclass(frozen=True)
class ArchiveFile:
    path: str  # inside the archive
    role: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class ArchiveManifest:
    project_id: str
    project_name: str
    created_at: str
    app_version: str
    database_schema_version: int
    options: ArchiveOptions
    files: tuple[ArchiveFile, ...]
    notes: tuple[str, ...] = ()

    @property
    def total_bytes(self) -> int:
        return sum(f.size_bytes for f in self.files)

    @property
    def project_files(self) -> tuple[ArchiveFile, ...]:
        return tuple(f for f in self.files if f.path.startswith(PROJECT_PREFIX))

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": ARCHIVE_FORMAT,
            "archive_version": ARCHIVE_VERSION,
            "project_id": self.project_id,
            "project_name": self.project_name,
            "created_at": self.created_at,
            "app_version": self.app_version,
            "database_schema_version": self.database_schema_version,
            "options": self.options.to_dict(),
            "notes": list(self.notes),
            "files": [
                {"path": f.path, "role": f.role, "size_bytes": f.size_bytes, "sha256": f.sha256}
                for f in self.files
            ],
        }

    @classmethod
    def from_dict(cls, data: Any) -> ArchiveManifest:
        """Read an untrusted manifest. ``ValueError`` says what is wrong with it."""
        if not isinstance(data, dict) or data.get("format") != ARCHIVE_FORMAT:
            raise ValueError("it was not made by PyR stateplot")
        version = data.get("archive_version")
        if type(version) is not int or version < 1:
            raise ValueError("its version is not recorded")
        if version > ARCHIVE_VERSION:
            raise ValueError("it was made by a newer version of PyR stateplot")
        for key in ("project_id", "project_name", "created_at", "app_version"):
            if type(data.get(key)) is not str:
                raise ValueError(f"'{key}' is missing")
        if type(data.get("database_schema_version")) is not int:
            raise ValueError("'database_schema_version' is missing")
        options, entries = data.get("options"), data.get("files")
        if not isinstance(options, dict) or not isinstance(entries, list):
            raise ValueError("its list of files is missing")
        files = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("its list of files is damaged")
            path, role = entry.get("path"), entry.get("role")
            size, digest = entry.get("size_bytes"), entry.get("sha256")
            if type(path) is not str or type(role) is not str:
                raise ValueError("its list of files is damaged")
            if type(size) is not int or size < 0:
                raise ValueError(f"the size of {path!r} is not recorded")
            if type(digest) is not str or len(digest) != 64 or not set(digest) <= _HEX:
                raise ValueError(f"the checksum of {path!r} is not recorded")
            files.append(ArchiveFile(path, role, size, digest))
        return cls(
            project_id=data["project_id"],
            project_name=data["project_name"],
            created_at=data["created_at"],
            app_version=data["app_version"],
            database_schema_version=data["database_schema_version"],
            options=ArchiveOptions(
                include_exports=options.get("include_exports") is True,
                hide_local_folders=options.get("hide_local_folders") is True,
            ),
            files=tuple(files),
            notes=tuple(n for n in data.get("notes") or () if isinstance(n, str)),
        )


@dataclass(frozen=True)
class ArchiveExport:
    """A finished, checked archive."""

    path: str
    sha256: str
    size_bytes: int
    manifest: ArchiveManifest
    # Files in the project folder that are not part of the project. Shown to the user and
    # never written into the archive: even a file's name can be private.
    left_out: tuple[str, ...] = field(default=())


def unsafe_name(name: str) -> str | None:
    """Why ``name`` cannot be an archive entry, or None when it is safe everywhere."""
    if not name or len(name) > MAX_NAME_LENGTH:
        return "its name is empty or too long"
    if name.startswith("/"):
        return "it is an absolute path"
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in name):
        return "its name contains control characters"
    if any(c in _FORBIDDEN_CHARACTERS for c in name):
        return "its name contains characters that are not allowed in file names"
    for part in name.split("/"):
        if part in ("", ".", ".."):
            return "its path leaves the folder or is malformed"
        if part != part.strip() or part.endswith("."):
            return "a part of its path starts or ends with a space or ends with a dot"
        if part.split(".")[0].upper() in _RESERVED:
            return "its name is reserved by Windows"
    return None


def name_problems(names: Iterable[str]) -> list[str]:
    """Everything wrong with the entry names of one archive."""
    problems = []
    seen: dict[str, str] = {}
    for name in names:
        reason = unsafe_name(name)
        if reason is not None:
            problems.append(f"{name!r}: {reason}")
            continue
        key = _key(name)
        if key in seen:
            problems.append(f"{name!r}: it has the same name as {seen[key]!r}")
        seen[key] = name
    for key, name in seen.items():
        parts = key.split("/")
        for depth in range(1, len(parts)):
            parent = "/".join(parts[:depth])
            if parent in seen:
                problems.append(f"{name!r}: {seen[parent]!r} is both a file and a folder")
    return problems


def _key(name: str) -> str:
    """Two names with one key are the same file on macOS or Windows."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())

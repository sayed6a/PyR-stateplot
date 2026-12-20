"""Managed-file helpers: checksummed copies and safe file names."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

_CHUNK = 1024 * 1024
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10)
}
MAX_FILE_NAME_LENGTH = 120


def copy_with_checksum(source: Path, destination: Path) -> tuple[str, int]:
    """Copy ``source`` to a new file ``destination`` in one pass; return (sha256, size).

    The destination must not exist. Data are flushed to disk before returning.
    """
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as src, destination.open("xb") as dst:
        while chunk := src.read(_CHUNK):
            digest.update(chunk)
            dst.write(chunk)
            size += len(chunk)
        dst.flush()
        os.fsync(dst.fileno())
    return digest.hexdigest(), size


def safe_file_name(name: str, fallback: str = "source") -> str:
    """A portable file name based on ``name`` (Windows-reserved characters replaced)."""
    path = Path(name)
    suffix = _UNSAFE.sub("_", path.suffix)[:16]
    stem = _UNSAFE.sub("_", path.stem).strip(" .")
    if not stem or stem.upper().split(".")[0] in _WINDOWS_RESERVED:
        stem = fallback
    return stem[: MAX_FILE_NAME_LENGTH - len(suffix)] + suffix

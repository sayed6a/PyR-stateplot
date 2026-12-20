"""Project-relative path handling with containment checks.

Paths stored in project files are relative, use forward slashes and must stay
inside the project root after resolving symbolic links. Absolute paths, drive
letters, backslashes, '.' and '..' segments are rejected (path traversal guard).
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath

from pyr_stateplot.domain.errors import PathContainmentError


def resolve_inside(root: Path, relative: str) -> Path:
    """Return ``root / relative`` after verifying it cannot escape ``root``."""
    if not isinstance(relative, str) or not relative or relative != relative.strip():
        raise PathContainmentError(f"Invalid project-relative path: {relative!r}")
    if "\\" in relative or "\x00" in relative:
        raise PathContainmentError(f"Path must use forward slashes only: {relative!r}")
    posix = PurePosixPath(relative)
    if posix.is_absolute() or PureWindowsPath(relative).drive:
        raise PathContainmentError(f"Path must be relative to the project: {relative!r}")
    if any(part in ("", ".", "..") for part in relative.split("/")):
        raise PathContainmentError(f"Path contains '.', '..' or empty segments: {relative!r}")
    candidate = root.joinpath(*posix.parts)
    resolved_root = root.resolve()
    if not candidate.resolve().is_relative_to(resolved_root):
        raise PathContainmentError(
            f"Path resolves outside the project folder: {relative!r}",
            user_action="Remove the link or move the file inside the project folder.",
        )
    return candidate


def to_relative(root: Path, path: Path) -> str:
    """Return ``path`` as a forward-slash path relative to ``root`` (must be inside)."""
    relative = path.resolve().relative_to(root.resolve())
    text = relative.as_posix()
    resolve_inside(root, text)
    return text

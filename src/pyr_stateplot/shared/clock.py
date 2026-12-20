"""Timestamps. All stored timestamps are UTC, ISO 8601, millisecond precision, 'Z' suffix."""

from __future__ import annotations

from datetime import UTC, datetime


def utc_now_iso() -> str:
    """Return the current UTC time, for example ``'2026-11-15T22:53:21.443Z'``."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")

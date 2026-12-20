"""Identifier utilities.

PRD v1.1 stores record identifiers as ``TEXT`` primary keys and the project file
as a UUID. Identifiers are random version-4 UUIDs in canonical lower-case,
hyphenated form, so they are unique without coordination and sort-order-free.
"""

from __future__ import annotations

import uuid


def new_id() -> str:
    """Return a new random identifier, for example ``'3f2b…-…'`` (36 characters)."""
    return str(uuid.uuid4())


def is_valid_id(value: object) -> bool:
    """Return True if ``value`` is a canonical lower-case version-4 UUID string."""
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return False
    return parsed.version == 4 and str(parsed) == value

"""Typed application errors with stable, machine-readable codes.

Errors carry a ``code`` that stays stable across releases so that the user
interface, logs and process boundaries (for example the R runner) can report
failures in a structured way instead of parsing message text.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class PyrStateplotError(Exception):
    """Base class for all errors raised deliberately by PyR stateplot."""

    code: str = "pyr_stateplot_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.details: dict[str, Any] = dict(details or {})

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable description of the error."""
        return {"code": self.code, "message": self.message, "details": dict(self.details)}


class ConfigurationError(PyrStateplotError):
    """Invalid or inconsistent application configuration."""

    code = "configuration_error"


class EnvironmentCheckError(PyrStateplotError):
    """A required runtime component is missing, unsupported or unusable."""

    code = "environment_check_error"

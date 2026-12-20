"""Project identity and integrity-report value objects (standard library only)."""

from __future__ import annotations

import enum
import unicodedata
from dataclasses import dataclass, field

from pyr_stateplot.domain.errors import InvalidProjectNameError

PROJECT_FORMAT_VERSION = 1
MAX_PROJECT_NAME_LENGTH = 200


def validate_project_name(name: str) -> str:
    """Return the trimmed display name, or raise :class:`InvalidProjectNameError`."""
    if not isinstance(name, str):
        raise InvalidProjectNameError("Project name must be text")
    cleaned = name.strip()
    if not cleaned:
        raise InvalidProjectNameError(
            "Project name is empty", user_action="Enter a name for the project."
        )
    if len(cleaned) > MAX_PROJECT_NAME_LENGTH:
        raise InvalidProjectNameError(
            f"Project name is longer than {MAX_PROJECT_NAME_LENGTH} characters",
            user_action="Shorten the project name.",
        )
    if any(unicodedata.category(ch) == "Cc" for ch in cleaned):
        raise InvalidProjectNameError(
            "Project name contains control characters",
            user_action="Remove tabs, line breaks and other control characters.",
        )
    return cleaned


@dataclass(frozen=True)
class ProjectIdentity:
    """The project's stable identity. The database row is authoritative (ADR-006)."""

    project_id: str
    name: str
    description: str | None
    created_at: str
    updated_at: str


class Severity(enum.Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class IntegrityIssue:
    severity: Severity
    code: str
    message: str
    path: str | None = None


@dataclass
class IntegrityReport:
    """Result of a read-only integrity inspection of a project folder."""

    root: str
    issues: list[IntegrityIssue] = field(default_factory=list)
    project_id: str | None = None
    project_format_version: int | None = None
    database_schema_version: int | None = None
    pending_migrations: list[int] = field(default_factory=list)

    def add(self, severity: Severity, code: str, message: str, path: str | None = None) -> None:
        self.issues.append(IntegrityIssue(severity, code, message, path))

    def errors(self) -> list[IntegrityIssue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    def warnings(self) -> list[IntegrityIssue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]

    def has_code(self, code: str) -> bool:
        return any(issue.code == code for issue in self.issues)

    @property
    def ok(self) -> bool:
        """True when there are no errors (pending migrations are reported separately)."""
        return not self.errors()


@dataclass(frozen=True)
class FileProblem:
    """A managed file that is missing or no longer matches its recorded checksum."""

    relative_path: str
    sha256: str
    size_bytes: int | None
    missing: bool  # False: present but changed


@dataclass(frozen=True)
class RestoreResult:
    restored: tuple[str, ...]
    unresolved: tuple[str, ...]  # still referenced by the project, never removed from it

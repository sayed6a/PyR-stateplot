"""Project and dataset errors. Each carries a stable code and an actionable user message."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from pyr_stateplot.shared.errors import PyrStateplotError

if TYPE_CHECKING:
    from pyr_stateplot.domain.project import IntegrityReport


class ProjectError(PyrStateplotError):
    """Base class for errors about a project folder or its database."""

    code = "project_error"

    def __init__(
        self,
        message: str,
        *,
        user_action: str | None = None,
        code: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)
        self.user_action = user_action

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        data["user_action"] = self.user_action
        return data


class OutOfMemoryError(ProjectError):
    """The computer had no memory left for an operation; Python's own error has no text."""

    code = "out_of_memory"

    def __init__(self) -> None:
        super().__init__(
            "There was not enough memory to finish this",
            user_action="Close other programs and try again, or work with fewer rows or columns.",
        )


class DamagedRecordError(ProjectError):
    """A record in the project database that this version cannot read."""

    code = "record_damaged"

    def __init__(self, what: str, reason: str) -> None:
        super().__init__(
            f"The project holds {what} that cannot be read ({reason}). The record was made by "
            "a newer version, is damaged, or was altered outside PyR stateplot",
            user_action="Open the project with the newest version. If that does not help, "
            "import an archive of the project.",
        )


class InvalidProjectNameError(ProjectError):
    code = "invalid_project_name"


class ProjectNotFoundError(ProjectError):
    code = "project_not_found"


class ProjectAlreadyExistsError(ProjectError):
    code = "project_already_exists"


class ProjectAlreadyOpenError(ProjectError):
    code = "project_already_open"


class ProjectLockedError(ProjectError):
    """Another copy of the application (or another window) holds the project's lock."""

    code = "project_locked"


class PathContainmentError(ProjectError):
    """A project-relative path is malformed or resolves outside the project root."""

    code = "path_outside_project"


class IncompatibleProjectError(ProjectError):
    """The project uses a format or schema version this application cannot open."""

    code = "incompatible_project"


class MigrationRequiredError(ProjectError):
    """The project database is older than this application and needs an explicit upgrade."""

    code = "migration_required"


class MigrationError(ProjectError):
    code = "migration_failed"


class ProjectIntegrityError(ProjectError):
    """Integrity checks failed; the project was not opened for writing."""

    code = "project_integrity_error"

    def __init__(self, report: IntegrityReport, **kwargs: Any) -> None:
        summary = "; ".join(issue.message for issue in report.errors()) or "integrity check failed"
        super().__init__(f"Project cannot be opened: {summary}", **kwargs)
        self.report = report


class DatasetError(ProjectError):
    """Base class for dataset import, storage and access errors."""

    code = "dataset_error"


class InvalidImportOptionsError(DatasetError):
    code = "invalid_import_options"


class InvalidColumnSpecError(DatasetError):
    code = "invalid_column_spec"


class DatasetImportError(DatasetError):
    """The source could not be imported; ``issues`` lists every blocking problem."""

    code = "import_failed"

    def __init__(self, message: str, issues: Sequence[Any] = (), **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details["issues"] = [issue.to_dict() for issue in issues]
        super().__init__(message, details=details, **kwargs)
        self.issues = list(issues)


class ImportCancelledError(DatasetError):
    code = "import_cancelled"


class DatasetNotFoundError(DatasetError):
    code = "dataset_not_found"


class DuplicateDatasetNameError(DatasetError):
    code = "duplicate_dataset_name"


class DatasetFileError(DatasetError):
    """A stored dataset file is missing, unreadable or does not match its checksum."""

    code = "dataset_file_damaged"


class ExperimentError(ProjectError):
    """Base class for experimental-design errors."""

    code = "experiment_error"


class InvalidDesignError(ExperimentError):
    """The design or its dataset mapping has blocking problems; ``issues`` lists them."""

    code = "invalid_design"

    def __init__(self, message: str, issues: Sequence[Any] = (), **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details["issues"] = [issue.to_dict() for issue in issues]
        super().__init__(message, details=details, **kwargs)
        self.issues = list(issues)


class ExperimentNotFoundError(ExperimentError):
    code = "experiment_not_found"


class DuplicateExperimentNameError(ExperimentError):
    code = "duplicate_experiment_name"


class DatasetLinkError(ExperimentError):
    """A dataset version is already mapped to the experiment, or a mapping cannot be stored."""

    code = "dataset_link_conflict"


class AnalysisError(ProjectError):
    """Base class for statistical-analysis errors."""

    code = "analysis_error"


class InvalidAnalysisError(AnalysisError):
    """The analysis cannot run on this input; ``issues`` lists every blocking problem."""

    code = "invalid_analysis"

    def __init__(self, message: str, issues: Sequence[Any] = (), **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details["issues"] = [issue.to_dict() for issue in issues]
        super().__init__(message, details=details, **kwargs)
        self.issues = list(issues)


class AnalysisUnavailableError(AnalysisError):
    """The statistics runtime is missing or unsupported."""

    code = "analysis_runtime_unavailable"


class GraphicsError(ProjectError):
    """Base class for graph and figure errors."""

    code = "graphics_error"


class InvalidGraphicError(GraphicsError):
    """A graph or figure cannot be drawn or saved; ``issues`` lists every problem."""

    code = "invalid_graphic"

    def __init__(self, message: str, issues: Sequence[Any] = (), **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details["issues"] = [issue.to_dict() for issue in issues]
        super().__init__(message, details=details, **kwargs)
        self.issues = list(issues)


class GraphicNotFoundError(GraphicsError):
    code = "graphic_not_found"


class DuplicateGraphicNameError(GraphicsError):
    code = "duplicate_graphic_name"


class UnacknowledgedWarningsError(InvalidGraphicError):
    """Exporting needs the user to accept the listed warnings first."""

    code = "warnings_not_acknowledged"


class ExportFailedError(GraphicsError):
    code = "export_failed"


class RenderError(GraphicsError):
    """The graphic cannot be drawn at this size, or an image cannot be read."""

    code = "render_failed"


class ReportError(ProjectError):
    """Base class for report errors."""

    code = "report_error"


class ReportNotFoundError(ReportError):
    code = "report_not_found"


class DuplicateReportNameError(ReportError):
    code = "duplicate_report_name"


class ExportCancelledError(ReportError):
    code = "export_cancelled"


class ArchiveError(ProjectError):
    """A project archive could not be written or read."""

    code = "archive_error"


class InvalidArchiveError(ArchiveError):
    """The file is not a project archive, is damaged, or holds something unsafe."""

    code = "invalid_archive"


class ArchiveCancelledError(ArchiveError):
    code = "archive_cancelled"


class RecoveryError(ProjectError):
    """A project could not be repaired."""

    code = "recovery_failed"


class TransformationError(DatasetError):
    """An edit or transformation was refused; ``problems`` lists each reason, with rows."""

    code = "transformation_refused"

    def __init__(self, message: str, problems: Sequence[str] = (), **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details["problems"] = list(problems)
        super().__init__(message, details=details, **kwargs)
        self.problems = list(problems)

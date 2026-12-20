"""Steps shared by graph, figure and report exports."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pyr_stateplot import __version__
from pyr_stateplot.application.ports import GraphicsRenderer, GraphicsStore, RenderItem
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.errors import (
    ExportFailedError,
    InvalidGraphicError,
    ProjectError,
    UnacknowledgedWarningsError,
)
from pyr_stateplot.domain.graphics import (
    MAX_DPI,
    MIN_DPI,
    ExportFormat,
    ExportRecord,
    GraphicIssue,
)
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.shared.ids import new_id


def check_open(session: ProjectSession) -> None:
    if session.closed:
        raise ProjectError(
            "The project is closed", code="project_closed", user_action="Open the project."
        )


def raise_for_errors(what: str, issues: Iterable[GraphicIssue]) -> None:
    errors = [i for i in issues if i.severity is Severity.ERROR]
    if errors:
        raise InvalidGraphicError(
            f"The {what}: " + "; ".join(i.message for i in errors[:3]),
            errors,
            user_action=errors[0].user_action,
        )


def accepted_warnings(
    kind: str, issues: Sequence[GraphicIssue], acknowledged: bool
) -> list[GraphicIssue]:
    """The warnings the user accepted. Errors, and warnings not accepted, stop the export."""
    raise_for_errors(f"{kind} cannot be exported", issues)
    warnings = [i for i in issues if i.severity is Severity.WARNING]
    if warnings and not acknowledged:
        raise UnacknowledgedWarningsError(
            "Check before exporting: " + "; ".join(i.message for i in warnings),
            warnings,
            user_action="Correct the listed points, or accept them and export again.",
        )
    return warnings


@contextmanager
def new_files() -> Iterator[list[Path]]:
    """Files added to the list are removed again if the export does not finish."""
    written: list[Path] = []
    try:
        yield written
    except OSError as exc:
        _remove(written)
        raise ExportFailedError(
            f"The file could not be written: {exc.strerror or exc}",
            user_action="Check free disk space and folder permissions.",
        ) from exc
    except BaseException:
        _remove(written)
        raise


def write_description(path: Path, details: dict[str, Any]) -> None:
    """The description file beside an export, for readers and other programs."""
    path.write_text(
        json.dumps(details, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def export_files(
    store: GraphicsStore,
    renderer: GraphicsRenderer,
    items: Sequence[RenderItem],
    *,
    kind: str,
    object_id: str,
    name: str,
    revision: int,
    width_mm: float,
    height_mm: float,
    formats: Sequence[ExportFormat],
    dpi: int,
    issues: Sequence[GraphicIssue],
    acknowledge_warnings: bool,
    metadata: dict[str, Any],
) -> list[ExportRecord]:
    """Write, verify and record one file per format, plus a description beside them.

    Warnings (an out-of-date result, rows that are not drawn ...) stop the export unless
    they were accepted; accepted warnings are recorded with the files.
    """
    if not formats:
        raise InvalidGraphicError("No export format was chosen")
    if not MIN_DPI <= dpi <= MAX_DPI:
        raise InvalidGraphicError(f"The resolution must be {MIN_DPI} to {MAX_DPI} dpi")
    warnings = accepted_warnings(kind, issues, acknowledge_warnings)
    info = renderer.info().to_dict()
    base = store.export_base(kind, name)
    created = store.timestamp()
    details = {
        **metadata,
        "kind": kind,
        "id": object_id,
        "name": name,
        "revision": revision,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "dpi": dpi,
        "renderer": info,
        "accepted_warnings": [i.to_dict() for i in warnings],
        "app_version": __version__,
        "created_at": created,
    }
    records = []
    with new_files() as written:
        for format in dict.fromkeys(formats):
            path = base.with_name(f"{base.name}.{format}")
            written.append(path)
            renderer.export(items, width_mm, height_mm, path, format, dpi=dpi, title=name)
            problems = renderer.check_export(path, format, width_mm, height_mm, dpi)
            if problems:
                raise ExportFailedError(
                    f"The {format.upper()} file is not correct: {'; '.join(problems)}"
                )
            sha256, size = store.file_facts(path)
            records.append(
                ExportRecord(
                    export_id=new_id(),
                    graph_id=object_id if kind == "graph" else None,
                    figure_id=object_id if kind == "figure" else None,
                    source_revision=revision,
                    format=format,
                    relative_path=store.relative(path),
                    sha256=sha256,
                    size_bytes=size,
                    width_mm=width_mm,
                    height_mm=height_mm,
                    dpi=dpi if format.is_raster else None,
                    renderer=info,
                    metadata=details,
                    created_at=created,
                )
            )
        details["files"] = {Path(r.relative_path).name: r.sha256 for r in records}
        sidecar = base.with_name(base.name + ".json")
        written.append(sidecar)
        write_description(sidecar, details)
        for record in records:
            store.record_export(record)
    return records


def _remove(paths: Iterable[Path]) -> None:
    """Remove only files this export just created."""
    for path in paths:
        path.unlink(missing_ok=True)

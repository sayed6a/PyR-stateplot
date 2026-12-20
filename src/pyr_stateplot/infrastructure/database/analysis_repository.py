"""SQL for analyses, immutable revisions, execution records, results and artifacts."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pyr_stateplot.domain.analysis import (
    AnalysisRun,
    ArtifactRecord,
    ExecutionRecord,
    ExecutionStatus,
    FailureKind,
    ReviewStatus,
)
from pyr_stateplot.domain.analysis_records import (
    AnyConfiguration,
    AnyResult,
    configuration_from_dict,
    result_from_dict,
)
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.shared.ids import new_id


def _json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


def has_analysis_tables(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'analysis_executions'"
    ).fetchone()
    return row is not None


def find_analysis(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute("SELECT analysis_id FROM analyses WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def insert_analysis(conn: sqlite3.Connection, project: str, name: str, now: str) -> str:
    analysis_id = new_id()
    conn.execute(
        "INSERT INTO analyses (analysis_id, project_id, name, created_at) VALUES (?, ?, ?, ?)",
        (analysis_id, project, name, now),
    )
    return analysis_id


def next_revision(conn: sqlite3.Connection, analysis_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(revision), 0) + 1 FROM analysis_revisions WHERE analysis_id = ?",
        (analysis_id,),
    ).fetchone()
    return int(row[0])


def insert_revision(
    conn: sqlite3.Connection,
    analysis_id: str,
    revision: int,
    config: AnyConfiguration,
    design_validation_id: str | None,
    now: str,
) -> None:
    conn.execute(
        "INSERT INTO analysis_revisions (analysis_id, revision, dataset_version_id, method_id, "
        "configuration_json, execution_status, created_at, review_status, experiment_id, "
        "design_validation_id) VALUES (?, ?, ?, ?, ?, 'running', ?, 'not_reviewed', ?, ?)",
        (
            analysis_id,
            revision,
            config.dataset_version_id,
            str(config.method),
            _json(config.to_dict()),
            now,
            config.experiment_id,
            design_validation_id,
        ),
    )


def insert_execution(
    conn: sqlite3.Connection, analysis_id: str, revision: int, engine: str, now: str
) -> str:
    execution_id = new_id()
    conn.execute(
        "INSERT INTO analysis_executions (execution_id, analysis_id, revision, status, engine, "
        "started_at) VALUES (?, ?, ?, 'running', ?, ?)",
        (execution_id, analysis_id, revision, engine, now),
    )
    return execution_id


def finish_execution(
    conn: sqlite3.Connection,
    execution_id: str,
    analysis_id: str,
    revision: int,
    *,
    status: ExecutionStatus,
    failure_kind: FailureKind | None,
    message: str | None,
    engine_version: str | None,
    runtime: dict[str, Any],
    exit_code: int | None,
    duration: float | None,
    now: str,
) -> None:
    error = None if message is None else _json({"kind": failure_kind, "message": message})
    conn.execute(
        "UPDATE analysis_executions SET status = ?, failure_kind = ?, engine_version = ?, "
        "runtime_json = ?, exit_code = ?, finished_at = ?, duration_seconds = ?, error_json = ? "
        "WHERE execution_id = ?",
        (
            str(status),
            None if failure_kind is None else str(failure_kind),
            engine_version,
            _json(runtime),
            exit_code,
            now,
            duration,
            error,
            execution_id,
        ),
    )
    conn.execute(
        "UPDATE analysis_revisions SET execution_status = ? WHERE analysis_id = ? AND revision = ?",
        (str(status), analysis_id, revision),
    )


def insert_artifact(conn: sqlite3.Connection, execution_id: str, record: ArtifactRecord) -> None:
    conn.execute(
        "INSERT INTO analysis_artifacts (artifact_id, execution_id, kind, relative_path, sha256, "
        "size_bytes) VALUES (?, ?, ?, ?, ?, ?)",
        (
            new_id(),
            execution_id,
            record.kind,
            record.relative_path,
            record.sha256,
            record.size_bytes,
        ),
    )


def insert_result(
    conn: sqlite3.Connection, analysis_id: str, revision: int, result: AnyResult, now: str
) -> str:
    result_id = new_id()
    conn.execute(
        "INSERT INTO analysis_results (result_id, analysis_id, analysis_revision, result_json, "
        "created_at) VALUES (?, ?, ?, ?, ?)",
        (result_id, analysis_id, revision, _json(result.to_dict()), now),
    )
    return result_id


def running_executions(conn: sqlite3.Connection) -> list[tuple[str, str, int]]:
    if not has_analysis_tables(conn):
        return []
    return [
        (r[0], r[1], r[2])
        for r in conn.execute(
            "SELECT execution_id, analysis_id, revision FROM analysis_executions "
            "WHERE status = 'running' ORDER BY started_at"
        )
    ]


def load_run(conn: sqlite3.Connection, analysis_id: str, revision: int) -> AnalysisRun:
    row = conn.execute(
        "SELECT a.name, r.configuration_json, r.created_at, r.review_status, "
        "r.design_validation_id, e.execution_id, e.status, e.failure_kind, e.error_json, "
        "e.engine, e.engine_version, e.runtime_json, e.exit_code, e.started_at, e.finished_at, "
        "e.duration_seconds FROM analysis_revisions r JOIN analyses a "
        "ON a.analysis_id = r.analysis_id JOIN analysis_executions e "
        "ON e.analysis_id = r.analysis_id AND e.revision = r.revision "
        "WHERE r.analysis_id = ? AND r.revision = ?",
        (analysis_id, revision),
    ).fetchone()
    if row is None:
        raise ProjectError(
            f"No analysis revision {analysis_id!r}/{revision}", code="analysis_not_found"
        )
    artifacts = tuple(
        ArtifactRecord(r[0], r[1], r[2], r[3])
        for r in conn.execute(
            "SELECT kind, relative_path, sha256, size_bytes FROM analysis_artifacts "
            "WHERE execution_id = ? ORDER BY kind",
            (row[5],),
        )
    )
    error = json.loads(row[8]) if row[8] else {}
    execution = ExecutionRecord(
        execution_id=row[5],
        status=ExecutionStatus(row[6]),
        failure_kind=None if row[7] is None else FailureKind(row[7]),
        message=error.get("message"),
        engine=row[9],
        engine_version=row[10],
        runtime=json.loads(row[11]),
        exit_code=row[12],
        started_at=row[13],
        finished_at=row[14],
        duration_seconds=row[15],
        artifacts=artifacts,
    )
    result_row = conn.execute(
        "SELECT result_json, result_id FROM analysis_results "
        "WHERE analysis_id = ? AND analysis_revision = ?",
        (analysis_id, revision),
    ).fetchone()
    result = result_from_dict(json.loads(result_row[0])) if result_row else None
    return AnalysisRun(
        analysis_id=analysis_id,
        name=row[0],
        revision=revision,
        configuration=configuration_from_dict(json.loads(row[1])),
        created_at=row[2],
        review_status=ReviewStatus(row[3]),
        design_validation_id=row[4],
        execution=execution,
        result=result,
        result_id=result_row[1] if result_row else None,
    )


def all_revisions(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    if not has_analysis_tables(conn):
        return []
    return [
        (r[0], r[1])
        for r in conn.execute(
            "SELECT analysis_id, revision FROM analysis_revisions ORDER BY created_at, revision"
        )
    ]

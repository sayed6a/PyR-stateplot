"""Analysis persistence for one project folder (ADR-009).

A run is recorded in two steps so that an attempt is never lost:

1. ``start_run``: one transaction creates the immutable revision (configuration,
   dataset version, design validation) and an execution record in state
   ``running``.
2. ``finish_run``: the run's files (request, staged input, response, logs) are
   copied into ``analyses/results/<execution_id>/`` and checksummed; then one
   transaction records the artifacts, the final execution state, the result (if
   any) and a provenance event. The manifest is rebuilt afterwards.

If the application stops between the two, the execution stays ``running``;
``mark_interrupted`` records it as failed (``interrupted``) on the next open.
"""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path

from pyr_stateplot import __version__
from pyr_stateplot.domain.analysis import (
    AnalysisRun,
    ArtifactRecord,
    EngineOutcome,
    ExecutionStatus,
    FailureKind,
)
from pyr_stateplot.domain.analysis_records import AnyConfiguration
from pyr_stateplot.infrastructure.database import analysis_repository as repo
from pyr_stateplot.infrastructure.database import dataset_repository as datasets
from pyr_stateplot.infrastructure.database.connection import connect, stored_records, transaction
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.manifest import DATABASE_FILE, write_manifest
from pyr_stateplot.infrastructure.storage.paths import resolve_inside
from pyr_stateplot.shared.clock import utc_now_iso

RESULTS_DIR = "analyses/results"


class FileSystemAnalysisStore:
    def __init__(self, root: Path, *, now: Callable[[], str] = utc_now_iso) -> None:
        self.root = Path(root)
        self.now = now

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        return connect(self.root / DATABASE_FILE, read_only=read_only)

    def start_run(
        self,
        name: str,
        config: AnyConfiguration,
        design_validation_id: str | None,
        engine: str,
    ) -> tuple[str, int, str]:
        """Record the revision and a running execution. Returns (analysis, revision, execution)."""
        conn = self._connect()
        try:
            project = datasets.project_id(conn)
            now = self.now()
            with transaction(conn):
                analysis_id = repo.find_analysis(conn, name) or repo.insert_analysis(
                    conn, project, name, now
                )
                revision = repo.next_revision(conn, analysis_id)
                repo.insert_revision(conn, analysis_id, revision, config, design_validation_id, now)
                execution_id = repo.insert_execution(conn, analysis_id, revision, engine, now)
                datasets.record_event(
                    conn,
                    project,
                    "analysis.started",
                    "analysis_revision",
                    f"{analysis_id}/{revision}",
                    {
                        "analysis_id": analysis_id,
                        "revision": revision,
                        "execution_id": execution_id,
                        "method": str(config.method),
                        "dataset_version_id": config.dataset_version_id,
                        "design_validation_id": design_validation_id,
                        "app_version": __version__,
                    },
                    now,
                )
            return analysis_id, revision, execution_id
        finally:
            conn.close()

    def _store_artifacts(self, execution_id: str, files: dict[str, Path]) -> list[ArtifactRecord]:
        records = []
        folder = f"{RESULTS_DIR}/{execution_id}"
        target_dir = self.root / folder
        target_dir.mkdir(parents=True, exist_ok=True)
        for kind, source in sorted(files.items()):
            if not source.is_file():
                continue
            relative = f"{folder}/{kind}{source.suffix}"
            target = resolve_inside(self.root, relative)
            shutil.copyfile(source, target)
            records.append(
                ArtifactRecord(kind, relative, sha256_file(target), target.stat().st_size)
            )
        return records

    def finish_run(
        self, analysis_id: str, revision: int, execution_id: str, outcome: EngineOutcome
    ) -> AnalysisRun:
        artifacts = self._store_artifacts(execution_id, outcome.artifacts)
        runtime = outcome.runtime.to_dict() if outcome.runtime else {}
        conn = self._connect()
        try:
            project = datasets.project_id(conn)
            now = self.now()
            with transaction(conn):
                for record in artifacts:
                    repo.insert_artifact(conn, execution_id, record)
                repo.finish_execution(
                    conn,
                    execution_id,
                    analysis_id,
                    revision,
                    status=outcome.status,
                    failure_kind=outcome.failure_kind,
                    message=outcome.message,
                    engine_version=outcome.runtime.version if outcome.runtime else None,
                    runtime=runtime,
                    exit_code=outcome.exit_code,
                    duration=outcome.duration_seconds,
                    now=now,
                )
                if outcome.result is not None:
                    repo.insert_result(conn, analysis_id, revision, outcome.result, now)
                datasets.record_event(
                    conn,
                    project,
                    "analysis.executed",
                    "analysis_revision",
                    f"{analysis_id}/{revision}",
                    {
                        "execution_id": execution_id,
                        "status": str(outcome.status),
                        "failure_kind": outcome.failure_kind,
                        "engine": runtime.get("engine"),
                        "engine_version": runtime.get("version"),
                        "packages": runtime.get("packages", {}),
                        "artifacts": {a.kind: a.sha256 for a in artifacts},
                    },
                    now,
                )
        finally:
            conn.close()
        self.rebuild_manifest()
        return self.get_run(analysis_id, revision)

    def mark_interrupted(self) -> list[tuple[str, int]]:
        """Record executions left ``running`` by a previous session as interrupted failures."""
        conn = self._connect()
        try:
            stale = repo.running_executions(conn)
            if not stale:
                return []
            project = datasets.project_id(conn)
            now = self.now()
            with transaction(conn):
                for execution_id, analysis_id, revision in stale:
                    repo.finish_execution(
                        conn,
                        execution_id,
                        analysis_id,
                        revision,
                        status=ExecutionStatus.FAILED,
                        failure_kind=FailureKind.INTERRUPTED,
                        message="The application stopped before the analysis finished",
                        engine_version=None,
                        runtime={},
                        exit_code=None,
                        duration=None,
                        now=now,
                    )
                    datasets.record_event(
                        conn,
                        project,
                        "analysis.interrupted",
                        "analysis_revision",
                        f"{analysis_id}/{revision}",
                        {"execution_id": execution_id},
                        now,
                    )
            return [(a, r) for _, a, r in stale]
        finally:
            conn.close()

    def get_run(self, analysis_id: str, revision: int) -> AnalysisRun:
        conn = self._connect(read_only=True)
        try:
            with stored_records("an analysis"):
                return repo.load_run(conn, analysis_id, revision)
        finally:
            conn.close()

    def list_runs(self) -> list[AnalysisRun]:
        conn = self._connect(read_only=True)
        try:
            with stored_records("an analysis"):
                return [repo.load_run(conn, a, r) for a, r in repo.all_revisions(conn)]
        finally:
            conn.close()

    def rebuild_manifest(self) -> None:
        conn = self._connect(read_only=True)
        try:
            project = datasets.project_id(conn)
            registered = datasets.registered_files(conn)
        finally:
            conn.close()
        write_manifest(self.root, project, self.now(), registered)

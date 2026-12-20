"""Analysis runs on real projects: persistence, traceability, refusals, recovery."""

from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

from pyr_stateplot.application.analysis_service import AnalysisService
from pyr_stateplot.domain.analysis import ExecutionStatus, FailureKind, ReviewStatus
from pyr_stateplot.domain.errors import AnalysisUnavailableError, InvalidAnalysisError
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.database.connection import connect
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from pyr_stateplot.infrastructure.storage.analysis_store import FileSystemAnalysisStore
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from pyr_stateplot.infrastructure.storage.experiment_store import FileSystemExperimentStore
from tests.fixtures.analysis import REAL_RSCRIPT, StubEngine
from tests.fixtures.projects import DATABASE_FILE, MANIFEST_FILE, fake_clock, read_json
from tests.integration.test_experiments import DesignProject

SRC = Path(__file__).resolve().parents[2] / "src"
needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")


def service_for(engine) -> AnalysisService:
    clock = fake_clock(9000)
    return AnalysisService(
        lambda root: FileSystemAnalysisStore(root, now=clock),
        lambda root: FileSystemExperimentStore(root, now=clock),
        lambda root: FileSystemDatasetStore(root, now=clock),
        engine,
    )


@pytest.fixture
def isolated_tmp(tmp_path, monkeypatch):
    folder = tmp_path / "system-tmp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture
def project(tmp_path):
    p = DesignProject(tmp_path)
    yield p
    if not p.session.closed:
        p.session.close()


def reference_plan(project, data_files, service, name="reference_groups.csv"):
    info, version = project.create_reference(data_files)
    return (
        info,
        version,
        # The reference values are for the classical F test and Tukey HSD.
        service.plan_one_way_anova(
            project.session,
            info.experiment_id,
            version.dataset_version_id,
            variance_model="equal",
        ),
    )


@needs_r
def test_reference_run_is_persisted_and_traceable(project, data_files, isolated_tmp):
    service = service_for(REngine(Path(REAL_RSCRIPT)))
    info, version, plan = reference_plan(project, data_files, service)
    assert plan.ready and plan.issues == ()
    assert plan.configuration.levels == ("Control", "Treatment_A", "Treatment_B")
    run = service.run(project.session, plan)

    assert run.execution.status is ExecutionStatus.COMPLETED
    assert run.review_status is ReviewStatus.NOT_REVIEWED
    assert run.result.test.statistic == pytest.approx(61.0, abs=1e-10)
    validation = project.experiments.latest_validation(
        project.session, info.experiment_id, version.dataset_version_id
    )
    assert run.design_validation_id == validation.validation_id

    rows = project.rows
    assert rows(
        "SELECT revision, dataset_version_id, method_id, execution_status, review_status, "
        "experiment_id, design_validation_id FROM analysis_revisions"
    ) == [
        (
            1,
            version.dataset_version_id,
            "one_way_anova",
            "completed",
            "not_reviewed",
            info.experiment_id,
            validation.validation_id,
        )
    ]
    [(status, engine, engine_version, runtime_json, exit_code)] = rows(
        "SELECT status, engine, engine_version, runtime_json, exit_code FROM analysis_executions"
    )
    runtime = json.loads(runtime_json)
    assert (status, engine, exit_code) == ("completed", "R", 0)
    assert engine_version.startswith("4.") and runtime["packages"]["jsonlite"]
    assert runtime["executable"] == REAL_RSCRIPT
    config = json.loads(rows("SELECT configuration_json FROM analysis_revisions")[0][0])
    assert config["alpha"] == 0.05 and config["confidence_level"] == 0.95
    assert config["levels"] == ["Control", "Treatment_A", "Treatment_B"]
    assert rows("SELECT COUNT(*) FROM analysis_results") == [(1,)]

    artifacts = rows("SELECT kind, relative_path, sha256 FROM analysis_artifacts ORDER BY kind")
    assert [a[0] for a in artifacts] == ["input", "request", "response", "stderr", "stdout"]
    for _, relative, sha in artifacts:
        assert sha256_file(project.root / relative) == sha
    manifest = {f["path"]: f["sha256"] for f in read_json(project.root, MANIFEST_FILE)["files"]}
    assert all(manifest[relative] == sha for _, relative, sha in artifacts)
    events = [r[0] for r in rows("SELECT event_type FROM provenance_events ORDER BY rowid")]
    assert events[-2:] == ["analysis.started", "analysis.executed"]
    assert project.projects.inspect_project(project.root).issues == []
    assert list(isolated_tmp.iterdir()) == []  # temporary files removed after recording

    again = service.rerun(project.session, run)
    assert (again.analysis_id, again.revision) == (run.analysis_id, 2)
    assert again.result.test.statistic == pytest.approx(run.result.test.statistic, abs=0)
    assert [r.revision for r in service.list_runs(project.session)] == [1, 2]


@needs_r
def test_revisions_results_and_artifacts_are_immutable(project, data_files, isolated_tmp):
    service = service_for(REngine(Path(REAL_RSCRIPT)))
    _, _, plan = reference_plan(project, data_files, service)
    service.run(project.session, plan)
    conn = connect(project.root / DATABASE_FILE)
    try:
        for sql, fragment in (
            ("UPDATE analysis_revisions SET configuration_json = '{}'", "immutable"),
            ("UPDATE analysis_revisions SET execution_status = 'failed'", "final execution"),
            ("DELETE FROM analysis_revisions", "cannot be deleted"),
            ("UPDATE analysis_executions SET status = 'failed'", "finished execution"),
            ("UPDATE analysis_results SET result_json = '{}'", "immutable"),
            ("DELETE FROM analysis_artifacts", "cannot be deleted"),
        ):
            with pytest.raises(sqlite3.IntegrityError, match=fragment):
                conn.execute(sql)
        conn.execute(
            "UPDATE analysis_revisions SET review_status = 'accepted'"
        )  # review is separate
    finally:
        conn.close()


CHILD = """
import json, sys
from pathlib import Path
from pyr_stateplot.bootstrap.services import create_analysis_service, create_project_service
projects, analyses = create_project_service(), create_analysis_service()
with projects.open_project(Path(sys.argv[1])) as session:
    [run] = analyses.list_runs(session)
print(json.dumps({"status": str(run.execution.status), "f": run.result.test.statistic,
                  "df": [run.result.test.df_numerator, run.result.test.df_denominator],
                  "artifacts": len(run.execution.artifacts), "review": str(run.review_status)}))
"""


@needs_r
def test_result_survives_reopen_in_a_new_process(tmp_path, data_files):
    project = DesignProject(tmp_path)
    service = service_for(REngine(Path(REAL_RSCRIPT)))
    _, _, plan = reference_plan(project, data_files, service)
    service.run(project.session, plan)
    project.session.close()
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(CHILD), str(project.root)],
        capture_output=True,
        text=True,
        timeout=120,
        env=dict(os.environ, PYTHONPATH=str(SRC)),
        check=False,
    )
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["status"] == "completed" and state["df"] == [2, 15]
    assert state["f"] == pytest.approx(61.0, abs=1e-10)
    assert state["artifacts"] == 5 and state["review"] == "not_reviewed"


def test_invalid_designs_and_missing_outcomes_are_refused(project, data_files):
    service = service_for(StubEngine())
    info, _ = project.create_reference(data_files)
    duplicate = project.import_with_roles(data_files["duplicate_unit_id.csv"], "dup")
    project.experiments.map_dataset(project.session, info.experiment_id, project.mapping(duplicate))
    project.experiments.validate(project.session, info.experiment_id, duplicate.dataset_version_id)
    plan = service.plan_one_way_anova(
        project.session, info.experiment_id, duplicate.dataset_version_id
    )
    assert not plan.ready and [i.code for i in plan.issues] == ["design_invalid"]
    with pytest.raises(InvalidAnalysisError):
        service.run(project.session, plan)

    blank = project.import_with_roles(data_files["missing_response_blank.csv"], "blank")
    project.experiments.map_dataset(project.session, info.experiment_id, project.mapping(blank))
    project.experiments.validate(project.session, info.experiment_id, blank.dataset_version_id)
    plan = service.plan_one_way_anova(project.session, info.experiment_id, blank.dataset_version_id)
    codes = {i.code: i.severity for i in plan.issues}
    assert codes == {"design_warnings": Severity.WARNING, "missing_outcome": Severity.ERROR}
    assert project.rows("SELECT COUNT(*) FROM analysis_revisions") == [(0,)]


def test_running_out_of_memory_is_recorded_as_a_failure(project, data_files, monkeypatch):
    engine = StubEngine()
    service = service_for(engine)
    _, _, plan = reference_plan(project, data_files, service)

    def no_memory(*_args, **_kwargs):
        raise MemoryError

    monkeypatch.setattr(engine, "run_one_way_anova", no_memory)
    run = service.run(project.session, plan)
    assert run.execution.status is ExecutionStatus.FAILED and run.result is None
    assert run.execution.message == "There was not enough memory to finish this"
    assert project.projects.inspect_project(project.root).issues == []


def test_unavailable_r_stores_nothing(project, data_files):
    service = service_for(REngine(None))
    _, _, plan = reference_plan(project, data_files, service)
    assert plan.ready
    assert not service.runtime_check().ok
    with pytest.raises(AnalysisUnavailableError) as excinfo:
        service.run(project.session, plan)
    assert excinfo.value.details["failure_kind"] == "r_not_found"
    assert project.rows("SELECT COUNT(*) FROM analysis_revisions") == [(0,)]


@pytest.mark.parametrize(
    ("behaviour", "kind", "message"),
    [
        ("fail", FailureKind.ANALYSIS_FAILED, "stub failure"),
        ("raise", FailureKind.PROCESS_FAILED, "RuntimeError: engine crashed"),
    ],
)
def test_failed_runs_are_recorded_without_results(project, data_files, behaviour, kind, message):
    service = service_for(StubEngine(behaviour))
    _, _, plan = reference_plan(project, data_files, service)
    run = service.run(project.session, plan)
    assert run.execution.status is ExecutionStatus.FAILED and run.execution.failure_kind is kind
    assert run.execution.message == message and run.result is None
    assert project.rows("SELECT execution_status FROM analysis_revisions") == [("failed",)]
    assert project.rows("SELECT COUNT(*) FROM analysis_results") == [(0,)]
    if behaviour == "fail":
        assert [a.kind for a in run.execution.artifacts] == ["stderr"]
    assert project.projects.inspect_project(project.root).issues == []


def test_interrupted_run_is_reported_and_recovered(project, data_files):
    service = service_for(StubEngine())
    _, _, plan = reference_plan(project, data_files, service)
    store = FileSystemAnalysisStore(project.root)
    store.start_run("Crashed", plan.configuration, plan.design_validation_id, "R")
    report = project.projects.inspect_project(project.root)
    assert report.ok and [i.code for i in report.warnings()] == ["analysis_interrupted"]
    assert service.recover_interrupted(project.session) == [
        (service.list_runs(project.session)[0].analysis_id, 1)
    ]
    [run] = service.list_runs(project.session)
    assert run.execution.status is ExecutionStatus.FAILED
    assert run.execution.failure_kind is FailureKind.INTERRUPTED
    assert project.projects.inspect_project(project.root).issues == []
    assert service.recover_interrupted(project.session) == []


def test_configuration_changes_create_a_new_plan_not_an_edit(project, data_files):
    service = service_for(StubEngine())
    info, version, _ = reference_plan(project, data_files, service)
    plan = service.plan_one_way_anova(
        project.session, info.experiment_id, version.dataset_version_id, alpha=0.01
    )
    first = service.run(project.session, plan)
    assert first.configuration.alpha == 0.01
    assert dataclasses.replace(first.configuration, alpha=0.05) != first.configuration

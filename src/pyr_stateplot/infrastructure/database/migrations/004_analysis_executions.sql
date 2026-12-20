-- Migration 004: analysis revisions, execution records and result artifacts (P4, ADR-009).
--   * analysis_revisions gains review_status (audit A-4: scientific review is separate
--     from execution status), experiment_id and design_validation_id (the stored design
--     validation the analysis relied on).
--   * analysis_executions: one execution record per revision, with the runtime and
--     package versions, timings, exit code and failure kind (audit A-6).
--   * analysis_artifacts: request, response, logs and staged input kept in the project
--     with checksums, so every result can be traced to what R actually received.
--   * Triggers: a revision's definition never changes; its execution status and the
--     execution record can change only while 'running'; results and artifacts are
--     immutable; revisions are never deleted.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

ALTER TABLE analysis_revisions ADD COLUMN review_status TEXT NOT NULL DEFAULT 'not_reviewed'
    CHECK (review_status IN ('not_reviewed', 'accepted', 'rejected'));
ALTER TABLE analysis_revisions ADD COLUMN experiment_id TEXT REFERENCES experiments(experiment_id);
ALTER TABLE analysis_revisions ADD COLUMN design_validation_id TEXT
    REFERENCES design_validations(validation_id);

CREATE TABLE analysis_executions (
    execution_id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'running', 'completed', 'completed_with_warnings', 'failed', 'cancelled', 'timed_out'
    )),
    failure_kind TEXT,
    engine TEXT NOT NULL,
    engine_version TEXT,
    runtime_json TEXT NOT NULL DEFAULT '{}',
    exit_code INTEGER,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_seconds REAL CHECK (duration_seconds IS NULL OR duration_seconds >= 0),
    error_json TEXT,
    FOREIGN KEY (analysis_id, revision) REFERENCES analysis_revisions(analysis_id, revision),
    UNIQUE (analysis_id, revision)
);

CREATE TABLE analysis_artifacts (
    artifact_id TEXT PRIMARY KEY,
    execution_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    relative_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    FOREIGN KEY (execution_id) REFERENCES analysis_executions(execution_id),
    UNIQUE (execution_id, kind)
);

CREATE INDEX idx_analyses_project ON analyses(project_id);
CREATE INDEX idx_analysis_results_revision ON analysis_results(analysis_id, analysis_revision);
CREATE INDEX idx_analysis_executions_status ON analysis_executions(status);

CREATE TRIGGER analysis_revisions_definition_immutable
BEFORE UPDATE OF analysis_id, revision, dataset_version_id, method_id, configuration_json, created_at, experiment_id, design_validation_id ON analysis_revisions
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'analysis revisions are immutable'); END;

CREATE TRIGGER analysis_revisions_status_final BEFORE UPDATE OF execution_status ON analysis_revisions
FOR EACH ROW WHEN OLD.execution_status != 'running' BEGIN SELECT RAISE(ABORT, 'a final execution status cannot change'); END;

CREATE TRIGGER analysis_revisions_no_delete BEFORE DELETE ON analysis_revisions
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'analysis revisions cannot be deleted'); END;

CREATE TRIGGER analysis_executions_final BEFORE UPDATE ON analysis_executions
FOR EACH ROW WHEN OLD.status != 'running' BEGIN SELECT RAISE(ABORT, 'a finished execution record cannot change'); END;

CREATE TRIGGER analysis_executions_no_delete BEFORE DELETE ON analysis_executions
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'execution records cannot be deleted'); END;

CREATE TRIGGER analysis_results_no_update BEFORE UPDATE ON analysis_results
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'analysis results are immutable'); END;

CREATE TRIGGER analysis_results_no_delete BEFORE DELETE ON analysis_results
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'analysis results cannot be deleted'); END;

CREATE TRIGGER analysis_artifacts_no_update BEFORE UPDATE ON analysis_artifacts
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'analysis artifacts are immutable'); END;

CREATE TRIGGER analysis_artifacts_no_delete BEFORE DELETE ON analysis_artifacts
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'analysis artifacts cannot be deleted'); END;

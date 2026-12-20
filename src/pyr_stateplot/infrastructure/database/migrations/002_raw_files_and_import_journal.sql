-- Migration 002: preserved original files, import journal and immutability (P2, ADR-007).
--   * raw_files: one row per original file copied into data/raw (audit A-1).
--   * dataset_versions.raw_file_id / size_bytes: link a version to its preserved source.
--   * import_operations: staged-import journal used to clean up interrupted imports
--     (audit A-2, PRD v1.1 section 15.1).
--   * Triggers keep preserved-file records, dataset versions and column definitions
--     immutable; corrections create new versions instead.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

CREATE TABLE raw_files (
    raw_file_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    original_name TEXT NOT NULL,
    source_path TEXT,
    source_modified_at TEXT,
    relative_path TEXT NOT NULL UNIQUE,
    media_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    imported_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

ALTER TABLE dataset_versions ADD COLUMN raw_file_id TEXT REFERENCES raw_files(raw_file_id);
ALTER TABLE dataset_versions ADD COLUMN size_bytes INTEGER CHECK (size_bytes >= 0);

CREATE TABLE import_operations (
    operation_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    state TEXT NOT NULL
        CHECK (state IN ('started', 'committed', 'failed', 'cancelled', 'abandoned')),
    source_name TEXT NOT NULL,
    staged_paths_json TEXT NOT NULL DEFAULT '[]',
    dataset_version_id TEXT,
    error_json TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id)
);

CREATE INDEX idx_raw_files_sha256 ON raw_files(sha256);
CREATE INDEX idx_dataset_versions_raw_file ON dataset_versions(raw_file_id);
CREATE INDEX idx_dataset_columns_version ON dataset_columns(dataset_version_id, column_position);
CREATE INDEX idx_import_operations_state ON import_operations(state);

CREATE TRIGGER raw_files_no_update BEFORE UPDATE ON raw_files
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'raw file records are immutable'); END;

CREATE TRIGGER raw_files_no_delete BEFORE DELETE ON raw_files
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'raw file records cannot be deleted'); END;

CREATE TRIGGER dataset_versions_no_update BEFORE UPDATE ON dataset_versions
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'dataset versions are immutable'); END;

CREATE TRIGGER dataset_versions_no_delete BEFORE DELETE ON dataset_versions
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'dataset versions cannot be deleted'); END;

CREATE TRIGGER dataset_columns_definition_no_update
BEFORE UPDATE OF dataset_version_id, column_name, data_type, column_position ON dataset_columns
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'column definitions are immutable'); END;

CREATE TRIGGER dataset_columns_no_delete BEFORE DELETE ON dataset_columns
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'column definitions cannot be deleted'); END;

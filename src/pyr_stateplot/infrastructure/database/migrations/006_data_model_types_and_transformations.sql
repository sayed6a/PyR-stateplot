-- Migration 006: column levels, transformation records, immutable column metadata (M2, ADR-017).
--   * dataset_column_levels: the permitted values of a categorical column, in order (the
--     order matters for ordinal columns). Immutable, like the column it belongs to.
--   * transformations / transformation_inputs: every dataset version is the output of one
--     recorded transformation (PRD v1.0 section 8.5). Inputs are earlier versions or
--     preserved original files. Immutable.
--   * Existing versions get an "import" record built from their transformation_json, marked
--     backfilled = 1 so it is clear the record was written by this migration.
--   * dataset_columns become fully immutable: metadata changes now create a new version
--     (a metadata revision) instead of editing a row in place. Nothing updated them before.
-- New identifiers are random version-4 UUIDs made in SQL, in the same form as shared/ids.py.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

CREATE TABLE dataset_column_levels (
    column_id TEXT NOT NULL,
    level_position INTEGER NOT NULL CHECK (level_position >= 0),
    level_value TEXT NOT NULL CHECK (length(level_value) > 0),
    PRIMARY KEY (column_id, level_position),
    UNIQUE (column_id, level_value),
    FOREIGN KEY (column_id) REFERENCES dataset_columns(column_id)
);

CREATE TABLE transformations (
    transformation_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (length(kind) > 0),
    output_dataset_version_id TEXT NOT NULL UNIQUE,
    parameters_json TEXT NOT NULL,
    app_version TEXT NOT NULL,
    engine_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    backfilled INTEGER NOT NULL DEFAULT 0 CHECK (backfilled IN (0, 1)),
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (output_dataset_version_id) REFERENCES dataset_versions(dataset_version_id)
);

CREATE TABLE transformation_inputs (
    transformation_id TEXT NOT NULL,
    input_position INTEGER NOT NULL CHECK (input_position >= 0),
    dataset_version_id TEXT,
    raw_file_id TEXT,
    PRIMARY KEY (transformation_id, input_position),
    FOREIGN KEY (transformation_id) REFERENCES transformations(transformation_id),
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    FOREIGN KEY (raw_file_id) REFERENCES raw_files(raw_file_id),
    CHECK ((dataset_version_id IS NULL) != (raw_file_id IS NULL))
);

CREATE INDEX idx_transformation_inputs_version ON transformation_inputs(dataset_version_id);
CREATE INDEX idx_transformation_inputs_raw_file ON transformation_inputs(raw_file_id);
CREATE INDEX idx_dataset_versions_source ON dataset_versions(source_dataset_version_id);

INSERT INTO transformations (
    transformation_id, project_id, kind, output_dataset_version_id, parameters_json,
    app_version, engine_json, created_at, backfilled
)
SELECT
    lower(hex(randomblob(4))) || '-' || lower(hex(randomblob(2))) || '-4'
        || substr(lower(hex(randomblob(2))), 2) || '-'
        || substr('89ab', 1 + (abs(random()) % 4), 1)
        || substr(lower(hex(randomblob(2))), 2) || '-' || lower(hex(randomblob(6))),
    d.project_id,
    CASE WHEN json_extract(v.j, '$.operation') = 'import' THEN 'import' ELSE 'unrecorded' END,
    v.dataset_version_id,
    v.j,
    CASE WHEN json_type(v.j, '$.app_version') = 'text'
        THEN json_extract(v.j, '$.app_version') ELSE 'not recorded' END,
    CASE WHEN json_type(v.j, '$.engine') = 'object'
        THEN json_extract(v.j, '$.engine') ELSE '{}' END,
    v.created_at,
    1
-- A damaged record (not a JSON object) is kept unchanged in dataset_versions; the new
-- record then holds '{}' and the kind 'unrecorded', so the upgrade never fails on it.
FROM (
    SELECT dataset_version_id, dataset_id, created_at,
        CASE WHEN json_valid(transformation_json)
            AND json_type(transformation_json) = 'object'
            THEN transformation_json ELSE '{}' END AS j
    FROM dataset_versions
) v
JOIN datasets d ON d.dataset_id = v.dataset_id
ORDER BY v.created_at, v.dataset_version_id;

INSERT INTO transformation_inputs (transformation_id, input_position, dataset_version_id, raw_file_id)
SELECT t.transformation_id, 0, NULL, v.raw_file_id
FROM transformations t
JOIN dataset_versions v ON v.dataset_version_id = t.output_dataset_version_id
WHERE v.raw_file_id IS NOT NULL;

INSERT INTO transformation_inputs (transformation_id, input_position, dataset_version_id, raw_file_id)
SELECT t.transformation_id, CASE WHEN v.raw_file_id IS NULL THEN 0 ELSE 1 END,
    v.source_dataset_version_id, NULL
FROM transformations t
JOIN dataset_versions v ON v.dataset_version_id = t.output_dataset_version_id
WHERE v.source_dataset_version_id IS NOT NULL;

CREATE TRIGGER dataset_column_levels_no_update BEFORE UPDATE ON dataset_column_levels
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'column levels are immutable'); END;

CREATE TRIGGER dataset_column_levels_no_delete BEFORE DELETE ON dataset_column_levels
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'column levels cannot be deleted'); END;

CREATE TRIGGER transformations_no_update BEFORE UPDATE ON transformations
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'transformation records are immutable'); END;

CREATE TRIGGER transformations_no_delete BEFORE DELETE ON transformations
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'transformation records cannot be deleted'); END;

CREATE TRIGGER transformation_inputs_no_update BEFORE UPDATE ON transformation_inputs
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'transformation inputs are immutable'); END;

CREATE TRIGGER transformation_inputs_no_delete BEFORE DELETE ON transformation_inputs
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'transformation inputs cannot be deleted'); END;

CREATE TRIGGER dataset_columns_no_update BEFORE UPDATE ON dataset_columns
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'column metadata is immutable; revise it as a new version'); END;

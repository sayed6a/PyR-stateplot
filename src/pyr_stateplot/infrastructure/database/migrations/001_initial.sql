-- Migration 001: initial prototype schema, PRD v1.1 section 11.1.
-- Differences from the PRD text (ADR-006, audit A-7):
--   * "PRAGMA foreign_keys = ON" is not here: SQLite ignores it inside a transaction,
--     so it is set and verified on every connection instead (connection.py).
-- Everything else is unchanged. Gaps noted by the audit (raw-file records, import
-- journal, review status, graph/figure links) are added by later milestone migrations.

CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE projects (
    project_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE experiments (
    experiment_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    design_type TEXT NOT NULL,
    configuration_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

-- Stable dataset identity. Immutable file states belong in dataset_versions.
CREATE TABLE datasets (
    dataset_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    experiment_id TEXT,
    name TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id)
);

CREATE TABLE dataset_versions (
    dataset_version_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    storage_format TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count >= 0),
    column_count INTEGER NOT NULL CHECK (column_count >= 0),
    sha256 TEXT NOT NULL,
    source_dataset_version_id TEXT,
    transformation_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (dataset_id) REFERENCES datasets(dataset_id),
    FOREIGN KEY (source_dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    UNIQUE (dataset_id, version_number)
);

CREATE TABLE dataset_columns (
    column_id TEXT PRIMARY KEY,
    dataset_version_id TEXT NOT NULL,
    column_name TEXT NOT NULL,
    data_type TEXT NOT NULL,
    measurement_level TEXT,
    scientific_role TEXT,
    unit_symbol TEXT,
    column_position INTEGER NOT NULL CHECK (column_position >= 0),
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    UNIQUE (dataset_version_id, column_name),
    UNIQUE (dataset_version_id, column_position)
);

CREATE TABLE experimental_units (
    unit_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    external_unit_label TEXT NOT NULL,
    unit_type TEXT NOT NULL,
    parent_unit_id TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    FOREIGN KEY (parent_unit_id) REFERENCES experimental_units(unit_id),
    UNIQUE (experiment_id, external_unit_label)
);

CREATE TABLE conditions (
    condition_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    condition_name TEXT NOT NULL,
    condition_type TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    UNIQUE (experiment_id, condition_name)
);

CREATE TABLE unit_conditions (
    unit_id TEXT NOT NULL,
    condition_id TEXT NOT NULL,
    assignment_role TEXT NOT NULL DEFAULT 'assigned',
    PRIMARY KEY (unit_id, condition_id),
    FOREIGN KEY (unit_id) REFERENCES experimental_units(unit_id),
    FOREIGN KEY (condition_id) REFERENCES conditions(condition_id)
);

-- Stable analysis identity; each configuration/execution is a revision.
CREATE TABLE analyses (
    analysis_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

CREATE TABLE analysis_revisions (
    analysis_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    dataset_version_id TEXT NOT NULL,
    method_id TEXT NOT NULL,
    configuration_json TEXT NOT NULL,
    execution_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (analysis_id, revision),
    FOREIGN KEY (analysis_id) REFERENCES analyses(analysis_id),
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id)
);

CREATE TABLE analysis_results (
    result_id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL,
    analysis_revision INTEGER NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (analysis_id, analysis_revision)
        REFERENCES analysis_revisions(analysis_id, revision)
);

CREATE TABLE graphs (
    graph_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    dataset_version_id TEXT NOT NULL,
    analysis_id TEXT,
    analysis_revision INTEGER,
    configuration_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    FOREIGN KEY (analysis_id, analysis_revision)
        REFERENCES analysis_revisions(analysis_id, revision)
);

CREATE TABLE figures (
    figure_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    page_configuration_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

CREATE TABLE figure_objects (
    object_id TEXT PRIMARY KEY,
    figure_id TEXT NOT NULL,
    object_type TEXT NOT NULL,
    source_reference TEXT,
    x REAL NOT NULL,
    y REAL NOT NULL,
    width REAL NOT NULL CHECK (width > 0),
    height REAL NOT NULL CHECK (height > 0),
    rotation REAL NOT NULL DEFAULT 0,
    z_index INTEGER NOT NULL DEFAULT 0,
    properties_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (figure_id) REFERENCES figures(figure_id)
);

CREATE TABLE provenance_events (
    event_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    object_type TEXT,
    object_id TEXT,
    event_payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

CREATE INDEX idx_experiments_project ON experiments(project_id);
CREATE INDEX idx_datasets_project ON datasets(project_id);
CREATE INDEX idx_dataset_versions_dataset ON dataset_versions(dataset_id, version_number);
CREATE INDEX idx_units_experiment ON experimental_units(experiment_id);
CREATE INDEX idx_analysis_revisions_dataset ON analysis_revisions(dataset_version_id);
CREATE INDEX idx_graphs_dataset_version ON graphs(dataset_version_id);
CREATE INDEX idx_figures_project ON figures(project_id);
CREATE INDEX idx_provenance_project_time ON provenance_events(project_id, created_at);

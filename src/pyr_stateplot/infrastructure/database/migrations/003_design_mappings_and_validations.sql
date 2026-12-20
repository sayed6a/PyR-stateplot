-- Migration 003: dataset-to-design mappings and stored design validations (P3, ADR-008).
--   * design_mappings / design_mapping_columns: which dataset columns (by stable
--     column ID) carry the experimental-unit identifier, factors and outcomes.
--     Composite foreign keys make SQLite reject a column of another dataset version.
--   * design_validations: immutable results of validating a design against a
--     mapped dataset version (status, counts and issues as JSON).
--   * Triggers keep unit assignments inside one experiment and a dataset linked to
--     at most one experiment.
-- Experiments, units, conditions and assignments use the tables from migration 001.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

CREATE UNIQUE INDEX idx_dataset_columns_id_version ON dataset_columns(column_id, dataset_version_id);

CREATE TABLE design_mappings (
    mapping_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    dataset_version_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    UNIQUE (experiment_id, dataset_version_id),
    UNIQUE (mapping_id, dataset_version_id)
);

CREATE TABLE design_mapping_columns (
    mapping_id TEXT NOT NULL,
    dataset_version_id TEXT NOT NULL,
    column_id TEXT NOT NULL,
    design_role TEXT NOT NULL,
    factor_name TEXT,
    PRIMARY KEY (mapping_id, column_id),
    FOREIGN KEY (mapping_id, dataset_version_id)
        REFERENCES design_mappings(mapping_id, dataset_version_id),
    FOREIGN KEY (column_id, dataset_version_id)
        REFERENCES dataset_columns(column_id, dataset_version_id)
);

CREATE TABLE design_validations (
    validation_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    mapping_id TEXT NOT NULL,
    dataset_version_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('valid', 'valid_with_warnings', 'invalid')),
    error_count INTEGER NOT NULL CHECK (error_count >= 0),
    warning_count INTEGER NOT NULL CHECK (warning_count >= 0),
    result_json TEXT NOT NULL,
    validator_version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    FOREIGN KEY (mapping_id, dataset_version_id)
        REFERENCES design_mappings(mapping_id, dataset_version_id)
);

CREATE INDEX idx_conditions_experiment ON conditions(experiment_id);
CREATE INDEX idx_unit_conditions_condition ON unit_conditions(condition_id);
CREATE INDEX idx_design_mappings_version ON design_mappings(dataset_version_id);
CREATE INDEX idx_design_validations_lookup
    ON design_validations(experiment_id, dataset_version_id, created_at);

CREATE TRIGGER unit_conditions_same_experiment BEFORE INSERT ON unit_conditions
FOR EACH ROW WHEN (SELECT experiment_id FROM experimental_units WHERE unit_id = NEW.unit_id) IS NOT (SELECT experiment_id FROM conditions WHERE condition_id = NEW.condition_id) BEGIN SELECT RAISE(ABORT, 'unit and condition belong to different experiments'); END;

CREATE TRIGGER unit_conditions_same_experiment_update BEFORE UPDATE ON unit_conditions
FOR EACH ROW WHEN (SELECT experiment_id FROM experimental_units WHERE unit_id = NEW.unit_id) IS NOT (SELECT experiment_id FROM conditions WHERE condition_id = NEW.condition_id) BEGIN SELECT RAISE(ABORT, 'unit and condition belong to different experiments'); END;

CREATE TRIGGER design_mappings_one_experiment_per_dataset BEFORE INSERT ON design_mappings
FOR EACH ROW WHEN (SELECT d.experiment_id FROM datasets d JOIN dataset_versions v ON v.dataset_id = d.dataset_id WHERE v.dataset_version_id = NEW.dataset_version_id) IS NOT NULL AND (SELECT d.experiment_id FROM datasets d JOIN dataset_versions v ON v.dataset_id = d.dataset_id WHERE v.dataset_version_id = NEW.dataset_version_id) IS NOT NEW.experiment_id BEGIN SELECT RAISE(ABORT, 'the dataset is linked to a different experiment'); END;

CREATE TRIGGER design_validations_no_update BEFORE UPDATE ON design_validations
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'design validation records are immutable'); END;

CREATE TRIGGER design_validations_no_delete BEFORE DELETE ON design_validations
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'design validation records cannot be deleted'); END;

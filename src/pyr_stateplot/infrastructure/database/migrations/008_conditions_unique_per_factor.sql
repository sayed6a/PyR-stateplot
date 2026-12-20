-- runner: foreign-keys-off
-- Migration 008: conditions are unique per factor, not per experiment (M4, ADR-019).
--   * A two-factor design may use the same level name under both factors (for
--     example "none" for two treatments), so conditions gain a factor_name column and
--     UNIQUE (experiment_id, factor_name, condition_name) replaces
--     UNIQUE (experiment_id, condition_name). factor_name is copied from the factor
--     recorded in each row's metadata_json; a row without one stops the migration.
--   * SQLite cannot change a UNIQUE constraint in place, so the table is rebuilt with
--     SQLite's documented procedure: the runner turns foreign keys off for this
--     migration only, runs it in one transaction, requires PRAGMA foreign_key_check to
--     be empty before committing, and turns foreign keys back on.
--   * Condition IDs, unit assignments and every other table are unchanged.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

DROP TRIGGER unit_conditions_same_experiment;
DROP TRIGGER unit_conditions_same_experiment_update;

CREATE TABLE conditions_new (
    condition_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    factor_name TEXT NOT NULL CHECK (factor_name <> ''),
    condition_name TEXT NOT NULL,
    condition_type TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    UNIQUE (experiment_id, factor_name, condition_name)
);

INSERT INTO conditions_new (condition_id, experiment_id, factor_name, condition_name, condition_type, metadata_json)
SELECT condition_id, experiment_id, json_extract(metadata_json, '$.factor'), condition_name, condition_type, metadata_json
FROM conditions;

DROP TABLE conditions;
ALTER TABLE conditions_new RENAME TO conditions;

CREATE INDEX idx_conditions_experiment ON conditions(experiment_id);

CREATE TRIGGER unit_conditions_same_experiment BEFORE INSERT ON unit_conditions
FOR EACH ROW WHEN (SELECT experiment_id FROM experimental_units WHERE unit_id = NEW.unit_id) IS NOT (SELECT experiment_id FROM conditions WHERE condition_id = NEW.condition_id) BEGIN SELECT RAISE(ABORT, 'unit and condition belong to different experiments'); END;

CREATE TRIGGER unit_conditions_same_experiment_update BEFORE UPDATE ON unit_conditions
FOR EACH ROW WHEN (SELECT experiment_id FROM experimental_units WHERE unit_id = NEW.unit_id) IS NOT (SELECT experiment_id FROM conditions WHERE condition_id = NEW.condition_id) BEGIN SELECT RAISE(ABORT, 'unit and condition belong to different experiments'); END;

-- Migration 010: a dataset may be used by several experiment designs (M10, ADR-029).
--   * Migration 003 allowed one experiment per dataset, so a second outcome of the same
--     table, or a second view of it (groups, then measured variables), needed the file to
--     be imported again. Each design keeps its own mapping, validations and analyses,
--     which already name their experiment.
--   * Only the trigger that enforced one experiment per dataset is removed. No row of any
--     table changes. datasets.experiment_id keeps the first experiment that used the
--     dataset, as before; nothing reads it as the only one.
--   * A dataset version can still be mapped only once to the same experiment
--     (UNIQUE (experiment_id, dataset_version_id) in design_mappings).

DROP TRIGGER design_mappings_one_experiment_per_dataset;

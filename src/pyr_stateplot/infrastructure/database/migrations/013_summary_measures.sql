-- Migration 013: the transformation kind 'summary_measures' (M11 slice 2, ADR-030).
--
-- Each unit's measurements over time become one value (a summary measure) by a recorded
-- transformation. The list of known kinds (migrations 007, 011 and 012) is replaced by
-- the same list with the new kind. No row of any table changes.

DROP TRIGGER transformations_known_kind;

CREATE TRIGGER transformations_known_kind BEFORE INSERT ON transformations
FOR EACH ROW WHEN NEW.kind NOT IN ('import', 'metadata_revision', 'unrecorded', 'cell_edit', 'type_change', 'derive_column', 'filter_rows', 'reshape_longer', 'reshape_wider', 'summarise_repeats', 'units_from_columns', 'summary_measures') BEGIN SELECT RAISE(ABORT, 'unknown transformation kind'); END;

-- Migration 012: the transformation kind 'units_from_columns' (M10 slice 4, ADR-029).
--
-- A typed table without a unit column becomes one row per unit by a recorded
-- transformation. The list of known kinds (migrations 007 and 011) is replaced by the
-- same list with the new kind. No row of any table changes.

DROP TRIGGER transformations_known_kind;

CREATE TRIGGER transformations_known_kind BEFORE INSERT ON transformations
FOR EACH ROW WHEN NEW.kind NOT IN ('import', 'metadata_revision', 'unrecorded', 'cell_edit', 'type_change', 'derive_column', 'filter_rows', 'reshape_longer', 'reshape_wider', 'summarise_repeats', 'units_from_columns') BEGIN SELECT RAISE(ABORT, 'unknown transformation kind'); END;

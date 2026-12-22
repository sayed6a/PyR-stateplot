-- Migration 011: the transformation kind 'summarise_repeats' (M10 slice 3, ADR-029).
--
-- Technical repeats summarised per unit are a recorded transformation. The trigger of
-- migration 007 lists the kinds a project may hold; it is replaced by the same list with
-- the new kind. No row of any table changes.

DROP TRIGGER transformations_known_kind;

CREATE TRIGGER transformations_known_kind BEFORE INSERT ON transformations
FOR EACH ROW WHEN NEW.kind NOT IN ('import', 'metadata_revision', 'unrecorded', 'cell_edit', 'type_change', 'derive_column', 'filter_rows', 'reshape_longer', 'reshape_wider', 'summarise_repeats') BEGIN SELECT RAISE(ABORT, 'unknown transformation kind'); END;

-- Migration 007: record kinds for edits and transformations (M3, ADR-018).
--   * Derived versions (cell edits, type changes, calculated columns, row filters and
--     reshapes) are recorded in the existing transformations tables; nothing else changes.
--   * transformations.kind is limited to the kinds this schema defines. An application
--     that cannot read a kind also refuses the project, because it refuses newer schemas.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

CREATE TRIGGER transformations_known_kind BEFORE INSERT ON transformations
FOR EACH ROW WHEN NEW.kind NOT IN ('import', 'metadata_revision', 'unrecorded', 'cell_edit', 'type_change', 'derive_column', 'filter_rows', 'reshape_longer', 'reshape_wider') BEGIN SELECT RAISE(ABORT, 'unknown transformation kind'); END;

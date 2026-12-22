# ADR-008 — Experimental design, dataset mapping and validation

- **Status:** Accepted for the prototype
- **Date:** 2026-11-16
- **Owners:** Engineering (to be reviewed by the product owner)
- **Related requirements:** PRD v1.0 §6, §7.1–7.3, §20 steps 4–5; PRD v1.1 §11, §12, §19 P3; `prompts/P3`; CLAUDE.md §4.2; audit A-3

## Context
P3 must represent one controlled experiment and map an imported dataset to it. Three things are required:
- 18 independent units must come from explicit identifiers and assignments, never from a row count.
- Several rows of one unit must stay one unit.
- Malformed data must produce structured errors and warnings.

PRD v1.1 §11 has tables for experiments, units, conditions and assignments. It has no link between a dataset's columns and the design (audit A-3). The audit suggested starting with a mapping inside `configuration_json`.

## Decision
**Design model** (`domain/experiment.py`, standard library only):
- **Contents.** A design declares:
  - its factors and levels, with an optional reference level;
  - its units by label, each with explicit assignment records (factor, level);
  - the user's own term for the unit (e.g. "culture") and its replicate role.
- **Confirmed independence.** The user must explicitly confirm that the units are independent. Units are never assumed to be independent.
- **Settings.** Design-level settings are stored in `experiments.configuration_json` with `design_schema_version` 1.
- **Units and assignments** live only in `experimental_units` and `unit_conditions`, one row each. Designs are rebuilt from those rows on reopen.
- **Supported type.** The prototype supports one design type: *independent groups*. That means one between-unit factor and one observation per unit per outcome. Paired, repeated, blocked, nested and crossed designs are not implemented. The model leaves room for them without changing version-1 data:
  - several factors with a factor kind;
  - `parent_unit_id`;
  - `observations_per_unit`;
  - free-text mapping roles.

**Mapping in tables, not JSON.** This departs from the audit's A-3 suggestion. Migration 003 adds `design_mappings` and `design_mapping_columns`. These reference dataset columns by their stable `column_id`, through a composite foreign key on `(column_id, dataset_version_id)`. With that key, SQLite itself rejects a mapping that points at another dataset version's column. JSON could not give that guarantee. Later analysis steps can also query the mapping directly.

**Database rules** (migration 003, triggers):
- an assignment's unit and condition must belong to the same experiment;
- a dataset is linked (`datasets.experiment_id`) to at most one experiment (removed by migration 010 in M10: a dataset may serve several designs, ADR-029);
- validation records can be neither updated nor deleted.

**Validation** has three layers, each issue with a stable code, a message, a suggested action, and the units and rows affected:
- **Design layer.** Checks unit IDs, assignments, levels and confirmed independence. Errors here block storing the design.
- **Mapping layer.** Checks the mapped columns. Errors here block storing the mapping.
- **Data layer.** Checks the rows against the design. Results are stored in `design_validations`, whatever the status.

| Errors (data do not match the design) | Warnings (allowed, must be reviewed) |
|---|---|
| `missing_unit_id`, `unknown_unit`, `duplicate_unit_rows`, `unknown_level`, `missing_factor_value`, `assignment_conflict`; in designs: `duplicate_unit_id`, `unassigned_unit`, `conflicting_assignment`, `duplicate_assignment`, `independence_not_confirmed`, `too_few_levels` | `unbalanced_design`, `unequal_group_sizes`, `missing_outcome`, `unit_without_data`, `empty_level`, `single_unit_level`, `unit_ids_not_text`, `outcome_not_numeric`, `column_role_mismatch` |

Rows with the same unit ID always count as one unit; extra rows are reported, never counted as extra units. A non-balanced design is a warning, not an error.

**Proposal from a dataset** (the GUI path):
- Units are the distinct values of the column the user picks as the unit ID. Levels and assignments come from the group column.
- Independence is left unconfirmed. A proposal with errors (conflicting or missing IDs, more than one row per unit) cannot be created.
- The column pickers are preset only from roles the user declared at import. Nothing is guessed from column names.

**Provenance events:** `experiment.created`, `design.mapped`, `design.validated`.

## Evidence
On 2026-11-16 (macOS arm64):
- **Domain** (`tests/unit/test_experiment_domain.py`): every rule above, with the units and rows each issue reports.
- **Integration** (`tests/integration/test_experiments.py`):
  - the reference design is stored as 18 unit rows and 18 assignment rows (6/6/6) and validates `valid`;
  - 7 malformed or edge variants produce the expected codes (table in `docs/PROJECT_STATE.md`);
  - the repeated-measures fixture gives 6 units from 18 rows and is invalid as independent groups;
  - the database rejects cross-experiment assignments, foreign-version columns and changes to validation records;
  - designs, mappings and validations read back identically after reopening in a separate process.
- **GUI** (`tests/ui/test_data_grid.py`): the dialog and panel, checked offscreen and on the real macOS display.

## Consequences and limitations
- **Condition names.** They are unique per experiment (schema 001). Two factors sharing a level label, as in a crossed design, will need a migration.
- **Reading the mapped columns.** Validation reads them whole into Python lists. Fine at prototype sizes; a vectorised check is a candidate if large designs are slow.
- **No editing yet.** A design or mapping cannot be edited in place. A correction means a new experiment. Revision history arrives with editing.
- **Data versions.** Mappings point at one dataset version. A future derived version (P4+ transformations) must be re-mapped, which is how unit and condition identifiers are preserved through transformations.
- **Analyses.** They (P4) must refuse, or explicitly flag, input from a mapping whose latest validation is `invalid`.

## Revisit triggers
- P4: analysis input from validated mappings.
- Repeated, nested or crossed designs.
- Design editing.
- Large-dataset validation time.

## Amendment 2026-12-12: paired and two-factor designs (M4)
ADR-019 adds paired designs (same unit, or matched units) and two crossed factors, each with its own pseudoreplication checks, and makes conditions unique per factor (migration 008), which resolves the condition-name limitation above. Independent groups behave exactly as described here; validation summaries now also state the design type and the number of independent units. `design_schema_version` 2 records the pairing; version-1 designs load unchanged.

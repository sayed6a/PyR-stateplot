# ADR-019 — Paired and two-factor designs, pseudoreplication checks and migration 008

- **Status:** Accepted for M4 (implemented 2026-12-12; Windows not run)
- **Date:** 2026-12-12
- **Owners:** Engineering; scope approved by the product owner on 2026-12-11 (Release 1 milestone M4)
- **Related requirements:** PRD v1.0 §6 (experimental model), §7.1–7.3 (designs, pseudoreplication safeguards); integrity rules 2, 4 and 12 of the project instructions; `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M4 ("paired and two-factor designs, validation"; exit gate: "pseudoreplication checks for each design"); amends ADR-008 (design model, condition names) and ADR-006 (schema 8)

## Context
- Until M4 the only design was *independent groups*: one between-unit factor, one row per unit. Paired data were refused as independent groups, which was correct, but there was no way to declare them.
- Release 1 adds two designs: **paired** (the same unit measured under two conditions, or two matched units, one per condition) and **two crossed independent factors**. Repeated measures, mixed, nested and blocked designs stay out of Release 1.
- Each design has its own independent unit. Pseudoreplication means treating something that is not an independent unit (a row, a reading, one half of a pair) as one. PRD §7.3 requires the application to detect it rather than trust row counts.
- ADR-008 noted that condition names were unique per experiment (schema 001), so two factors could not share a level name such as "none". A two-factor design needs that.

## Decision
### Design model (`domain/experiment.py`, standard library only)
- **Design types:** `independent_groups`, `paired`, `two_factor`.
- **Pairing** (paired designs only):
  - `same_unit`: each unit is measured under both conditions. The factor's kind is `within_units`, and every unit is declared under both levels.
  - `matched_units`: two different units form a pair, one under each condition. The factor's kind is `between_units`, and each unit names its pair.
- **Independent units** are counted by the design, never from rows: units for independent groups, same-unit pairs and two-factor designs; **pairs** for matched designs (`ExperimentDesign.independent_units`, `independent_unit_kind`). Every validation summary states both.
- **Independence confirmation** has a statement for each type. For paired designs it says the pairs are independent of each other and that the two measurements within a pair are not.
- `design_schema_version` 2 stores the pairing. Version 1 designs load unchanged, with no pairing.

### Pseudoreplication checks, design by design
Each check has a stable code, a message naming the units and rows affected, and an action.

| Design | Errors (the design or data would treat a non-independent observation as independent) | Warnings (allowed, must be reviewed) |
|---|---|---|
| All | rows without a unit ID, undeclared units, unknown or missing levels, independence not confirmed | units without rows, missing outcome values |
| Independent groups | unchanged from ADR-008: more than one row per unit, a unit under two levels | unchanged |
| Paired, same unit | `duplicate_measurement` (a unit has more than one row under one condition), `paired_levels` (more than two conditions), `incomplete_within_assignment`, `invalid_factor_kind` | `incomplete_pair` (a unit has a row or a value under one condition only), `single_pair` |
| Paired, matched units | `duplicate_unit_rows`, `missing_pair` / `missing_pair_value`, `pair_size` (a pair is not two units), `pair_level_repeated` (both units of a pair under one condition), `pair_conflict` (rows disagree with the declared pair), `missing_pair_mapping`, `pair_values_not_read` | `incomplete_pair`, `single_pair` |
| Two crossed factors | `duplicate_unit_rows`, `conflicting_assignment` / `assignment_conflict` for either factor, `not_crossed` (a combination of levels has no units) | `single_unit_cell`, `unbalanced_cells`, `cell_without_data`, `unequal_cell_sizes` |

- Extra rows of a unit are always reported as measurements of that unit and are never counted as extra units or pairs.
- Technical replicates and repeated readings (several rows per unit and condition) are refused in every M4 design rather than averaged. Summarising them per unit would have to be an explicit, recorded transformation. Representing them in a design is an **open owner decision** (see Limitations).
- `validate_design`, `validate_mapping`, the data checks (`domain/design_data.py`) and the proposals (`domain/design_proposals.py`) are separate modules, so each stays small.

### Proposals from a dataset
- `propose_paired_design`: without a pair column, the units are the distinct unit IDs and each is declared under both conditions. With a pair column, each unit's pair comes from that column.
- `propose_two_factor_design`: each unit's level of each factor comes from its rows.
- When an independent-groups proposal finds every unit exactly once under each of two levels, the error suggests a paired design. It is not chosen automatically.

### Analysis guard
`plan_one_way_anova` refuses paired and two-factor designs with `design_not_one_way` before reading any data. It says why one-way ANOVA would be wrong and names the methods planned for M5. No paired or two-factor statistics exist in M4.

### Migration 008 and the foreign-keys-off rebuild
- `conditions` gains `factor_name` (not empty), and `UNIQUE (experiment_id, factor_name, condition_name)` replaces `UNIQUE (experiment_id, condition_name)`. Existing rows take `factor_name` from the factor recorded in their `metadata_json`. A row without one stops the migration, and the database stays at schema 7.
- SQLite cannot change a UNIQUE constraint in place, so the table is rebuilt. With foreign keys on, both the rename-first route and `legacy_alter_table` failed in probes. SQLite's documented procedure works:
  1. foreign keys off, before the transaction;
  2. in one transaction: drop the two `unit_conditions` triggers, create the new table, copy the rows, drop the old table, rename the new one, recreate the index and triggers;
  3. require `PRAGMA foreign_key_check` to be empty before COMMIT, or roll everything back;
  4. foreign keys back on, and verify that they are on.
- The runner does this only for a migration whose first line is `-- runner: foreign-keys-off`. Other migrations are unchanged. Migration files still may not contain transaction control or `PRAGMA foreign_keys`.
- Condition IDs, unit assignments and every other table keep their rows.
- New assignments to a within-unit factor are stored with `assignment_role = 'within_unit'`. A matched unit's pair label is stored in the unit's `metadata_json`, and the pair column's mapping role is `pair`.

### Window
- The design dialog offers four choices: independent groups, two paired kinds and two crossed factors. The pair and second-factor columns appear only when needed.
- Changing the design clears the independence confirmation, because each design asks the user to confirm something different.
- The summary states the independent units: for example "Independent units: 50; the two measurements of a unit are a pair, never two units".
- The design panel shows units by level, units with their conditions, pairs with their units, or combinations with their units. The inspector and the experiment list name the design and pairing.

## Exit-gate evidence (M4: "pseudoreplication checks for each design")
On 2026-12-12 (macOS arm64):
- **Domain:** `tests/unit/test_design_types.py` (14 tests) covers every check in the table, the independent-unit counts and the proposals. `tests/unit/test_experiment_domain.py` is unchanged apart from the new summary keys, which shows that independent-groups behaviour has not changed.
- **Services and database:** `tests/integration/test_paired_and_two_factor.py` creates, maps, validates and reopens each design. It also checks a re-entered dataset whose pairs disagree with the design (`pair_conflict`) and the one-way ANOVA refusal.
- **Migration:** `tests/integration/test_migration_008.py` upgrades a real schema-7 project. Its rows and IDs are kept, the foreign keys still point at `conditions`, the design validates as before, and two factors can then share a level name. A condition without a recorded factor stops the upgrade at schema 7. Runner tests cover a clean rebuild, a rebuild that breaks a reference (rolled back, foreign keys on again) and the marker.
- **Window:** `tests/ui/test_design_types_ui.py` covers each design through the dialog and panel.
- **Planted faults:** 22 faults, one per rule, were planted one at a time. All 22 are caught. Fault 21, where the service did not pass the pair column to the data checks, was first missed. It is now caught by a domain error (`pair_values_not_read`) and an integration test.
- **Real data:** the following cases use local sources already approved (`docs/research/real_data_validation/REPORT.md`, update 2026-12-12).
  - **ChickWeight**, day 0 against day 21 as a same-unit paired design, after a recorded M3 filter: 50 chicks from 95 rows, 45 complete pairs, and 5 incomplete pairs (chicks 8, 15, 16, 18 and 44), matching a plain-CSV count. One-way ANOVA is refused. The same rows as independent groups are refused, with the paired pointer.
  - **Palmer penguins** (raw), species × sex: refused. `Individual ID` gives 190 units from 344 rows; 94 IDs appear under several species and 31 with conflicting sex. Each count matches an independent count.
  - The real data exposed a bug, now fixed: the per-outcome warning named units that lacked a row (already reported) instead of units missing a value. The test that pins this down fails on the old code.
- **Screenshots** (offscreen, checked by eye) showed that the paired pointer disappeared when one unit had lost a row. The rule now looks only at units with more than one row, and a test covers the case.
- **Full run:** 1021 passed, 1 skipped by design, branch coverage 92%; Ruff, format and lock checks pass (`docs/testing/README.md`).

## Consequences
- Paired and crossed data can be declared and checked. Their analyses wait for M5 and are refused until then.
- Schema 8 projects cannot be opened by earlier versions of the application, which refuse newer schemas (ADR-006).
- A later migration that rebuilds a referenced table can reuse the runner's foreign-keys-off procedure.

## Limitations
- **Technical replicates and repeated readings** per unit and condition are refused, not modelled. Whether Release 1 should represent them (for example, a declared summary step) is an **owner decision**; the approved scope lists repeated-measures, mixed and nested designs as "Later".
  **Settled for Release 2 (2026-12-22):** the owner approved the Release 2 scope, which declares technical repeats and summarises them per unit by a recorded step (ADR-029, slice 3). Designs still refuse several rows per unit and condition; the summary makes one row per unit first.
- Paired designs compare exactly two conditions. More conditions on the same units need repeated-measures designs.
  **Release 2 (2026-12-22):** a repeated-measures design (one within-unit factor, an optional between-unit treatment) is added by ADR-030, slice 1, with the same rule: two rows of a unit at one level are an error, never extra units.
- Two-factor designs are between-unit factors only. A missing combination is an error, not an incomplete design.
- The dialog declares one outcome, as before. The mapping supports several.
- A design still cannot be edited in place (ADR-008).
- Windows is not run.

## Alternatives considered
- **Keep conditions unique per experiment and prefix level names with the factor:** this would change the user's labels and every stored name. Rejected.
- **Average repeated rows to one value per unit automatically:** this would transform data silently (integrity rule 4). Rejected. An explicit, recorded summary transformation remains possible later.
- **Count matched units as independent units:** the two units of a pair are not independent. Rejected; pairs are counted.

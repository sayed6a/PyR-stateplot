# ADR-018 — Cell edits, transformations, reproduction and data-quality checks

- **Status:** Accepted for M3 (implemented 2026-12-12; Windows not run)
- **Date:** 2026-12-12
- **Owners:** Engineering; scope approved by the product owner on 2026-12-11 (Release 1 milestone M3)
- **Related requirements:** PRD v1.0 §8.3 (spreadsheet: editing, copy/paste, sort, filter, search, undo/redo), §8.5 (every transformation records its inputs, output, parameters, time and software version; derived versions, never overwriting), §8.6 (data-quality checks); integrity rules 1, 3, 4 and 8 of the project instructions; `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M3 (exit gate: "edits and transformations reproducible from their records"); builds on ADR-017 (transformation records, metadata revisions) and amends ADR-006 (schema 7) and ADR-007 (derived data files)

## Context
- After M2, a dataset version could come from an import or a metadata revision. Values could not be corrected, types could not be changed, and no derived column, filter or reshape existed.
- PRD §8.5 requires every change of values to be a new version with a record of what was done. Integrity rule 4 forbids silent deletion, imputation, transformation or unit changes.
- A record is only useful if it can be checked. The M3 exit gate asks that every edit and transformation can be **reproduced from its record**.
- PRD §8.6 lists data-quality checks but does not say whether findings are stored or whether they may change data.

## Decision
### One operation, one version, one record
- **Kinds:** six new transformation kinds: `cell_edit`, `type_change`, `derive_column`, `filter_rows`, `reshape_longer`, `reshape_wider`.
- **Typed operations:** each kind is a frozen domain dataclass (`domain/operations.py`) naming exactly one input version. The domain function `plan()` (`domain/operation_plans.py`) checks it against that version and returns the output column specifications, reusing the import rules for names, identifiers, levels and limits. It is pure Python; the dialogs call it before any work starts.
- **Engine:** `infrastructure/transform/engine.py` applies the operation with pyarrow (and Python's `math.fsum` for standardising). It returns the output table, columns and **results** (counts and statistics that describe what happened).
- **Storage:**
  - the output is written to `data/derived/<version_id>.parquet`, with its SHA-256 recorded, and is never changed afterwards;
  - the new version's `raw_file` is the input's original file, and `source_dataset_version_id` is the input version;
  - each output column's `metadata_json` names the column it came from (`derived_from_column_id`) or says it is `new`;
  - the transformation record holds the kind, one input (the version), the parameters (`to_parameters(operation)` plus the source version ID, name and number, the reason, the results and the application version) and the engine (`pyarrow`, `python` versions).
- **Same dataset or new dataset:**
  - edits, type changes, derived columns and filters make the next version of the same dataset and need the **latest** version (`not_latest_version`), so each history stays a line (as for revisions, ADR-017);
  - reshapes make version 1 of a **new dataset** from any version.
- **All or nothing:** the file, version, columns, record, import-journal entry and `dataset.transformed` provenance event are written together. A refused or failed operation leaves nothing behind: no file, row or event.

### Cell edits
- **Pending, then saved:** typed or pasted values wait as highlighted pending cells with undo and redo. **Save as New Version…** stores them all as one `cell_edit` version, with an optional reason. Older versions are read-only.
- **Parsing is exact:** text is parsed by the column's type (`parse_cell_text`): `.` decimals, `TRUE`/`FALSE`, ISO dates and date-times; an empty cell or Delete/Backspace means **missing**. Values outside declared levels are refused. A value that does not fit is refused before it becomes pending.
- **Paste is all or nothing:** if any pasted cell does not fit, or the block reaches beyond the table, nothing is pasted and the reasons are listed.
- **Record:** each edit (row, column ID, value) and the value it replaced (`before`). An edit that changes nothing is refused.

### Type changes
- **Allowed:** whole number ↔ decimal, date ↔ date-time, and any type ↔ text. Text to a date type needs a declared date format (ADR-017).
- **Every value must convert exactly** or nothing changes and the rows are listed:
  - whole numbers beyond ±2⁵³ cannot become exact decimals;
  - decimals must be whole and within the whole-number range to become whole numbers;
  - a date-time must be at midnight to become a date;
  - text must parse exactly by the import rules.
- **Metadata:** the measurement level may be set; levels and limits are kept only where the new type allows them. An identifier column stays text.

### Calculated columns
- **Operations:** add, subtract, multiply, divide (by a column or a number), natural, base-10 and base-2 logarithm, and standardise.
- **Missing values:** a missing input gives a missing result, counted in the results.
- **Undefined values are refused, not made missing:** a logarithm of zero or less, a division by zero, or a result too large to store stops the calculation with the rows listed. The user filters or edits those rows first, with a record.
- **Standardise:** (x − mean) ÷ SD with the **sample** SD (divisor n − 1), computed with `math.fsum` so it is deterministic. The record keeps n, the mean, the SD and the divisor. A constant column is refused.
- **Units are never guessed:** the result's unit is whatever the user gives (or none).

### Row filters
- **Conditions:** up to 20, all of which must hold: `=`, `!=`, `<`, `<=`, `>`, `>=`, `is missing`, `is not missing`.
- **Missing values never meet a comparison** (not even `!=`); only `is missing` selects them.
- **Order:** only numbers, dates and ordinal columns with levels can be compared with `<`/`>`; ordinal columns compare by level order.
- **A reason is required.** The record lists the number of kept and removed rows and the removed row numbers (all of them up to 10,000).
- **Refused:** a filter that removes nothing or removes every row.
- **Views:** "Show Matching Rows (view only)" uses the same matching code as the transformation and changes nothing.

### Reshapes
- **Wide to long:** the chosen value columns must agree in type, unit, measurement level, levels, limits and date format; differing units are never mixed. The new "names" column is text with the former column names as its levels.
- **Long to wide:** missing identifiers or names are refused; **a repeated identifier-and-name pair is refused** with the rows listed, because values are never combined (no mean, first or last). Combinations that do not occur become missing and are counted.
- **Left out:** columns not chosen are listed in the results; they stay in the source dataset.

### Reproduction
- **Reproduce This Version** re-runs a version's record from its stored inputs and compares the output with the stored version:
  - **edits and transformations:** the operation is rebuilt from the parameters (`from_parameters`) and run on the input version; the columns (names, types, metadata), every value and the results must match;
  - **imports:** the preserved original file is read again with the recorded options; the column specifications are rebuilt from the columns' `source_position` and the recorded left-out columns;
  - **metadata revisions:** the shared data file must be the input's file, and replaying the recorded changes must give the stored columns;
  - **unrecorded** versions (from before M2) cannot be reproduced and say so.
- **Outcome:** reproduced, different (with the differences listed), or not reproducible (for example a missing or damaged file, or a record that no longer runs).
- **Tolerance:** decimals that agree within a relative 1 × 10⁻¹² are reported as "reproduced, not exactly". Everything else must be identical.
- **Integrity:** every file read is checked against its recorded SHA-256 first.

### Data-quality checks (PRD §8.6)
- **Checks:** missing values; duplicate rows; repeated identifiers; an experimental unit in more than one group; a category spelt in more than one way (case, spaces); text among numbers in a text column; values outside declared levels; values below the detection limit; values outside the quantification range; measurements without a unit; no experimental-unit identifier; the same value in every row.
- **Concerns:** each finding is a problem, warning or note, with a message, the columns, the rows (up to 1,000 listed) and a suggested action. Double-clicking a finding selects its rows in the grid.
- **They only report.** Checks are computed on demand and never stored; they change nothing. Acting on a finding (an edit, a filter) is a separate, recorded step.

### Migration 007 (schema 6 → 7)
- Adds a trigger, `transformations_known_kind`, that refuses unknown kinds. Existing rows are untouched.
- Older application versions refuse schema-7 projects, so they never meet kinds they cannot show or reproduce.

### Interface
- **Data view:** editing, undo/redo, copy (tab-separated) and paste, Set to Missing, find (next/previous), sort and filter **views** (labelled "View only"), and a version picker.
- **Data menu and Transform toolbar menu:** Edit Column Details…, Change Column Type…, Calculate New Column…, Filter Rows…, Reshape…, Check Data Quality…, Reproduce This Version.
- **Dialogs** check the request with the domain rules, then run it off the GUI thread. A refused request keeps the dialog open with the reasons and rows, so nothing typed is lost.
- **Inspector:** each derived version shows what made it, from which version, the reason and the results.

## Exit-gate evidence (M3: "edits and transformations reproducible from their records")
- `tests/integration/test_reproduction.py`: a chain of every kind reproduces exactly; imports reproduce from CSV and XLSX with missing-value tokens, `;` separators with `,` decimals, and left-out columns; ten tampered records are each reported as different; a record that no longer runs, missing or damaged original and derived files, and an unrecorded version are each reported as not reproducible; tolerance edge cases.
- `tests/integration/test_transformations.py`: the rules above, including refusals that leave nothing behind, and an archive round trip that reproduces in the copy.
- `tests/integration/test_migration_007.py`: a real schema-6 project upgrades with `[7]`, its records unchanged, with a backup; the trigger refuses an unknown kind.
- `tests/integration/test_quality_checks.py`, `tests/unit/test_operations_domain.py`, `tests/ui/test_data_studio.py`.
- Planted faults (one at a time, each restored): see `docs/testing/README.md`.

## Consequences
- **Gains:** every change to values is a version with a record that can be checked. Undefined values, unit mixing, duplicate keys and silent row loss stop the operation with the rows listed instead of producing quietly wrong data.
- **Storage:** each edit or transformation writes a full Parquet copy of the output. Large datasets with many small edits use more space; batching edits into one save reduces it.
- **Strictness:** some everyday spreadsheet habits are refused (a log of zero, combining duplicates when widening). The refusal says what to do first.

## Limitations
- **Not in M3:** joins and merges, recoding or binning, formulas over several columns beyond the listed operations, per-value censoring (ADR-017), and branching histories.
- **Paste:** text only; no formats or formulas.
- **Find:** shows up to 10,000 matches.
- **Reproduction across versions of the application:** a record from an older application is re-run by the current code. A deliberate change in behaviour would show as "different"; such changes need their own ADR.
- **Windows:** not run.

## Alternatives considered
- **Edit cells in place:** rejected; it breaks PRD §8.5 and the lineage rule.
- **One version per typed cell:** rejected; it fills the history with versions nobody chose. Edits are batched and saved deliberately.
- **Store a diff instead of a full file:** postponed. A full file keeps every version readable on its own and is simpler to check; a diff store can come later behind the same records.
- **Turn undefined results into missing values** (as many tools do): rejected; it is silent imputation of missingness.
- **Combine duplicates when widening (mean, first):** rejected; it is an analysis choice hidden in a reshape.
- **Store quality findings:** rejected for now; they depend on the version only and are cheap to compute, and stored findings could go stale against metadata revisions.

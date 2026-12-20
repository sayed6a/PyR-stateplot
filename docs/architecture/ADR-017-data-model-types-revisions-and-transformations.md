# ADR-017 — Dates, declared levels and limits, metadata revisions and transformation records

- **Status:** Accepted for M2 (implemented 2026-12-12; Windows not run)
- **Date:** 2026-12-12
- **Owners:** Engineering; scope approved by the product owner on 2026-12-11 (Release 1 milestone M2)
- **Related requirements:** PRD v1.0 §8.2 (column metadata: permissible levels, detection and quantification limits, provenance), §8.4 (date formats at import; inference is advisory), §8.5 (each transformation records inputs, output, parameters, time and software version; derived versions, never overwriting); PRD v1.1 §11 (proposed schema: `dataset_versions.transformation_json`); `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M2 (exit gate: migrations tested forward from schema 5); amends ADR-006 (schema 6) and ADR-007 (immutability now covers every column field)

## Context
- Before M2 the stored types were text, whole number, decimal number and TRUE/FALSE.
  - Dates were imported as text. The xlsx reader turned date cells into ISO 8601 text and warned that "date types are not supported yet".
  - A nominal or ordinal column could not say which values were allowed or, for ordinal columns, their order. The order is part of an ordinal measurement.
  - Detection and quantification limits had nowhere to go.
- `dataset_columns` was partly immutable (migration 002 froze the name, type and position). Units, roles and measurement levels could still be changed in place by SQL, although no code did so. In-place edits would break PRD §8.5 and rule 8 of the project instructions (lineage).
- Each version's import parameters were stored only in `dataset_versions.transformation_json`. Nothing linked a version to its inputs in a form that later transformations (filtering, reshaping, joins) could reuse.
- Neither PRD defines how a version whose metadata (not values) changes should be stored.

## Decision
### Dates and date-times
- **Two new storage types:**
  - `date` is stored as Parquet `date32`.
  - `datetime` is stored as `timestamp[us]` **without a time zone**: the clock time is stored exactly as written.
  - Values carrying a zone suffix (`Z`, `+01:00`) are refused rather than converted.
- **The format is declared, never guessed.** A date column must name one of six formats: `YYYY-MM-DD`, `YYYY/MM/DD`, `DD/MM/YYYY`, `DD.MM.YYYY`, `DD-MM-YYYY`, `MM/DD/YYYY`.
  - A date-time column adds ` HH:MM[:SS[.ffffff]]`. ISO date-times also accept `T` as the separator.
  - Day and month may have one or two digits, except in ISO. The year always has four digits.
- **Suggestions:** only all-ISO values are suggested as `date` or `datetime`. Slash, dot and dash dates stay suggested as text, with a reason saying the day/month order must be chosen. `03/04/2026` is 3 April in one format and 4 March in the other.
- **Excel:** the workbook reader still produces ISO text. Under the ISO format, a `date` column also accepts a trailing midnight (`T00:00[:00[.0…]]`), which is how Excel stores a date-only cell. Any other time of day is refused for a `date` column, with a hint to choose `date and time`, so no measurement is truncated.
- **Calendar check:** values are matched against the format's pattern, then parsed with Arrow, then **every part (year, month, day, hour, minute, second) is compared with the digits written**, and year 0 is refused.
  - **Why:** `pyarrow.compute.strptime` silently rolls invalid values forward (found by experiment on pyarrow 26.0.1): `2026-02-30` becomes 2 March, second `:60` becomes the next minute, and year `0000` is accepted.
  - Impossible values stop the import with their rows listed ("real calendar dates…").
- **Display:** the grid always shows dates in ISO form (`2026-01-05`, `2026-01-31 17:05:09.250000`) whatever the source format, so the display is never ambiguous.
- **Measurement levels:** `interval` is allowed for dates; `ratio` is not.

### Declared levels
- **Which columns:** a text or whole-number column with the measurement level nominal or ordinal may declare its permitted values, in order (lowest first for ordinal). The limits are 1–1000 levels, each 1–256 characters, unique after trimming, with no control characters.
- **Whole numbers:** whole-number levels are stored in canonical form (`+3` and `007` become `3` and `7`). Values are compared as stored numbers, so `01` matches the level `1`.
- **Ordinal text needs levels.** An ordinal text column without levels is refused, because alphabetical order would be an invented order. An ordinal whole-number column is ordered by its numbers and may leave levels out.
- **At import:** a present value outside the levels is an import error (`unexpected_level`). It lists the rows and offers each missing value as a level to add. Nothing is dropped or recoded. Missing-value tokens are not levels.
- **Storage:** `dataset_column_levels(column_id, level_position, level_value)`, immutable.

### Detection and quantification limits
- **What:** LOD, LLOQ and ULOQ, in the column's unit, on numeric columns only.
- **Rules:** values must be finite; LOD ≤ LLOQ; the lower limit < ULOQ.
- **Metadata only:** limits never change, censor or flag stored values. Per-value censoring states (PRD §8.2, integrity rule 3) are a later milestone. Values such as `<0.1` are still suggested as text, as before.
- **Storage:** `dataset_columns.metadata_json` (`limits`), together with `date_format`.

### Metadata revisions
- **What a revision is:** a new dataset version that changes only what the columns *mean*: names, roles, measurement levels, units, descriptions, levels and limits.
  - It is made only from the dataset's **latest** version (`not_latest_version`), so each dataset's history stays a line.
  - Every column must be listed exactly once, and the import rules apply again.
  - The storage type and date format cannot change. Changing a type rewrites values, and is a transformation for M3.
- **No change:** a revision that changes nothing is refused (`no_metadata_change`), so empty versions are never made.
- **Shared data file:** the new version **shares the earlier version's Parquet file and original file**.
  - It has the same `relative_path` and `sha256` and its own column rows with new IDs. Each new column's `metadata_json` names the column it was `revised_from_column_id`.
  - A shared file is stored, listed in the manifest, archived and checked once.
  - The reader maps the version's column names onto the stored columns by position, and checks the row count and the types first.
- **Levels must cover stored values:** if a revision declares or changes levels, every stored value of the column is read and must be one of them (`levels_do_not_cover_values`). Values are never changed to fit the levels.
- **Record:** a `dataset.metadata_revised` provenance event and a transformation record. Its parameters are the source version, an optional reason, each change (field, before, after) and the old-to-new column ID map.
- **UI:** M2 shows revisions in the inspector ("Made by: Metadata revision of version N", the reason, each change, "Data file: shared with the earlier version"). The dialog for *editing* metadata belongs to M3. In M2 a revision is made through `DatasetService.revise_metadata`.

### Transformation records
- **Every version has one record:** every dataset version is the output of exactly one row in `transformations`, and its ordered inputs are in `transformation_inputs`. Each input is exactly one of an earlier dataset version or a preserved original file (a CHECK constraint).
- **What a record holds:** the kind (`import`, `metadata_revision`, `unrecorded`), the parameters, the application version, the engine versions and the time. Both tables are immutable.
- **Who writes it:** imports and revisions write the record in the same transaction as the version.
- **Why a table and not just `transformation_json`:**
  - lineage queries ("which versions came from this file or this version") need indexed inputs;
  - transformations with several inputs (joins, M3) need ordered inputs;
  - an engine field and a back-filled flag have no place in the version's own JSON.
- **The JSON stays:** `transformation_json` is kept unchanged; the import record's parameters are a copy of it.

### Migration 006 (schema 5 → 6)
- **Adds:**
  - the three tables;
  - indexes, including `dataset_versions.source_dataset_version_id`;
  - immutability triggers on the new tables;
  - `dataset_columns_no_update`. Every update of a column row now aborts with "column metadata is immutable; revise it as a new version". No code updated column rows before.
- **Back-fill:**
  - **One record per existing version**, marked `backfilled = 1`, with a random version-4 UUID generated in SQL.
  - **Kind:** `import` only when the stored `operation` is exactly `import`; otherwise `unrecorded`.
  - **Copied:** the application version and engine are copied only when they have the expected JSON type ("not recorded" and `{}` otherwise).
  - **Damaged records:** a version whose `transformation_json` is not a JSON object gets parameters `{}` instead of failing the upgrade. The original JSON stays in `dataset_versions`.
  - **Inputs:** the version's raw file, and its `source_dataset_version_id` if one is set.
- **Shown in the inspector:** back-filled records say "record written when the project was upgraded".
- **Upgrading:** as for every migration, the upgrade is explicit, takes the project lock, backs up the database first (`backups/…-schema-v5.sqlite`) and records a `project.migrated` event (ADR-006).

## Exit-gate evidence (M2: "migrations tested forward from schema 5")
`tests/integration/test_migration_006.py`:
- **The starting project:** built with the current services (import, design, validated experiment, analysis with the stub engine, saved graph, second import). Migration 006's objects are then removed. The test first asserts that the database schema is **identical to a fresh schema-5 database**, so the upgrade is tested on a real schema-5 project and not an approximation.
- **Upgrade:**
  - opening is refused with `MigrationRequiredError`;
  - the upgrade applies `[6]`;
  - every pre-existing row of eight tables is unchanged (provenance gains only `project.migrated`);
  - one backup is made and the project checks clean.
- **Back-fill:** one record per version, kind `import`, a valid UUID, the raw-file input, `backfilled = 1`, the app version copied from the import record and parameters equal to `transformation_json`.
- **Unknown or damaged records:** an unknown operation, `{}`, a JSON array and text that is not JSON all upgrade, to `unrecorded`, with no guessed values.
- **After the upgrade:** the old version reads, the old analysis result and graph load, the migrated version can be revised, a new import is not back-filled, the project checks clean, and an archive export and import of the migrated project checks clean.
- **Empty project:** a schema-5 project with no datasets upgrades.

## Consequences
- **Gains:** dates, ordered categories and assay limits are stored with their meaning. A wrong day/month order, an impossible date or an unexpected category stops the import with the rows listed, instead of producing silently wrong data. Lineage from an original file to any version can be queried and is ready for M3 transformations.
- **Lost:** column metadata can no longer be changed in place, even by a future maintenance script. Every change is a new version.
- **Shared files:** a shared Parquet file is referenced by several versions. The only deletion of data files today is the interrupted-import clean-up, which already skips any registered path. Any future clean-up must count references.
- **Analyses:** they continue to name the exact dataset version they used. A revision does not alter an existing analysis or graph; re-running on the revised version is the user's explicit choice.

## Limitations
- **Not supported:**
  - time zones and zone offsets;
  - two-digit years;
  - month names (`5 Jan 2026`);
  - time-only columns (an Excel time-of-day cell stays text).
- **Postponed to M3:** type changes and the metadata-editing dialog. In M2, levels are edited at import (Levels… button) and revisions are made through the service.
- **Censoring:** limits are recorded but values below them are not marked censored (later milestone).
- **Preview:** the levels dialog offers values from the preview rows only. Values in later rows are caught at import as `unexpected_level` errors.
- **Windows:** not run.

## Alternatives considered
- **Guess the day/month order from the values** (as spreadsheet programs do): rejected. It is only decidable when some day exceeds 12, it changes with the rows previewed, and a wrong guess is silent.
- **Store dates as text with a format tag:** rejected. Every consumer would have to parse them again, and sorting and ranges would be wrong.
- **Copy the Parquet file for a metadata revision:** rejected. It doubles the storage for an unchanged file and adds a checksum and archive entry for identical data. Sharing is safe because data files are immutable.
- **Allow revising any version (branching history):** postponed. It needs a UI to explain branches and is not needed for Release 1.
- **Store levels in `metadata_json`:** rejected. A table with position and uniqueness constraints lets SQLite enforce order and duplicates, and levels can be queried.

## Amendment 2026-12-12: postponed items delivered (M3)
- Type changes and the column-details dialog, postponed above, were delivered in M3 (ADR-018). Type changes are transformations that rewrite values; the dialog makes metadata revisions exactly as described here.
- Every record kind can now be re-run: Reproduce This Version checks imports, metadata revisions and the M3 kinds against their records (ADR-018).

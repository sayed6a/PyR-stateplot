# ADR-007 — Preserved raw files and the import journal

- **Status:** Accepted for the prototype
- **Date:** 2026-11-15
- **Owners:** Engineering (to be reviewed by the product owner)
- **Related requirements:** PRD v1.1 §10, §15.1, §15.2, §17.3; PRD v1.0 §13, §15.4; CLAUDE.md §4.1, §4.4, §4.8; audit A-1, A-2

## Context
PRD v1.1 §11 has no record for the preserved original file (A-1) and no journal for interrupted imports (A-2). §15.1 lists import steps but says that a filesystem rename and a SQLite transaction are not atomic together, and that the ordering must allow recovery.

## Decision
**Migration 002** (`002_raw_files_and_import_journal.sql`) adds:
- **`raw_files`**: one row per original file copied into `data/raw/<raw_file_id>/<portable name>`, with:
  - the original name and the source path and modification time at import;
  - project-relative path, media type, size and SHA-256.
- **Two new `dataset_versions` columns**: `raw_file_id` (foreign key to `raw_files`) and `size_bytes`.
- **`import_operations`**: the journal. Each row records a state (`started`, `committed`, `failed`, `cancelled`, `abandoned`), every path the operation may create, the resulting dataset version and any error.
- **Triggers**: `raw_files` and `dataset_versions` rows cannot be updated or deleted. A column's version, name, type and position cannot be updated, and columns cannot be deleted. Scientific metadata (role, level, unit) stays editable for a later milestone. Corrections create new versions.

**Import order.** It differs from the §15.1 list, as that section allows:
1. Insert the journal row (`started`) with all planned paths.
2. Copy the original under a staged name, hashing in the same pass. Compare the hash with the one taken at preview; if the source changed, stop.
3. Read and convert the **preserved copy**, so the analytical data derive from exactly the stored bytes. Write the Parquet file staged, read it back, compare and hash it.
4. Rename both files into place, refusing to overwrite.
5. In one transaction: register the raw file, the dataset, the version, the columns and a `dataset.imported` provenance event, and mark the journal row committed. The event records the source and Parquet checksums, options, engine versions and app version.
6. Rebuild `manifest.json` from the database.

Files are in place before the commit, so the database never refers to a missing file. On any in-process failure, the app does three things:
- removes the files it created (never a registered file, never anything outside `data/raw/` or `data/imported/`);
- removes the empty folders it created;
- marks the operation `failed` or `cancelled`.

If the process is killed between steps 1 and 5, the row stays `started`:
- Inspection reports `import_interrupted` as a warning.
- When the GUI opens the project, it calls `discard_interrupted_imports`, which removes the listed unregistered files, marks the row `abandoned` and records a `dataset.import_abandoned` provenance event.

**Integrity checking.** It extends ADR-006:
- Every file the database registers must exist and match its recorded size and SHA-256. Failures are reported as `data_file_missing` and `data_file_checksum_mismatch` errors, and the project is not opened.
- Opening a dataset re-verifies the Parquet checksum and shape.
- The manifest lists registered files with the **database** checksums, so rebuilding it can never bless a damaged file.
- A manifest that disagrees with the database is a `manifest_out_of_date` warning fixed on the next save. That covers a crash after the commit but before the manifest rebuild.
- Unregistered manifest entries keep the P1 disk checks.

**Folders** are created lazily: `data/raw/<id>/` and `data/imported/` only when the first import runs.

## Evidence
On macOS arm64 on 2026-11-15, `tests/integration/test_dataset_import.py` and `tests/integration/test_dataset_failures.py` cover:
- a byte-identical raw copy;
- persisted rows inspected directly;
- reopening in a separate process;
- a failure injected at each of six stages, each leaving no files and no rows;
- cancellation;
- a child process killed after both files are in place, followed by detection and clean-up;
- a forged journal entry listing registered and outside paths, of which nothing is removed;
- detection of a modified raw file, a corrupt Parquet file and a missing Parquet file;
- recovery from a stale manifest;
- immutability triggers;
- the 001 → 002 upgrade with existing rows.

## Consequences and limitations
- **Re-imports.** Each import keeps its own copy of the original. Re-importing the same file stores a second copy (the preview says so); no deduplication.
- **Source path.** `raw_files.source_path` keeps the absolute path the file came from, for provenance. It can reveal local folder names if the project is shared. Archives leave it out by default (ADR-013).
- **Crash during the commit.** A crash inside the step 5 transaction leaves a SQLite hot journal. Inspection reports it as `database_needs_recovery` (ADR-006); File › Check Project… recovers it (ADR-013).
- **No cross-process lock.** Two app instances importing into the same project at once is unsupported. Interrupted-import clean-up could then remove another instance's staged files. Cross-process locking is not implemented (ADR-006). *(Closed 2026-12-12: the project lock of ADR-016 keeps a second copy out, so clean-up runs only in the copy that holds the project.)*

## Amendment 2026-12-12: leaving columns out at import
Requested by the product owner after an Excel import kept empty columns (an empty column A and empty columns between the data).
- A column definition now has `include`. Every source column must still be listed, so leaving one out is an explicit choice; at least one column must be imported. Only included columns are checked for names, types and roles.
- The preview proposes leaving out a column only when it is blank in every row of the file. If the preview read only the first rows, the column stays included and the reason says so, because later rows may hold values.
- Left-out columns are not converted or stored. The dataset version records them in `transformation.excluded_columns` (source position, header and number of non-blank values) and `source_column_count`; the `dataset.imported` event lists their positions. A left-out column that holds values produces the warning `excluded_column_has_values`, shown in the inspector. The preserved original file is unchanged and keeps every column.
- Stored column positions number the dataset's columns 0…n−1; the position in the source file is in each column's metadata (`source_position`), as before.
- No schema change: the record lives in the existing JSON columns.
- Tests: `tests/integration/test_import_column_choice.py`, `tests/unit/test_dataset_domain.py`, `tests/ui/test_data_grid.py`.

## Revisit triggers
- P3: datasets linked to experiments.
- P6: archive, hot-journal recovery, locking.
- Derived dataset versions or metadata editing.

## Amendment 2026-12-12: column rows fully immutable, versions may share files (M2)
- Migration 002 froze a column's version, name, type and position. Migration 006 adds `dataset_columns_no_update`, so units, roles, measurement levels and descriptions can no longer be changed in place either. A change is now a metadata revision: a new version with new column rows (ADR-017).
- A metadata revision shares its source version's Parquet file and raw file. `registered_files` lists a shared file once, and interrupted-import clean-up still never deletes a registered path.
- The revisit trigger "derived dataset versions or metadata editing" was reached; ADR-017 records the decision.

## Amendment 2026-12-12: derived versions use the same safeguards (M3)
- Each edit or transformation is journalled in `import_operations` before its file is written (label "<kind>: <dataset> version <n>"), and its file is written under a temporary name and renamed, as for imports. An interrupted transformation is cleaned up like an interrupted import; `data/derived/` is one of the folders the clean-up may touch, and it still never deletes a registered path.
- A derived version's `raw_file` is its input's original file, so lineage from every version back to a preserved original stays one query (ADR-018).

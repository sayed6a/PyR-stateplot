# ADR-006 — Project format version 1

- **Status:** Accepted for the prototype
- **Date:** 2026-11-15
- **Owners:** Engineering (to be reviewed by the product owner)
- **Related requirements:** PRD v1.1 §10, §11; PRD v1.0 §15.1, §15.2, "Backup before database migrations"; audit C-3, A-7, A-8, A-9; `prompts/P1`

## Context
The project folder layout and file roles become part of a persistent format: later changes need a project-format migration. PRD v1.0 and v1.1 list different folder names (C-3), duplicate identity data between `project.json` and SQLite (A-8), put `PRAGMA foreign_keys` inside a migration transaction where SQLite ignores it (A-7), and allow WAL only once backup/checkpointing exists (A-9).

## Decision
**Layout.** PRD v1.1 §10 names, plus `backups/` from PRD v1.0 §15.1 (needed for pre-migration backups). A new project contains only `project.json`, `project.sqlite` and `manifest.json`; every other folder is created when first used. Creation happens in a hidden staging folder beside the target and is renamed into place only when complete, so a failure leaves nothing behind.

**Authority.** The single `projects` row in SQLite is authoritative for identity, name, description and timestamps. `project.json` is a small identity and version file (format marker `pyr-stateplot-project`, `project_id`, name, description, `project_format_version` 1, `database_schema_version`, timestamps, writing app version), rewritten atomically on save. A mismatched `project_id` is an error; a stale `database_schema_version` is a warning fixed on the next save.

**Manifest.** `manifest.json` (version 1) lists managed files with project-relative forward-slash paths, roles, sizes and SHA-256. The database is listed without a hash because it changes on every write; SQLite `integrity_check` and `foreign_key_check` verify it instead. The service rebuilds the manifest only when every other check passes; an externally edited `project.json` is reported as a checksum mismatch and is not silently accepted. From P2 the manifest also lists every raw and Parquet file the database registers, with the database checksums, and disagreement with the database is a warning fixed on the next save (ADR-007).

**Database.** Every connection: `foreign_keys=ON` (verified), `busy_timeout=5000`, `trusted_schema=OFF`, autocommit with explicit `BEGIN IMMEDIATE`/`COMMIT`/`ROLLBACK`. Rollback journal (`journal_mode=DELETE`); WAL deferred to P6. Migration `001_initial.sql` is PRD v1.1 §11.1 without the ignored `PRAGMA` line; migration `002_raw_files_and_import_journal.sql` (P2) adds preserved-file records, the import journal and immutability triggers (ADR-007). Migration `003_design_mappings_and_validations.sql` (P3) adds dataset-to-design mappings and stored design validations (ADR-008). Migration files may not contain transaction control or `PRAGMA foreign_keys`; numbering must be contiguous. No `ON DELETE CASCADE` anywhere.

**Opening.** Always a read-only inspection first (`mode=ro` connection; nothing is created or modified). The project is opened for writing only with no errors, supported versions and no pending migrations. Older databases are never upgraded implicitly: `migrate_project` backs up to `backups/project-<UTC stamp>-schema-v<N>.sqlite` with the SQLite backup API, applies each migration in its own transaction, re-checks integrity, records a `project.migrated` provenance event and rewrites `project.json` and the manifest. `project.created` is also recorded as a provenance event.

**Saving and closing.** Database writes commit in their own transactions. `save()` updates `updated_at` and rewrites `project.json` and the manifest; `close()` does not save, so opening and closing a project changes no file.

**Single writer.** One open session per project per `ProjectService`. A rollback journal left by an interrupted write is reported as `database_needs_recovery` (recovery belongs to P6). No cross-process lock beyond SQLite's own file locking. *(Superseded 2026-12-12 by ADR-016: an operating-system project lock, held by every writing operation, and folder identity for the single-open guard.)*

**Not implemented.** A recent-projects list: not defined in either PRD (prompt item 9). *(Added in M1, 2026-12-12, ADR-016.)*

## Evidence
`tests/integration/test_database.py`, `test_project_lifecycle.py`, `test_project_integrity.py`, `tests/unit/test_project_paths_and_domain.py`: create/open/save/close/reopen, a clean restart across two processes (path with a space), foreign-key enforcement, rollback, duplicate IDs, 24 damaged-project cases and 2 newer-version cases, each confirmed not to modify files, missing database, migration idempotency, failed migration leaving the previous version, backup and restore, path traversal including symlinks. macOS arm64, Python 3.13.15, 2026-11-15: 123 passed, 1 skipped by design.

## Consequences
Folder names and the two JSON file formats are now versioned contracts. Later milestones add tables only through new migrations (A-1 raw-file records and A-2 import journal: done in P2 by migration 002; A-4 review status in P4; A-5 figure–graph link in P5).

## Risks and limitations
- **Network and synced folders.** SQLite locking is unreliable on network filesystems, and WAL does not work there at all. Projects must be on a local disk. Not detected yet.
- **Case-insensitive filesystems** (macOS default, Windows): the single-open guard keys on `Path.resolve()`, which does not normalise letter case, so one project opened through two differently cased paths in the same process is not caught. *(Fixed 2026-12-12, ADR-016.)*
- **Windows:** not run. Symbolic-link tests need extra privileges there; `os.rename` and `os.replace` semantics differ slightly.
- Hot-journal recovery and archive import: done in P6 (ADR-013).

## Revisit triggers
P2 (managed raw and Parquet files enter the manifest); P6 (WAL, recovery, ZIP snapshots); any reported data loss; Windows validation.

## Amendment 2026-12-12: schema 6 (M2)
Migration 006 adds column levels and transformation records, and back-fills one record for each existing dataset version (ADR-017). The upgrade follows this ADR unchanged: it is explicit, makes a backup first and records a `project.migrated` event. It is tested forward from a real schema-5 project (`tests/integration/test_migration_006.py`). A shared data file (a metadata revision reuses its source version's Parquet file) is listed once in the manifest.

## Amendment 2026-12-12: schema 7 and derived data files (M3)
- Migration 007 adds a trigger that refuses unknown transformation kinds and admits the six M3 kinds (ADR-018). It changes no rows. The upgrade follows this ADR unchanged and is tested forward from a real schema-6 project (`tests/integration/test_migration_007.py`).
- Edits and transformations write their output to `data/derived/<version_id>.parquet`. These files are managed like imported Parquet files: checksummed, listed in the manifest, archived and checked.

## Amendment 2026-12-12: schema 8 (M4)
Migration 008 rebuilds `conditions` with a `factor_name` column, unique per factor (ADR-019). It is the first migration run with foreign keys off: the runner switches them off only for a migration whose first line is `-- runner: foreign-keys-off`, requires `PRAGMA foreign_key_check` to be empty before COMMIT, and switches them back on. The upgrade is otherwise unchanged (explicit, backup first, `project.migrated` event) and is tested forward from a real schema-7 project (`tests/integration/test_migration_008.py`).

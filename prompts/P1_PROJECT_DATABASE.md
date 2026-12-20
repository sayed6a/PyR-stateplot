# Prompt P1 — Project folder, SQLite database and recovery foundation

<role>Implement prototype milestone P1 as a senior application/data engineer.</role>

<read_first>
Read root `CLAUDE.md`, both PRDs, audit findings, P0 ADRs and `docs/PROJECT_STATE.md`. Inspect the actual P0 implementation and tests before editing.
</read_first>

<goal>
Implement reliable folder-based project creation/opening, manifest handling, SQLite connection management, schema migrations, basic integrity checking and save/reopen behavior.
</goal>

<scope>
1. Implement project create/open/close services through application-level APIs.
2. Create project root and required directories lazily as needed; do not create unnecessary empty folders.
3. Write a versioned `project.json` and `manifest.json` with stable project ID, display name, schema versions, timestamps and relative path conventions.
4. Implement SQLite connection management with foreign keys enabled on every connection, explicit transaction boundaries, busy timeout and safe connection lifecycle.
5. Implement a numbered migration runner and initial migration from PRD v1.1 section 11, after reconciling it with PRD v1.0 and audit findings.
6. Include migration tracking and a backup/checkpoint strategy appropriate to SQLite journal mode. Document WAL limitations for network filesystems; do not advertise multi-machine SQLite concurrency.
7. Implement project integrity checks for manifest/database agreement, schema version, required files and safe path containment.
8. Implement project-level error classes and actionable user-facing errors.
9. Add project recent/opened metadata only if defined in the PRD and kept outside immutable scientific records where appropriate.
10. Add fixtures for valid, malformed, partially missing and incompatible projects.
</scope>

<data_integrity>
- Use UUID or another documented stable ID strategy; do not rely on display names as primary keys.
- Prevent path traversal and references escaping the project root unless explicitly represented as an authorized external link.
- Do not use destructive cascade rules for scientific history without explicit justification.
- Do not silently rewrite project manifests when opening an older project; use explicit migrations.
- Project open must be read-only until compatibility and integrity checks succeed.
</data_integrity>

<verification>
Test create/open/close/reopen; foreign-key enforcement; failed transaction rollback; duplicate project identifiers; corrupt/missing manifest; unsupported schema version; missing database; migration idempotency; database checkpoint/backup restore; path traversal rejection; and a clean process restart. Inspect persisted rows directly in tests.
</verification>

<exit_gate>
P1 passes when a created project can be closed and reopened, schema version is recorded, foreign keys are enforced, integrity failures are reported safely and migrations are testable without data loss.
</exit_gate>

<final_report>
Update project state and ADRs. Report migrations, test commands/results, known platform differences and whether P1 is Verified. Stop after P1.
</final_report>

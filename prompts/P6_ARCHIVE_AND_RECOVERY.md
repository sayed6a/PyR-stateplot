# Prompt P6 — Portable archive, integrity and recovery

<role>Implement prototype milestone P6 as a project-storage and reliability engineer.</role>

<read_first>
Read PRD v1.1 sections 10, 15, 17, 19–21 and the current project/database/file-storage code. Inspect existing project fixtures, WAL settings and backup logic.
</read_first>

<goal>
Implement safe project integrity validation, database-consistent snapshotting, portable ZIP export/import, archive manifests/checksums and missing/altered asset detection.
</goal>

<scope>
1. Implement a project validator that checks manifest/database/schema agreement, required paths, path containment and referenced assets.
2. Compute and verify SHA-256 checksums for managed source and generated files where required.
3. Implement a SQLite-consistent backup/checkpoint process. Do not copy only the main database file while WAL state could be outstanding.
4. Build an archive from an explicit inclusion plan. Exclude caches, temporary files, secrets, local credentials and unsafe symbolic-link targets.
5. Include project metadata, required datasets/assets, database, manifest, environment instructions and checksums according to the selected archive options.
6. Write archive to a temporary output, validate its contents and only then finalize it.
7. Validate archive paths against zip-slip/path-traversal attacks before extraction.
8. Extract to a staging directory; validate manifest, checksums and database integrity; only then make the imported project available.
9. Detect missing and altered assets. Provide relinking status; do not silently delete unresolved references.
10. Test moving the extracted project to a different path and reopening it using relative internal paths.
11. Record archive contents and export event in project provenance where appropriate.
</scope>

<security_rules>
- Do not archive `.env`, private keys, credentials, personal Claude settings or local caches.
- Do not follow symbolic links outside the project root by default.
- Do not overwrite an existing project during import without explicit approval.
- Do not extract untrusted archive paths directly into a user-selected destination.
- Treat external file references separately from managed project files.
</security_rules>

<verification>
Test archive round-trip, checksum mismatch, missing asset, corrupt SQLite DB, interrupted archive write, interrupted extraction, path traversal entries, symlinks, external references, WAL/checkpoint consistency and reopen from a different folder path. Include negative security tests.
</verification>

<exit_gate>
P6 passes when a validated project archive can be exported, extracted, reopened and checked; altered/missing files and malicious archive paths are detected; no committed project data is lost during the process.
</exit_gate>

<final_report>
Report archive contents, exclusions, checksum coverage, recovery behaviour, security tests and limitations. Stop after P6.
</final_report>

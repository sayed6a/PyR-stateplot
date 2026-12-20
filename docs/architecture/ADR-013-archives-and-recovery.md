# ADR-013 — Project archives and recovery

- **Status:** Accepted for the prototype
- **Date:** 2026-12-11
- **Resolves:** audit A-9 (WAL), the P6 items left open by ADR-006 and ADR-007
- **Related:** ADR-006, ADR-007, ADR-010; CLAUDE.md §4.1, §4.8, §8; PRD v1.0 §15.4, §15.5; PRD v1.1 §10, §11.3, §17.3

## Decision

### Archive format (version 1)
A ZIP file. It is a snapshot for transfer, not a live project, and it is not encrypted.

| Entry | Content |
|---|---|
| `archive.json` | Every other file with its size and SHA-256, the options used, and notes |
| `README.txt` | How to open it |
| `environment/` | Python, package and R versions; `renv.lock` and `uv.lock` when available |
| `project/` | The project folder; it also opens if unzipped by hand |

The project ID is kept, because the archive is a copy of the same project.

### Export
1. The project must pass its integrity check.
2. The database is copied with SQLite's backup function, which includes committed changes still in a write-ahead log.
3. **The contents are decided from that copy**: the three project files, every registered file, and recorded exports. Anything else in the folder (`.env`, keys, notes, caches, `backups/`) stays behind. The user is shown the names of those files; the archive does not contain them.
4. The file is written under a hidden temporary name, read back and compared with every checksum, and only then given its name. An existing file is replaced only if the user agrees.

### Import
An archive is treated as untrusted.
1. **Before anything is written:** entry names (no absolute paths, `..`, backslashes, drive letters, control characters, Windows-reserved names, or names that collide on macOS or Windows), no links, special files or encryption, and a list of contents that matches exactly in names and sizes. The unpacked size must fit on the disk.
2. **While unpacking** into a hidden folder: the size and checksum of every file.
3. **Then the project as a whole:** the normal integrity check; exactly the tables and triggers this application creates; no unregistered file.
4. Only then is the folder given its name. An existing file or folder is never replaced, even an empty folder.

### Recovery
- **Interrupted database write:** copies of the files as found are kept in `backups/`. SQLite then undoes the unfinished change or takes in the write-ahead log, and the result is checked. If another program is using the database, nothing is changed.
- **Missing or changed files:** the user points to a file or folder. A file is used only if its checksum is the recorded one, whatever its name. A changed file is moved into `backups/`. A reference that cannot be resolved stays and is reported.
- Export, import, recovery and restored files are recorded as provenance events.

### Write-ahead logging (A-9)
The rollback journal stays. Nothing in the prototype needs concurrent writers, and one database file is simpler to copy and inspect.

## Deviation from the PRD
PRD v1.0 §15.5 asks for content selection including raw data. **Original data files and analysis files cannot be left out**, because the project would then fail its own integrity check and lose the originals (CLAUDE.md §4.1, §4.8). The options are: leave out exported graphs and figures, and leave out local folder names.

## Privacy
By default, the copy in the archive has no original file locations, and home-folder names in run records become `~`. The live project keeps them. Because these records are protected, the triggers are removed and restored in the copy only, and the database is compacted so that the old text is not left in unused pages.

Not covered: folder names outside the home folder in R library paths, and text inside data files, names or descriptions. An analysis file that mentions a home folder cannot be changed, because its checksum is recorded; the archive notes it.

## Limitations
- **No encryption and no signature.** The checksums detect damage. They do not prove who made an archive.
- **Original and copy share a project ID** and can then diverge; they are not merged.
- **Exports left out still have records**, so a project imported without them lists exports it does not have.
- **A process that is killed** can leave a hidden `.partial-` file or `.importing-` folder. It is safe to delete and is not cleaned up automatically.
- **Two copies of the application** must not change one project at the same time; there is still no lock between processes. *(Closed 2026-12-12 by ADR-016; repairs also take the lock.)*
- **No restore from `backups/`** in the window; import an archive instead.

## Evidence (2026-12-11, macOS arm64 only)
- The test suite covers export, import, damaged and malicious archives, and recovery; results are in `docs/testing/README.md`.
- 42 deliberate faults: 38 are caught. The other 4 have no effect because a second safeguard applies: other name rules also refuse `..` and absolute paths (2 faults), a later write detects the locked database, and files are matched by checksum in any case.
- The real-data validation project was exported, imported, damaged and repaired.
- Not tested: Windows, network drives, very large projects, and a real power failure.

## Amendment 2026-12-19 (M9): the same rule check for project folders
Until now only an imported archive was compared with the tables and triggers that this application creates. A project **folder** received from someone else was opened without that check, although a planted trigger would run there in the same way.

- **Opening, upgrading and repairing** now compare the database with the one that the same migrations create (`infrastructure/database/schema_check.py`). An added, missing or changed trigger or view is an error, `schema_altered`; nothing is written.
- **A different table or index is a warning** (`schema_differs`). It cannot act by itself, and an error could lock people out of their own project. An archive is still refused for it.
- **There is no repair** for an altered rule: the user imports an archive instead. Putting the rules back would hide that stored results may have been changed while they were missing.
- **A stored record that cannot be read** is now one error, `record_damaged`, instead of various Python errors.

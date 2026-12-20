# ADR-016 — One writer per project, folder identity and the recent-projects list

- **Status:** Accepted for M1 (implemented 2026-12-12; Windows not run)
- **Date:** 2026-12-12
- **Owners:** Engineering; scope approved by the product owner on 2026-12-11 (Release 1 milestone M1)
- **Related requirements:** PRD v1.1 §11.3 (single writer); PRD v1.0 §8 (project management); `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M1; supersedes the "no cross-process lock" limitations in ADR-006, ADR-007, ADR-013 and ADR-014

## Context
- Before M1, a project could be open only once **per `ProjectService`**, keyed on `Path.resolve()`.
- Two copies of the application, the Qt window and the JSON Lines backend, or two services in one process could all write to the same project. ADR-007 noted that an interrupted-import clean-up in one copy could remove files another copy was still importing.
- On case-insensitive filesystems (the macOS default, and Windows), `Path.resolve()` keeps the letter case it was given, so `Study` and `study` counted as two projects.
- Neither PRD defines a recent-projects list. Release 1 scope (M1) adds one.

## Options considered for the lock
- **An operating-system lock on a file in the project folder (chosen).** `flock` on macOS and Linux, a one-byte `LockFile` region on Windows. The operating system drops the lock when the holder exits or crashes, so there are no stale locks to clean up by hand.
- **A PID file with liveness checks.** Process IDs are reused, and liveness cannot be checked across computers, so a stale file can block a project or a live one can be overridden.
- **SQLite's exclusive locking mode on `project.sqlite`.** It would also block read-only inspection from the second copy, which would then report a confusing "database is locked" instead of saying who has the project.

## Decision
### Lock
- **File:** `.pyr-stateplot.lock` in the project folder (`infrastructure/storage/project_lock.py`).
- **Who takes it:** `ProjectService` takes it before inspecting a project for opening, and the open session holds it until it is closed. Every operation that writes takes it too: upgrade (migration), manifest rebuild, database recovery and file restore. Read-only inspection (Check Project) does not need it.
- **Refusal:** a second opener is refused at once with `ProjectLockedError` (`project_locked`). Nothing waits or retries.
- **Holder text:** the lock file holds JSON with the schema version, app name and version, process ID, computer name and opening time (UTC). It is used only to explain a refusal, for example "open in another copy of PyR stateplot (process 4242), since 2026-12-12 08:31 UTC", and is never trusted as the lock itself.
- **Leaving no file behind:**
  - On release, the file is removed while the lock is still held.
  - An opener checks that the file it locked is still the one at the path (same device and file number), and tries again otherwise. A test forces this race.
  - On Windows, a file that another process has open cannot be removed; removal is then skipped.
- **Crashes:** a crashed copy leaves the file but not the lock. The next opener takes it over and removes it on close.
- **Safety:** the file is opened without following links (`O_NOFOLLOW` where available), so a planted link cannot redirect the write. A folder that cannot be written is refused with a message asking for a local, writable disk.
- **Archives:** the lock file is never archived or listed as "left out".
- **Same process:** `flock` and `LockFile` both conflict between two handles in one process, so two services, or two windows, in one copy are also kept apart.

### Folder identity (the case-insensitive guard)
- Within a service, open projects are keyed by the folder's device and file number (`folder_key`). Letter case, symbolic links and `..` therefore all name the same project.
- A filesystem without file numbers falls back to `os.path.normcase` of the resolved path.
- `ProjectSession.root` is still the resolved path.

### Recent projects
- **Where:** `recent-projects.json` in the application data folder (schema version 1, written atomically; `bootstrap/recent_projects.py`). Each entry holds the resolved path, project name and the time it was last opened.
- **Content:** at most 10 entries, newest first, one per folder however its path is spelled. Updated after every successful open, including after creating a project.
- **Where it shows:** File › Open Recent, and the arrow on the toolbar's Open button.
- **Missing folders:** an entry whose folder is missing stays listed, marked "(not found)", because the disk may simply be disconnected. Choosing it offers to remove it. Clear Menu empties the list.
- **What it is not:** a convenience only. A project chosen from it goes through the normal open, with inspection and the lock. A damaged list file is logged and treated as empty, and is replaced at the next open.
- **Privacy:** the list stays in the local data folder and is never put into projects or archives.

## Consequences
- Two copies of the app, or the Qt window and the JSON Lines backend, can no longer change one project at the same time. ADR-007's clean-up risk is closed.
- Archive export needs an open session, so it runs under the exporting copy's lock. Archive import creates a new folder and needs no lock.
- An open project has one extra file in its folder.

## Limitations
- **Windows has not been run.** The Windows branch (`msvcrt.locking` on a byte far beyond the text) is untested until CI runs there (ADR-001 condition 1).
- **Network and cloud-synced folders.** File locks are unreliable there, as with SQLite (ADR-006). Projects must still be on a local disk; this is not detected.
- **A second instance is not focused.** Opening a project that another copy holds shows the refusal. It does not bring the other window forward.

## Tests
- `tests/integration/test_project_lock.py` (18 tests):
  - another process holding the project;
  - two services in one process;
  - writes refused while locked, with the files unchanged;
  - crash recovery and a leftover lock file;
  - a linked lock file and a read-only folder;
  - lock release after a failed open;
  - the forced removal race;
  - differently cased, linked and dotted paths;
  - the holder messages.
- `tests/unit/test_recent_projects.py`: order, the limit of 10, one entry per folder, missing folders, round trip, damaged entries and files.
- `tests/ui/test_recent_projects_menu.py`: the menu, the toolbar arrow, a moved project, Clear Menu, and a second window refused.
- `tests/conftest.py` points the application data folder at a temporary folder for the whole test session, so tests never write to the user's real settings or recent list.
- 8 deliberate faults were planted and all were caught (`docs/testing/README.md`).

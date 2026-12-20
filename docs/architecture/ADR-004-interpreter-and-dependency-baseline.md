# ADR-004 — Python interpreter and dependency baseline

- **Status:** Accepted (interpreter; dependencies resolved and tested on macOS arm64 — Windows not tested)
- **Date:** 2026-11-15
- **Owners:** Product owner (OD-2); engineering
- **Related requirements:** PRD v1.1 §4.1, §4.3, §5, §8; audit OD-2

## Context
PRD v1.1 pins Python 3.14.10 (primary) with 3.13.18 as the secondary target and `requires-python = ">=3.13,<3.15"`. The reference Mac has Python 3.14.7 (Homebrew) and 3.13.15 (python.org) and uv 0.12.16.

## Facts checked on 2026-11-15
- python.org lists 3.14.10, 3.13.18 and 3.13.15 (HTTP 200 for each release directory).
- uv 0.12.16 offers managed downloads only up to 3.14.7 and 3.13.15; Homebrew's current uv is 0.13.8 (not installed). The owner was told only that uv offered 3.14.7, which understated what a newer uv or python.org could supply.
- PySide6 6.12.0 declares `requires_python >=3.10,<3.16` and ships a `cp310-abi3` macOS universal2 wheel.
- Every PRD v1.1 §5 pin exists on PyPI with a wheel usable on Python 3.13 / macOS arm64 (metadata only; nothing installed).

## Decision
The owner chose **Python 3.13.15** for P0 (2026-11-15). `.python-version` is `3.13.15`; `requires-python` stays `>=3.13,<3.15`, so 3.14.x remains supported by metadata. This deviates from the PRD primary pin (3.14.10) and is below its secondary target (3.13.18).

Dependency pins are kept exactly as PRD v1.1 §5 in `pyproject.toml`. They are **not verified**: package downloads were not approved, so no environment was resolved, no `uv.lock` exists and nothing was installed. Pydantic is replaced in P0 by a frozen standard-library dataclass for `AppConfig` only because Pydantic is not installed; revisit when dependencies are installed.

## Evidence (after the owner approved downloads, 2026-11-15)
- `uv lock` (uv 0.12.16, Python 3.13.15) resolved 38 packages with no version changes to any PRD pin; `uv lock --check` passes. `uv.lock` SHA-256 `9899bd34aad9bcee8c5f774e42bf31ef8439f1dd22f8f873072b53fd67a47a0d`.
- `uv sync` installed 37 packages (1.8 GiB `.venv`) with no warnings. Full list with declared licences: `THIRD_PARTY_NOTICES.md`.
- Ruff, pytest (45 passed, 1 skipped by design) and a real Qt launch on the Cocoa platform all pass on macOS arm64. Windows: not installed, not tested.
- Pydantic is now installed; `AppConfig` stays a frozen dataclass until request/result schemas need Pydantic (P1/P4).

## Consequences
Tests are `unittest` cases, so they also run without third-party packages; pytest collects them unchanged.

## Dependency change of 2026-12-11 (owner approval after P8)
The `PySide6` meta-package pulled in PySide6-Addons, PySide6-WebEngine (Chromium) and PySide6-PDF, none of which the application uses. The code imports only QtCore, QtGui, QtWidgets and (in tests) QtTest, all in PySide6-Essentials. With the owner's approval:
- **`PySide6==6.12.0` became `PySide6-Essentials==6.12.0`.** Removed: PySide6, PySide6-Addons, PySide6-WebEngine and PySide6-PDF.
- **Polars 2.1.0** (and polars-runtime-32) was removed; nothing used it (audit A-21, ADR-003).
- **pandas 3.1.1 and SciPy 1.18.1** moved to the `dev` group. SciPy is used only for independent cross-checks in tests and validation, and pandas only by `scripts/validation/real_data_survey.py`. The application itself imports neither.
- `uv lock --offline` removed 6 packages and changed no other version. The environment went from 1.8 GB to 756 MB; 31 packages are installed, including the development tools.
- The environment check (`check_qt`) now reads the version from PySide6-Essentials, falling back to PySide6, and has a test for it.
- **Install note:** when an existing environment is changed in place, uninstalling the meta-packages also deletes 29 files that PySide6-Essentials shares with them, including `PySide6/__init__.py`. Running `uv sync --reinstall-package pyside6-essentials --reinstall-package shiboken6` restores them. That was done here, and all 2,905 Essentials files were then present. Fresh installs are not affected.
- Checks after the change: 715 tests passed, 1 skipped by design; Ruff, format and `uv lock --check` pass; the Qt window opened on the real display; the Tauri spike's 19 Rust tests (which start the real Python backend) pass.

## Risks and mitigations
- 3.13.15 lacks later 3.13 maintenance fixes: moving to 3.13.18 or 3.14.10 needs only a uv upgrade or a python.org install, then `uv lock`.
- Pins are unverified: `uv lock` plus the full test suite must pass before they are recorded as Verified.

## Revisit triggers
Any new Qt module that is not in PySide6-Essentials (a dependency decision); owner decision to move to 3.13.18 or 3.14.10; any pin failing to resolve or install.

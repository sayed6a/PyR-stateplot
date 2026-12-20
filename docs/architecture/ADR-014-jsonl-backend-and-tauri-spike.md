# ADR-014 — JSON Lines backend and the Tauri comparison spike

- **Status:** Accepted for the P7 comparison spike only. It does not decide the desktop shell; that is ADR-001, decided in P8.
- **Date:** 2026-12-11
- **Owners:** Engineering
- **Related requirements:** PRD v1.1 §3, §7, §16, §19 (P7); CLAUDE.md §3, §5, §8; ADR-001, ADR-002, ADR-009

## Context
P7 asks for a thin Tauri + React + TypeScript shell that reuses the same Python core and contracts as the Qt shell, with a managed Python sidecar, a versioned JSON Lines protocol, bounded messages, paths and capabilities, and the same benchmarks. Scientific logic must not move into Rust or TypeScript.

## Decision drivers
One scientific core for both shells. No new Python dependency. Least privilege for web content. Measurable start-up and responsiveness. A comparison that is fair to both shells.

## Decision
1. **A new `interfaces` layer** (`src/pyr_stateplot/interfaces/jsonl/`) serves the application services to a process in another language. It may import `application`, `bootstrap`, `domain`, `shared` and pydantic. It may not import `presentation`, `infrastructure`, `sqlite3`, `subprocess` or data engines. The rule is in `tests/unit/test_architecture_boundaries.py`, and ADR-002 lists it.
2. **Protocol v1.0**: one JSON object per line on stdin/stdout. Requests are `{protocol_version, request_id, operation, params}`. Responses are `ok` with a `result`, or an `error` with `code`, `message` and `user_action`. The events are `ready` (sent first) and `progress`. Requests are limited to 64 KiB, responses to 4 MiB and row windows to 512 rows. NaN and Infinity are refused, as are unknown fields, unknown operations and other protocol versions. Twelve operations are allowed: `backend.info`, `project.open/close`, `dataset.list/rows`, `experiment.list`, `analysis.run/list/get`, `graph.from_analysis/from_dataset` and `cancel`. Stray prints go to stderr, so stdout carries only protocol messages.
3. **Concurrency**: there are three single-thread lanes (main, analysis, graphics), so an analysis never delays the data grid. Opening or closing a project is refused while an analysis or graph is running. At most 64 requests can be waiting. When stdin closes, running work is cancelled, the project is closed and the process exits, so neither Python nor R outlives the window.
4. **Large data never travel as JSON arrays.** The grid reads windows of 256 rows by index. Graph pictures are PNG files that the backend writes into a private (0700) temporary folder. Only the file name (a UUID) crosses to the window, and the host reads each picture once, refuses links and deletes it.
5. **Rust host**: one typed Tauri command per operation, and no general "send a request" command. Record IDs must be strict version-4 UUIDs. Project paths come only from the native folder dialog or the `--project ABSOLUTE_PATH` start-up option, never from the web page. The backend starts with a cleared environment plus an allow-list (`HOME`, `PATH`, `TMPDIR`, locale, `R_LIBS_USER`, `PYR_STATEPLOT_*`). There is no automatic restart after a crash: the window shows the reason and a Restart button. Answers that arrive after a timeout, and messages from an older backend, are ignored.
6. **Window permissions**: the capability file lists only the 16 commands and event listen/unlisten. A strict Content Security Policy is set (`default-src 'none'`, scripts only from the app, no `eval`, connections only to Tauri's IPC). The prototype is frozen and the webview is `incognito`. The window has no file-system, shell, HTTP or dialog permission of its own. The host opens the folder dialog itself.
7. **Display helpers are shared** rather than copied. `show_number` and `EFFECT_LABELS` moved to `domain/reporting.py` and `cell_text` to `application/table_window.py`, so both shells show the same digits.
8. **Benchmark code is separate.** The `benchmark` Cargo feature, `tauri.benchmark.conf.json` and `vite --mode benchmark` add measurement commands to a separate build. The ordinary build has none.
9. **Development mode only.** The host starts the checkout's `.venv/bin/python -I -m pyr_stateplot.interfaces.jsonl`. Bundling Python as a sidecar is described in the spike's README but not done.

## Evidence (macOS 26.6.2, Apple silicon, 2026-12-11)
- Python: protocol and backend tests in `tests/unit/test_jsonl_protocol.py` and `tests/integration/test_jsonl_backend.py`. 10 of 10 deliberate faults in the Python protocol code were caught by tests.
- Rust: 19 tests, including start-up, crash, restart, timeout with cancellation, malformed and endless messages, a repeated `ready`, the environment allow-list and the real backend. 9 of 9 deliberate faults in the Rust host are caught, after two tests were added for faults that were missed at first.
- Real window (benchmark build): 15 of 15 forbidden actions refused, including both network attempts, which were blocked by the security policy itself. Killing the app ended the backend within 0.2 s, and no processes were left behind. After a backend crash, Restart brought the project back in 0.67 s.
- Measurements: `docs/testing/P7_SHELL_COMPARISON.md`.

## Consequences
- The core now has two front doors. Any new feature that should reach a non-Qt shell needs a protocol operation, view and tests.
- The protocol is versioned. A change that breaks compatibility needs a new version and both ends updated together.

## Risks and mitigations
- *JSON may not scale to large results:* rows and pictures already avoid it. Arrow IPC can be added for bulk data if a later milestone needs it (ADR-003).
- *A hard-killed host leaves its temporary preview folder behind:* it is small and inside the system's temporary area. A start-up sweep would be needed in a product.
- *If the backend itself is SIGKILLed, a running R process may continue until its own timeout:* R runs under `REngine`'s timeout (ADR-009).
- *Two shells can open one project at the same time:* there is no cross-process project lock (shared with the Qt shell, ADR-006). *(Closed 2026-12-12 by ADR-016: both shells open projects through `ProjectService`, which takes the lock.)*

## Revisit triggers
The P8 shell decision. If Qt is chosen, the `interfaces` layer can stay as a headless automation interface or be removed. If Tauri is chosen, packaging, signing, UI test automation on macOS and the remaining features need their own milestones.

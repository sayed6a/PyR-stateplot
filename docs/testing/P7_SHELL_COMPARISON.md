# P7 — Qt shell and Tauri spike compared

- **Date:** 2026-12-11
- **Platform tested:** macOS 26.6.2, Apple silicon (10 cores, 16 GiB), one machine. **Windows and Linux: not tested.**
- **Raw results:** `docs/testing/benchmarks/P7_shell_benchmark_2026-12-11.{md,json}`, from `scripts/benchmark_p7_shells.py`
- **Purpose:** evidence for the P8 decision (ADR-001). **This document does not choose a shell.**

## 1. What was compared

| | Qt shell (candidate A) | Tauri spike (candidate B) |
|---|---|---|
| Window | PySide6 6.12.0, in the Python process | Tauri 2.13.0 (Rust) with the system WebKit (WKWebView), React 19, TypeScript |
| Python core | same process, calls services directly | separate process, JSON Lines protocol v1.0 (ADR-014) |
| Same in both | Python 3.13.15, the application services, R 4.5.2 engine, Matplotlib renderer, project format, generated projects, reference data |
| Scope measured | the shared workflow only: start, open project, data preview, reference one-way ANOVA, result graph, data graph | the same |

The Qt shell also has import, design, figures, export and archives (P1–P6). The spike has none of those, so code size and features are not like for like (section 4).

**Same answers.** Both windows showed the same reference result: F = 61, df 2 and 15, p = 6.241e-08. Both use the same graph code, and their previews were compared by eye.

## 2. Conditions, and what they mean for the numbers

- **On battery with macOS Low Power Mode on.** Changing this is a system setting, so it was left alone. Low Power Mode slows the processor for both shells and **caps WebKit at about 30 frames per second**. Every Tauri figure that waits for a frame therefore has a floor of about 33 ms. The figures are worth repeating on mains power with Low Power Mode off.
- Every measurement starts a fresh process, timed from launch by the same clock, with the two shells taking turns for start-up. Each shell was started 10 times plus one first start reported separately. The ANOVA ran 3 processes × 5 times. Files were already in the disk cache, so these are not cold starts after a reboot.
- **The two shells are timed differently.** Qt figures stop when the widget has repainted. Tauri "laid out" figures stop when the new content is in the page and laid out. "Frame" figures stop at the next display refresh. WebKit timers have 1 ms resolution.
- **Memory** is the macOS "physical footprint" (as in Activity Monitor) summed over the shell's processes: for Tauri that is the host, Python and the WebKit processes, found by comparing the process list before and after. It varied between the three complete runs made today (Tauri's WebKit GPU process alone measured 22–68 MiB), so the ranges below come from all three.
- Benchmark fairness fixes made before the final run: the Qt child no longer loads a helper module the real app doesn't, and it starts the R check before showing the window, as the real app does. Covered windows are detected and the run repeated: macOS stops drawing WebKit windows that are covered, which explained one unexplained stall in an early trial.

## 3. Measured results (final run; ranges across the three runs in brackets)

| Measure | Qt | Tauri |
|---|---|---|
| Launch → window shown, median of 10 (first start) | 1.33 s (1.60) [1.28–1.34] | 0.50 s (0.57) [0.46–0.53] |
| Launch → R version shown | 1.39 s | 0.89 s |
| Launch → reference project shown, median of 3 | 1.35 s | 0.73 s |
| Reference ANOVA, click → result drawn, p50 / p95 (n 15) | 494 / 678 ms | 462 / 567 ms |
| Longest window pause during the ANOVA, p50 / max | 47 / 81 ms | 31 / 33 ms ¹ |
| Result graph (mean ± CI), p50 | 119 ms | 134 ms |
| Memory after the ANOVA | 251 MiB [249–251] | 215 MiB [215–259] |
| 100,000 rows: launch → first rows | 1.42 s | 0.80 s |
| 100,000 rows: jump to a random row, p50 / p95 | 10.1 / 13.8 ms (repainted) | 46 / 49 ms laid out; 72 / 74 ms to the frame ² |
| 100,000 rows: scrolling | 9.5 ms per step repainted (p95 13) | one frame every 33 ms (30 fps cap); 0 of 300 frames showed rows still loading |
| 100,000 rows: data graph (strip) | 393 ms | 412 ms |
| 100,000 rows: memory | 294 MiB [292–295] | 304 MiB [304–364] |
| 1,000,000 rows: launch → first rows | 1.45 s | 0.94 s |
| 1,000,000 rows: jump, p50 / p95 | 11.7 / 14.7 ms | 48 / 51 ms laid out; 71 / 73 ms to the frame |
| 1,000,000 rows: data graph (strip) ³ | 3.67 s | 3.58 s |
| 1,000,000 rows: memory | 455 MiB [455–466] | 494 MiB [460–494] |
| Fetching 256 rows across the process boundary, p50 / p95 | not applicable (same process) | 1 / 2 ms (100k), 3 / 4 ms (1M) |
| Window killed: Python backend gone after | not applicable (one process) | 0.18 s; 0 processes left |
| Backend crash: message, then Restart → project back | not applicable | "The analysis engine stopped: it ended unexpectedly." + Restart; 0.67 s; R version shown again |
| Forbidden actions from the web page (15) | not applicable | 15 refused ⁴ |

¹ Tauri's pause figure barely changes (31–34 ms) and is close to the 33 ms frame interval. It is probably a timer or refresh floor under Low Power Mode, not a true pause. This has not been verified.
² The Tauri jump includes waiting for the scroll event (delivered with the next frame), fetching 256 rows (1–3 ms), React and layout. The Qt figure is one repaint with the rows already in memory. These are different measurements: they show what a user would see, not raw toolkit speed.
³ Over the P5 target of 2 s, which is set for 100,000 points. Both shells spend this time in the same Matplotlib code.
⁴ Folder dialog, message dialog, file read, shell, closing the window, sending events, an unknown command, a path given as an ID, too many rows, a negative row, a path given as a picture name, opening a path directly, a web address, a local network address, and `eval`. Both network attempts were blocked by the security policy itself (`connect-src`), not just by an unreachable address.

**Reading the numbers (measured facts only).**
- Tauri shows its window about 0.8 s sooner. The Qt shell imports Matplotlib, pyarrow and openpyxl (about 0.7–0.85 s of its 1.33 s) before it shows its window. The Tauri window appears while the separate Python process imports the same modules. Whether lazy imports or a splash screen would close the Qt gap was **not tested**.
- Analysis time is similar: R dominates. The Qt GUI thread paused for up to 81 ms during an analysis. That is above the 50 ms target for some runs, but the result was still shown correctly. Tauri's window never paused for long because the work runs in another process.
- Moving around large tables is faster in Qt: about 10–15 ms against 46–51 ms before the frame. Both stay well under 100 ms, and Tauri showed no blank rows while scrolling.
- Memory is similar overall: within about 40 MiB either way across runs. Tauri's is spread over 5 processes.

## 4. Developer complexity (measured where possible)

| | Qt shell | Tauri spike |
|---|---|---|
| Languages a developer needs | Python | Python, Rust, TypeScript/React, CSS, JSON config |
| Code for the shared workflow | in the Qt presentation layer (4,692 lines in total, but that covers all of P1–P6) | Python interface 765, Rust 924 (+304 lines of tests), TypeScript/TSX 786, CSS 220, config about 190; benchmark-only code 352 |
| Contracts | direct calls with typed Python objects | protocol models in pydantic, kept in step by hand with Rust commands and TypeScript types (nothing generated) |
| Extra tools | none beyond uv | Rust 1.100.1 (451 MB), Cargo crates (183 MB), npm cache (196 MB), node_modules (92 MB), build folder (955 MB) |
| Extra dependencies | PySide6 (one wheel set, 1.2 GB installed in `.venv`) | 83 npm packages; 223 crates on macOS (411 in Cargo.lock for all platforms) |
| Build | none (interpreted) | about 76 s for the first release build, 43–46 s later |
| Tests | pytest + pytest-qt, in one language | pytest + node:test + cargo test; window behaviour only through the benchmark build |
| UI test automation on macOS | pytest-qt drives widgets directly (used since P1) | Tauri's official WebDriver (`tauri-driver`) **does not support macOS**: Apple provides no WebDriver for WKWebView. macOS needs a WebDriver server built into the app (WebdriverIO's Tauri service or third-party plugins) or CrabNebula's paid fork. ([Tauri: WebDriver](https://v2.tauri.app/develop/tests/webdriver/)) Not tried; the spike used its own benchmark hooks instead. |
| Faults caught by tests (deliberate) | (P5/P6 records) | Python protocol 10 of 10; Rust host 9 of 9 after adding two missing tests (section 6) |

What took effort in the spike (an observation, not a measurement): the process lifecycle (ready, crash, restart, stale answers, timeouts), keeping three copies of the contract in step, passing pictures without giving the page file access, the security configuration, and macOS WebKit behaviour (covered windows stop drawing; Low Power Mode frame cap).

## 5. Packaging observations

Neither shell has been packaged for distribution. P7 only describes packaging; no packaging tool was downloaded.

- **Tauri:** the ordinary `.app` is **8.4 MiB** because it uses the system WebKit and does **not** contain Python. It starts the checkout's `.venv/bin/python`. A distributable app needs a bundled Python "sidecar" with the core and its scientific libraries (for example PyInstaller or python-build-standalone). That is untested, and its size is unknown.
- **Qt:** a distributable app would bundle Python, the same libraries and PySide6/Qt. The installed PySide6 in `.venv` is 1.2 GB, which includes development tools and modules the app doesn't use. A trimmed bundle was not built.
- **Both:** apps launched from Finder get a minimal `PATH`, so `Rscript` must be configured (`PYR_STATEPLOT_RSCRIPT` or a setting). Both need code signing and notarisation, including every native library inside, and both are untested.
- **Licences:** PySide6 is LGPLv3 (obligations recorded in `THIRD_PARTY_NOTICES.md`). Tauri's crates and npm packages are MIT, Apache-2.0, BSD, ISC or similar, with five MPL-2.0 crates (cssparser, cssparser-macros, dtoa-short, option-ext, selectors) and the MPL-2.0 npm build tool lightningcss. No GPL. Which of these crates end up inside the shipped binary was not checked.

## 6. Robustness checks

- Python: 713 tests passed, 1 skipped by design. Coverage 91%. Ruff and format checks pass.
- Rust: 19 tests (18 before the additions below); TypeScript type check; 7 Node tests of the grid's block loading.
- Deliberate faults (each fault was put in, the tests run, then the file restored): Python protocol and server 10 of 10 caught (size limits, NaN, non-objects, row limit, unknown fields, protocol version, duplicate IDs, opening while busy, too many requests). Rust host: 7 of 9 caught at first (picture names, links, request size, ID format, protocol version, response size, environment allow-list). The two misses were "a successful response whose result is not an object" and "a repeated `ready` message is acted on again". Tests were added for both (`protocol.rs`, `backend.rs` in `apps/desktop_tauri_spike/src-tauri/src/`), and both faults are now caught: 9 of 9.
- The ordinary build contains no benchmark commands or permissions (checked in the binary). The build script now removes the permission files Tauri had kept from a benchmark build. The ordinary app was started with the reference project, and stopping it stopped its backend.
- Not run: `rustfmt` and `clippy`, which are not in the downloaded minimal Rust toolchain.

## 7. UX limitations of the spike as built

- Only the shared workflow: no import, design, figure layout, export or archives.
- The data grid has no cell selection, copying or keyboard movement between cells. A block that fails to load stays "…" until scrolled. Above about 1.25 million rows the scroll bar becomes proportional (a browser height limit) rather than exact.
- Errors such as an outdated project format or a failed integrity check are shown only as text. There are no recovery dialogs like the Qt shell's.
- Running an analysis gives the window no live progress beyond the stage label (no measurable fraction for one ANOVA).
- WebKit stops drawing a covered window, and Low Power Mode halves its frame rate. Both are system behaviours a user will notice in scrolling, not bugs.
- Accessibility (VoiceOver, keyboard-only use) was not assessed for either shell.
- macOS may keep a small cache or state entry for the app in the home Library folder even with `incognito`. Not inspected, because that is outside the project folder.

## 8. Evidence gaps

1. Windows and Linux: **not tested** for either shell (macOS-only gate approved for P7).
2. Packaging, signing and notarisation: not tried for either shell. Bundle sizes are unknown.
3. Only one machine, on battery with Low Power Mode on. Results are warm-cache.
4. The Qt start-up gap might shrink with lazy imports; not tested.
5. Screen-reader and keyboard accessibility: not assessed.
6. UI test automation for Tauri on macOS: not tried (see section 4).
7. Long sessions (hours), memory growth and sleep or wake: not measured.
8. Developer-effort figures are counts of lines and tools, not hours. The spike was written after the Qt shell, with the core already in place.

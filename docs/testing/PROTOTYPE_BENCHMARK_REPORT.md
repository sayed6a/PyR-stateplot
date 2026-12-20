# Prototype benchmark report (P0–P7)

- **Date:** 2026-12-11
- **Purpose:** the measured evidence behind the P8 shell decision (ADR-001), set against the PRD v1.1 §18 benchmark matrix and §18.1 targets.
- **Machine:** Apple M4 Mac, 10 cores, 16 GiB, macOS 26.6.2, Python 3.13.15, R 4.5.2. It matches the PRD v1.0 §22.1 reference machine.
- **Not tested anywhere:** Windows (no Windows host or CI) and Linux. Every Windows cell below is **unknown**.
- **Rule:** a value appears only if it was measured and recorded. Anything else says *unknown* or *not built*. No value is estimated to fill a gap; the one derived figure (§3) is labelled as such.

## 1. Sources

| Record | What it measured | Conditions |
|---|---|---|
| `benchmarks/P2_dataset_benchmark_2026-11-15.md` | Import, storage, reopen, grid access at 100k and 1M rows (Qt grid painted offscreen) | single runs, fresh process each, mains or battery not recorded |
| `benchmarks/P5_graph_benchmark_2026-12-11.md` | Graph preview and export with 100k points; 20-object figure drag and resize (Qt painted offscreen) | single runs, fresh process each |
| `benchmarks/P7_shell_benchmark_2026-12-11.md`, `P7_SHELL_COMPARISON.md` | Both shells in real windows: start-up, project open, ANOVA, grid, graph, memory; Tauri lifecycle and permissions | on battery, **Low Power Mode on**; start-up ×10 per shell, ANOVA 3 processes × 5 runs; three complete runs, the last recorded |
| `docs/testing/README.md` | Test runs, deliberate-fault checks, real-display checks for P0–P7 | — |

## 2. PRD v1.1 §18 matrix

A = PySide6/Qt shell, B = Tauri spike. Times are medians unless marked p95.

| Benchmark (§18) | Workload | A — Qt | B — Tauri | Target (§18.1) | Status |
|---|---|---|---|---|---|
| Start-up | launch, no project | window 1.33 s (first start 1.60 s); R version shown 1.39 s | window 0.50 s (first 0.57 s); R version shown 0.89 s | < 5 s | Both meet. Warm disk cache, not a cold boot |
| Project open | reference project | launch → project shown 1.35 s; reopen with checksum check 6 ms (P2) | launch → project shown 0.73 s | — | Both measured |
| Spreadsheet | 100,000 rows | random jump p95 13.8 ms (real window), 9.1 ms (P2, offscreen); scroll step p95 13 ms; memory 294 MiB | jump p95 49 ms laid out, 74 ms to the frame; scroll at 30 fps with 0 blank frames; memory 304 MiB (range 304–364) | p95 < 100 ms; virtualised | Both meet. **Filtering not built in either** (read-only grid) |
| Large dataset | 1,000,000 rows | import 0.62 s, peak 432 MiB (P2, core); jump p95 14.7 ms; memory 455 MiB | same core import (not run through B); jump p95 51 / 73 ms; memory 494 MiB (460–494) | no needless full copies; peak memory measured | Both meet. Import holds the whole table in memory (ADR-003) |
| R execution | reference ANOVA | 494 ms (p95 678); longest window pause up to 81 ms | 462 ms (p95 567); longest pause 31–33 ms | UI must not freeze | Both meet; same R engine |
| Graph render | 100,000 points | strip 0.25 s, box 0.30 s (P5, offscreen); strip 0.39 s in a real window (P7) | strip 0.41 s | < 2 s | Both meet. 1M points: 3.7 s (A) and 3.6 s (B); same Matplotlib code |
| Figure editing | 20 objects incl. 4 graphs/images | drag frame p95 2.1 ms, resize 2.6 ms (P5, offscreen) | **not built** | p95 < 100 ms | A meets; B unknown |
| Export | two-panel PDF/PNG | graph exports: PDF 1.26 s, PNG 0.30 s for 100k points; figure exports checked for type, page size and by macOS's reader, but **not timed** | not built in the window; would call the same core | — | Export is shell-independent (Matplotlib in the core) |
| Save/reopen | reference project | reopen with checksums 6 ms (100k: 6 ms, 1M: 42 ms); archive export/import of a 253-file project 2.5 s / 0.6 s (P6) | reopen after a backend restart 0.67 s, including starting Python | — | Measured in the core; B adds process start |
| Installer | clean machine | **unknown** (not built) | **unknown** (not built). The app without Python is 8.4 MiB | — | Gap for both |

## 3. Other measured facts relevant to the decision

| Fact | A — Qt | B — Tauri |
|---|---|---|
| Identical scientific output | F = 61, df 2 and 15, p = 6.241e-08 | the same |
| Processes at run time | 1 (+ R while analysing) | 5: host, Python, three WebKit processes (+ R) |
| Where the start-up time goes (A) | Imports of the data and plotting libraries take 0.7–0.85 s before the window is shown (`-X importtime` and a stepwise timing). A window shown before those imports would appear after roughly 0.5–0.6 s. **That figure is derived from the measured steps; it was not measured with such a change.** | Python imports happen in the separate process while the window appears |
| Install size of the shell toolkit | PySide6 as installed at the time: 1.2 GB (since 2026-12-11 only PySide6-Essentials is installed, ADR-004). The modules the app uses (QtCore, QtGui, QtWidgets) are all in PySide6-Essentials (340 MiB installed). Add-ons, WebEngine and PDF (909 MiB) are unused. The three Qt libraries themselves total 43 MiB. **A trimmed app bundle was not built.** | 8.4 MiB app; WebKit is part of macOS. The Python runtime and core would come on top (not built) |
| Process lifecycle | not applicable | window killed: backend gone in 0.18 s, nothing left; crash: message and Restart, project back in 0.67 s |
| Permission boundary | no web content; everything runs with the user's rights in one process | 15 of 15 forbidden actions refused; the Python backend still runs with the user's rights |
| Deliberate faults caught by tests | P5 17/17 (2 after adding tests), P6 38 of 42 caught, the other 4 blocked by a second safeguard | P7 19/19 (2 after adding tests) |

## 4. Conditions that limit these numbers

- One machine. Warm disk cache. P7 ran on battery with Low Power Mode on, which slows the processor for both shells and caps WebKit at about 30 frames per second; P2 and P5 did not record the power state.
- P2 and P5 painted Qt offscreen; P7 used real windows. Offscreen and real-window grid jumps agree within about 5 ms (9.1 against 13.8 ms p95 at 100k).
- Qt and Tauri frame timings are not the same measurement (`P7_SHELL_COMPARISON.md` §2).
- The Tauri spike covers only the shared workflow. Import, design, figures, export and archives were built only in Qt (PRD conflict C-2).

## 5. Gaps that only new work can close

1. Windows behaviour and performance of either shell.
2. A packaged, signed installer for either shell: size, steps, first launch on a clean machine.
3. A figure editor in Tauri (only relevant if Tauri remains a candidate).
4. Cold start after a reboot; long sessions; sleep and wake.
5. Accessibility (screen reader, keyboard-only) for either shell.
6. A repeat of P7 on mains power with Low Power Mode off.

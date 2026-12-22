# ADR-001 — Desktop shell (PySide6 versus Tauri)

- **Status:** **Accepted with conditions.** The product owner approved PySide6/Qt Widgets with the three conditions below on 2026-12-11. The decision is frozen for release only when all three conditions have passed; until then the revisit triggers apply.
- **Date:** 2026-11-15 (opened); 2026-12-11 (P8 evaluation)
- **Owners:** Product owner (decision); engineering (evaluation)
- **Related requirements:** PRD v1.0 §3, §3.1, §16, §17.3, §22, §23; PRD v1.1 §3, §5.4, §16, §18, §19 (P7, P8); `prompts/P8`; audit C-2, A-26

## Context
PRD v1.1 tests two desktop shells over one Python scientific core:
- **A:** PySide6/Qt 6 in the same process as the core.
- **B:** Tauri 2 + React + TypeScript, with the core in a Python sidecar process.

Qt was built through P1–P6 with the full prototype workflow. P7 built a thin Tauri spike over the same core (ADR-014) and measured both in real windows on macOS. The product must ship on macOS **and Windows** (PRD v1.0 §3).

## Decision drivers
- Scientific integrity and one shared core (CLAUDE.md §4, §5).
- Spreadsheet and figure editing, both confirmed product features (PRD v1.0 §3).
- Packaging for macOS and Windows.
- Maintainability by a small team.
- Security of the user's data and files.
- Licence obligations of the distribution model. Since 2026-12-11 the product is open source under GPL-3.0-or-later (ADR-015).

## Options considered
- **A. PySide6/Qt Widgets.** The core is called in-process through application services. Work runs on Qt thread-pool workers; R runs in its own process.
- **B. Tauri 2 + React/TypeScript.** A Rust host and the system web view. The core runs as a sidecar behind JSON Lines protocol v1.0.
- **C. Electron.** Not prototyped (PRD v1.0 §16.3: only if a specific Chromium need arises; none has).

## Weighting (a change from the PRD, explained)
PRD v1.1 §3.4 lists the criteria but gives **no weights** (audit A-26), although `prompts/P8` asks for an evaluation "against the weights". So that no score is invented, each criterion gets a **verdict from evidence**, and the criteria are grouped into **proposed priority tiers** for the owner to confirm or change:

| Tier (proposed) | Criteria | Why |
|---|---|---|
| Critical | Scientific integration; graph rendering and export fidelity; figure composition; packaging on macOS and Windows | The product's purpose (PRD v1.0 §1) and its confirmed platforms and features (§3) |
| High | Spreadsheet; R process management; maintainability; security; licences | Core workflow and a small team; licences become critical if the owner picks a closed commercial model |
| Medium | Start-up and memory | Both shells are far inside the targets (start-up under 5 s) |

Verdicts: **A** or **B** means that candidate has a measured or demonstrated advantage. **Equal** means no material difference was measured. **Unknown** means it was not measured and is not scored.

## Evaluation
Values come from `docs/testing/P7_SHELL_COMPARISON.md` and `docs/testing/PROTOTYPE_BENCHMARK_REPORT.md`.

| # | Criterion | Tier | A — PySide6 | B — Tauri | Verdict |
|---|---|---|---|---|---|
| 1 | Scientific integration | Critical | Calls the services directly; nothing to keep in step | Same results (F = 61, p = 6.241e-08). Every feature needs a protocol operation, a Rust command and TypeScript types (765 + 924 + 786 lines for 12 operations) | **A** (same correctness, less integration code) |
| 2 | Spreadsheet usability and performance | High | Jump p95 14 ms (1M rows); Qt selection and keyboard built in | Jump p95 51 ms laid out, 73 ms to the frame; no blank frames; no selection or keyboard movement built | **A** (both under 100 ms) |
| 3 | Figure composition | Critical | Built in P5: drag p95 2.1 ms, resize 2.6 ms for 20 objects; positions in mm in the domain | **Not built** | **A demonstrated; B unknown** |
| 4 | Start-up and memory | Medium | Window 1.33 s; memory 249–251 MiB after the ANOVA | Window 0.50 s; memory 215–259 MiB | **B** for start-up (both under 5 s); memory **Equal** |
| 5 | R process management | High | Same `REngine`; longest window pause 81 ms during a run | Same `REngine`; pause 31–33 ms; an extra process layer with tested crash and restart | **Equal** (B's window is better isolated; A has fewer moving parts) |
| 6 | Graph rendering and export fidelity | Critical | Matplotlib in the core makes previews and every export | The same core and preview code; export not wired into the window | **Equal** (shell-independent) |
| 7 | Packaging on macOS and Windows | Critical | Not built: needs Python, the libraries and Qt bundled and signed | Not built: needs Python and the libraries as a sidecar, plus the Rust app, signed. On Windows the web view is Microsoft WebView2, not WebKit ([Tauri prerequisites](https://v2.tauri.app/start/prerequisites/)), so the window would run on two different engines | **Unknown for both** |
| 8 | Maintainability and complexity | High | One language; pytest-qt drives the real widgets | Five languages and file types; three copies of the contract; the official WebDriver tool doesn't support macOS ([Tauri WebDriver](https://v2.tauri.app/develop/tests/webdriver/)); 1.9 GB of extra tools | **A** |
| 9 | Security and permission boundaries | High | No web content or script engine. The core has the user's rights, as in B | Web content tightly limited (15 of 15 forbidden actions refused); the sidecar still has the user's rights | **Equal**: different attack surfaces, no measured difference in what reaches user data |
| 10 | Licences and third-party obligations | High | Qt/PySide6 is LGPLv3 (or GPL, or commercial): dynamic linking, notices, Qt source availability and a way for users to replace the Qt libraries; commercial terms if needed (PRD v1.1 §5.4) | MIT/Apache-2.0 for most packages; five MPL-2.0 crates (file-level source obligation); system web view | **B on declared licences**; neither has had a legal review |

**Tally by tier.** A is ahead on four criteria (two critical, two high), B on two (one high, one medium). Three are equal and one is unknown.

**Sensitivity.**
- With all criteria weighted equally, A still leads 4 to 2.
- Treating figure composition as unknown (because B never had one) still leaves A ahead, 3 to 2.
- The result reverses only if **packaging** turns out to work for B but not for A, on either platform. Licences were the other possible reason; since the owner chose GPL-3.0-or-later (ADR-015), LGPL Qt fits the licence and that reason no longer applies.

## Decision (approved by the product owner on 2026-12-11)
**PySide6/Qt Widgets (candidate A) is the production desktop shell, on three conditions to be met at the start of MVP work, before any release scope depends on them:**

1. **Windows run:** the existing Qt prototype runs on Windows 11 x86-64, its test suite passes, and its benchmarks are recorded (OD-5 has been macOS-only so far).
2. **Packaging prototype:** a signed and notarised macOS app and a Windows installer of the Qt prototype, with installer size, install steps and first launch on a clean machine recorded (PRD v1.1 §18, "Installer"). This includes how R is found or provided.
3. **Licence review:** a review of Qt LGPLv3 obligations (PRD v1.1 §5.4) before any build is shared. Since the owner chose GPL-3.0-or-later (ADR-015, 2026-12-11), this is a compliance checklist for each release rather than a question of which distribution model Qt permits:
   - Qt is linked dynamically and can be replaced by the user.
   - Qt's licence texts and notices are included.
   - Qt's source, or a written offer of it, is provided for bundled Qt libraries.
   - The terms of any app store used allow all of this.

Reasoning, in the PRD's own terms (v1.1 §3.4): *"If Candidate B does not demonstrate a measurable user-experience or maintainability advantage, prefer the simpler Python-first architecture."*
- B's measured advantages are a faster first window (0.8 s, with both far under the 5 s target, and mostly due to the Qt shell's eager imports) and a smoother window during analyses (both under 100 ms).
- A is measurably simpler to maintain and integrate, and it already delivers the figure editor without workarounds (the PRD's condition for keeping Tauri as "a serious alternative" is not met).
- This is not chosen because Qt is further along. Rows 1, 2 and 8 are measured on the shared workflow, which both shells implement.

**Is more prototype work needed before this decision is defensible?**
- For the choice between the two shells on macOS: **no**. The evidence is measured, and the remaining unknowns (Windows, packaging, legal) affect both candidates. B adds a second binary and web engine on top of the same Python packaging problem.
- For **freezing** the decision (status Accepted for release): **yes**. Conditions 1–3 above must pass. If any fails, see the revisit triggers.

## What stays independent of the shell
- `domain`, `application`, `infrastructure`, `shared` and `bootstrap` must not import any UI toolkit. This is enforced by `tests/unit/test_architecture_boundaries.py` (ADR-002).
- These stay unchanged whichever shell is used:
  - storage (SQLite metadata, Parquet data, preserved originals with checksums; ADR-003, ADR-006, ADR-007);
  - the R engine and its protocol (ADR-009);
  - graph specifications and the Matplotlib renderer for previews and exports (ADR-010);
  - the figure model in millimetres (ADR-010);
  - archives and recovery (ADR-013).
- Only `presentation/qt` (views, dialogs, `QGraphicsScene` editing and background workers) is Qt-specific. Moving to another shell would rewrite only that layer.
- The `interfaces/jsonl` layer (ADR-014) stays as a tested, headless way into the core. It is not extended unless a need appears (automation, or a plugin process API). The Tauri spike stays in the repository as P7 evidence and is not built or maintained further.

## Consequences
- MVP work continues in Python and Qt Widgets. Long work stays off the GUI thread.
- Follow-up engineering items (each needs its own approval where it changes dependencies):
  - Show the window before the data libraries are imported, to cut start-up (about 0.8 s, derived and unmeasured).
  - Depend on `PySide6-Essentials` instead of the `PySide6` meta-package. **Done 2026-12-11** with the owner's approval (ADR-004).
  - Choose a packaging tool (for example pyside6-deploy, Nuitka or PyInstaller) in the packaging prototype. **Started 2026-12-11:** PyInstaller 6.22.3 builds a working macOS app (see Condition progress).
- PRD v1.0 §3.1, §16.2 and §23 now carry dated notes pointing to this ADR (2026-12-11). Their original text is kept.
- The approval covers the recommendation and its conditions. The priority tiers were not commented on separately and stay as proposed.
- Not yet decided: the first MVP release scope, how the conditions are carried out, and the dependency proposals (`docs/PROJECT_STATE.md`).

## Condition progress
| Condition | State (2026-12-11) | Evidence |
|---|---|---|
| 1. Windows run | **Partly met 2026-12-22:** the whole test suite passes on Windows (GitHub Actions run 51059074473, commit `5586876`: 1886 passed, 30 skipped because they need POSIX scripts, signals or links), after four runs that found and fixed real faults. Not yet shown: Windows 11 itself (the machine runs Windows Server 2025, build 26100, the same core as Windows 11 24H2), the window on a real display, and the benchmarks on Windows | `.github/workflows/ci.yml`; `docs/testing/README.md` |
| 2. Packaging prototype | **Partial, macOS only.** PyInstaller builds a working app: it starts through LaunchServices, and a frozen build reproduces the reference ANOVA and all four export formats. Not signed with a Developer ID, not notarised, no clean machine, no Windows installer. R is now found from a Finder-like environment and the lock files are bundled (2026-12-12, ADR-009 amendment) | `docs/testing/PACKAGING_PROTOTYPE_MACOS.md` |
| 3. Qt licence checklist | **Prepared 2026-12-20, not passed:** dynamic linking, replaceable Qt, notice, licence text and the licences of the code inside Qt are met on macOS; our copy of the Qt sources is kept for the release; open: publishing the program's source with the build, and the Windows build | `docs/release/LICENCE_CHECKLIST.md` |

Nothing found so far makes packaging work for candidate B but not for A, which is the condition under which the sensitivity analysis says the result would reverse. The problems found (Matplotlib cache, by-name Matplotlib imports, how R is found) are in the shared Python core and would affect B in the same way.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| LGPL obligations are missed in a release | Condition 3 checklist (ADR-015); dynamic linking only; no changes to Qt itself |
| Qt on Windows behaves differently (fonts, high-DPI, paths) | Condition 1; Windows CI before MVP features build up |
| Python packaging is heavy or fragile | Condition 2; Essentials-only; leave unused optional libraries out of the base install (Polars, ADR-003) |
| GUI-thread pauses grow as features grow (81 ms already in one run) | Keep work on worker threads; P7's pause measurement becomes a regression test |
| A future need for web-based visualisation (for example interactive Plotly) | Qt WebEngine or an exported HTML viewer are options; the core stays shell-independent, so a later shell change rewrites only `presentation` |

## Revisit triggers
- Any of conditions 1–3 fails.
- The project's licence changes away from GPL-3.0-or-later (ADR-015).
- A required interface (for example the advanced figure composer or interactive graphs) cannot be built in Qt Widgets without extensive workarounds (PRD v1.1 §3.4).
- Measured responsiveness falls below the §18.1 targets because of Qt itself rather than our code.

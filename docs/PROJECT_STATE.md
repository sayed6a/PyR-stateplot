# Project State

- **Current milestone:** M9 — Stabilisation, started 2026-12-19. Exit gate: "Release candidate". Planned slices:

  | Slice | Content | State |
  |---|---|---|
  | 1 | Packaged application rebuilt and checked; the failure scenarios of PRD §19.3 | **Done on macOS** |
  | 2 | Security review (PRD §18): files and archives, R process, logs, offline use, credentials, permissions, dependencies | **Done on macOS** |
  | 3 | Keyboard use and focus (§17.4); texts of the window kept apart from the code (§17.5) | **Done on macOS** |
  | 4 | User guide, release notes, `CITATION.cff`, Qt licence checklist, third-party notices; README for users | **Done on macOS;** publishing the source with a build is open |
  | 5 | §20 scenario and packages on both platforms; signed installers; release candidate | **Started 2026-12-21:** public repository and automatic tests on Windows; still needs the owner for the Apple Developer account, Windows signing, the application identifier and the icon |

  **Slice 1:**
  - the recipe for the packaged application held only one of the seven R scripts, although this page said otherwise since M5; fixed, and the recipe now finds its files itself (`docs/testing/PACKAGING_PROTOTYPE_MACOS.md`);
  - the rebuilt application starts, finds R, and holds the same files as the repository; the frozen smoke test now covers every R script, figures, reports and archives, and stores the same numbers as the checkout;
  - all 15 failure scenarios of PRD §19.3 are mapped to tests or marked as not applicable (`docs/testing/FAILURE_SCENARIOS.md`); running out of memory had no handling and now has.

  **Checks passed on macOS:** full suite 1778 passed, 1 skipped by design, 94% branch coverage; one assertion was added afterwards and its file rerun. All 16 planted faults caught, one of them only after that. Frozen smoke test: 59 of 59 checks.

  **Slice 2** (`docs/testing/SECURITY_REVIEW.md`; by the development assistant, not an independent audit):
  - ten problems found and fixed; the most serious were a project folder with planted database rules that was opened without a check, and names that were read as HTML and could make the window load a file;
  - Excel files and images that unpack to an extreme size are refused; the log no longer holds data values, names or messages; R gets no access tokens from the environment at the start-up check;
  - the PRD §20 scenario passes with the network blocked by macOS; no known vulnerability in the 40 locked packages (OSV, 2026-12-19);
  - remaining limits: R is not a sandbox, an archive cannot prove its origin, and the effects on Windows were not tried.

  **Checks passed on macOS:** full suite 1808 passed, 1 skipped by design, 94% branch coverage. All 35 planted faults caught. Both packages rebuilt from the same source: 20 of 20 files match, frozen smoke test 59 of 59 checks. The window of the rebuilt application was not opened.

  **Slice 3** (ADR-028):
  - Tab reaches every control in every view and dialog, a ring shows where the keyboard is, and every command has a way without a mouse;
  - problems found and fixed: Tab was trapped in the first table of every main view, macOS skipped buttons and lists of choices, seven dialogs opened at a button or at their last field, about 20 controls had no name, and some menu letters were used twice;
  - all 967 texts of the window are in a catalogue for translators; messages of the scientific core and everything stored stay in English; no translation is included;
  - remaining limits: tested without a visible window only, no screen-reader audit, interface scaling not examined.

  **Checks passed on macOS:** full suite 1834 passed, 1 skipped by design, 94% branch coverage. All 45 planted faults caught; a first round had missed six real ones, which showed gaps in the tests and led to the seven dialogs above. Both packages rebuilt from the same source: 21 of 21 files match, frozen smoke test 59 of 59 checks. The window of the rebuilt application was not opened.

  **Slice 4:**
  - Help › User Guide and Help › Third-party Notices, both readable without a network; README for users, `CITATION.cff`, draft release notes (`docs/release/RELEASE_NOTES.md`);
  - the packaged application lacked the licence texts of most of its parts; the recipe now collects them and stops if one is missing;
  - the licence checklist is prepared but **not passed** (`docs/release/LICENCE_CHECKLIST.md`; not legal advice). Open: publishing the program's source with the build, nothing else. The licence texts of OpenSSL, ncurses, the software named on Python's licence page, and HACL\*, BLAKE2 and SQLite were added on 2026-12-20;
  - the Qt 6.12.0 and Qt for Python 6.12.0 sources were downloaded with the owner's approval into `third_party_sources/` (not in git; SHA-256 checked). The licences of 55 pieces of code inside Qt were collected from them and are in the package;
  - **a fault of slice 3 found and fixed:** building a window failed now and then (3 of 20 test runs). The checks reported for slice 3 had not shown it (ADR-028, correction);
  - the owner read the guide (2026-12-20). The development assistant then compared each statement with the program and corrected eight: Excel means .xlsx only, import messages show the first bad values, missing values, graphs after rank tests, legends of dataset graphs, where report warnings are printed, undo, and a quoted message;
  - remaining limits: the guide has no pictures and has not been opened inside the program window; the built package still holds the earlier text until the next build.

  **Checks passed on macOS:** full suite 1855 passed, 1 skipped by design, 94% branch coverage. The tests that had failed now and then passed in 24 of 24 repeated runs. 28 planted faults: 26 caught at once, two after two assertions were added (their files rerun). Both packages rebuilt from the same source: 70 of 70 files match, frozen smoke test 59 of 59 checks. The window of the rebuilt application was not opened.

  **After the Qt licences were added (same day; no application code changed):** unit tests and help tests 1027 passed, 1 skipped; the full suite was not run again. Seven more planted faults caught. Both packages rebuilt: 71 of 71 files match, frozen smoke test passed with the same numbers as the checkout. The same checks were repeated after the licences of OpenSSL and ncurses were added: 1028 passed, 1 skipped; three more planted faults caught; 73 of 73 files match. They were repeated once more after Python's licence page was added: 1028 passed, 1 skipped; two more planted faults caught; 74 of 74 files match. Once more after HACL\*, BLAKE2 and SQLite were added: 1028 passed, 1 skipped; three more planted faults caught; 75 of 75 files match, frozen smoke test 59 of 59 checks.

  **Final check of slice 4 (2026-12-20, after the guide was corrected):** full suite 1858 passed, 1 skipped by design, 94% branch coverage. Both packages rebuilt: 75 of 75 files match, the corrected guide is in the app, frozen smoke test 59 of 59 checks with numbers identical to the checkout.

  **Slice 5 (started 2026-12-21):**
  - the source is public at https://github.com/sayed6a/PyR-stateplot (owner's decision, 2026-12-21); the automatic tests run on every push, on macOS and Windows;
  - first runs: Git on Windows changed the line endings of the example data, so its checksum failed; fixed (`.gitattributes`). The next run passed on macOS (1858 passed, 1 skipped) and **failed on Windows: 214 failed and 232 errors of 1859 tests**;
  - causes found in the Windows log, and fixed: files were flushed through a handle opened for reading, which Windows refuses (most failures); a CSV file could stay open after import, so a cancelled import could not remove its copy; stopping R ended only `Rscript.exe`, not R itself; a failed clean-up hid the original error. The other failures were in the tests (Unix-only signals and paths, process numbers, exact equality of a residual computed in floating point, a log left open);
  - new tests: a flush through a read-only handle, a copy that cannot be removed at once, and stopping R itself on cancel and on time-out.

  **Checks passed on macOS (2026-12-21):** full suite 1862 passed, 1 skipped by design, 94% branch coverage.

  **Second Windows run (2026-12-22, commit `0da6af9`):** macOS passed (1862 passed, 1 skipped); **Windows 4 failed, 1827 passed, 32 skipped**. Two were faults of the program, two of the tests:
  - the R checks (before the first analysis, and at start-up) called R with pipes, the input of the program and no time-out of the whole process tree; on Windows a check could wait forever, and it would have shown a console window. Both checks now start R as analyses do (`run_captured` in `r_process.py`);
  - the figure pane was 399 pixels wide on Windows, for a pane of 310; its forms now put a label above its field when both do not fit. Reproduced and checked on macOS with Qt's Windows style;
  - tests: a stored path compared in Windows spelling (the stored paths do use forward slashes, now also checked), and the keyboard ring compared with the whole of a button that the scroll bar partly covers;
  - the real-R test of stopping R, added on 2026-12-21, was in a file skipped on Windows, so it had not run there; it moved to `tests/integration/test_r_process.py`, which runs everywhere, with new tests of the R checks. The 32 skipped tests need POSIX scripts, signals or links, and are listed in the run.

  **Checks passed on macOS (2026-12-22):** full suite 1866 passed, 1 skipped by design, 94% branch coverage; one planted fault (the old way of running a check) caught. **Not yet shown on Windows.**

  **Third Windows run (GitHub Actions run 51030460390, commit `925492b`):** 1 failed, 1836 passed, 30 skipped. The R checks no longer hang. The one failure: the figure pane is still 399 pixels wide on Windows, so the control that is widest there is not the one changed above, and Qt's Windows 11 style cannot be tried on macOS. The test now names the five widest controls when it fails, and the test workflow can be started by hand for chosen tests only (`.github/workflows/ci.yml`, input `tests`). The macOS test job of that run was cancelled by GitHub for lack of machines, not by a test.

  **Fourth Windows run (run 51051746801, commit `57cfe64`):** 1 failed, 1845 passed, 30 skipped; again only the figure pane, now with its widest controls named (Windows draws them about 1.6 times as wide as macOS). The pane now takes the width of its widest row of controls instead of a fixed 310 to 330 pixels, which it keeps on macOS. The macOS job of that run had one timing failure on a slow machine; the test now checks for gaps in the event loop, not a count of ticks. Packages passed again on both systems (run 51051746928).

  **Fifth run (run 51059074473, commit `5586876`): passed on both systems.** Windows 1886 passed, 30 skipped; macOS 1915 passed, 1 skipped. The Windows package of that commit passed again (run 51059074461); its macOS job was not started by GitHub for lack of machines and was rerun.

  **Packages on both systems (`.github/workflows/package.yml`, run 51030460911):** Windows and macOS both passed: 75 of 75 files match, the environment check passes, frozen smoke test 59 of 59 checks, stored numbers identical to the checkout (`docs/testing/PACKAGING_WINDOWS.md`).

  **Next:** the Windows run; then ADR-001 condition 1 and the source-code point of the licence checklist. After M9, the owner asked (2026-12-22) to plan mixed-model analysis and an easier experimental design (a data sheet with templates, time-course designs). The proposal is `docs/product/RELEASE_2_SCOPE_PROPOSAL.md` (milestones M10–M12), **approved by the owner on 2026-12-22**; M10 started the same day.
- **Started in parallel:** M10 — Data tables and replicates (Release 2, approved 2026-12-22; ADR-029). Release 1 is finished alongside.

  | Slice | Content | State |
  |---|---|---|
  | 1 | Several designs per dataset (migration 010); a one-variable measured-variables design; guided rule G08; analysis commands that say what they need | **Done on macOS** (2026-12-22): full suite 1875 passed, 1 skipped by design, 94% branch coverage; 2 of 2 planted faults caught. Windows by the next automatic run |
  | 2 | New data tables typed into the app, stored as preserved originals with checksums | **Done on macOS** (2026-12-22): Data › New Data Table… with six kinds; see ADR-029. Windows by the next automatic run |
  | 3 | Replicate columns: independent units or technical repeats; the recorded summary of technical repeats | **Done on macOS** (2026-12-22): Data › Summarise Technical Repeats…, a recorded and reproducible step (migration 011); replicate columns declared in New Data Table. Windows by the next automatic run |
  | 4 | Typed tables propose their design; the M10 exit gate | **Done on macOS** (2026-12-22): Data › One Row per Unit…, a recorded step that makes a dataset with unit, group and outcome roles from a wide table, so New Design proposes the design (migration 012). Full suite 1958 passed, 1 skipped by design, 94% branch coverage; 14 of 14 planted faults caught. **Exit gate met on macOS** (`tests/integration/test_m10_exit_gate.py`, real R, synthetic data): typed tables with technical repeats are saved, reopened, summarised by a recorded step and analysed by one-way ANOVA and linear regression on units, not repeats. **Windows passed** (run 51104380874) |

  **M10 is complete (2026-12-22):** the tests of slice 4 and the exit gate passed on Windows and macOS (GitHub Actions run 51104380874: Windows 1932 passed, 30 skipped; macOS 1961 passed, 1 skipped). Not reviewed by the owner; no real-data case yet (the owner's growth-curve data are not used until the owner approves it). **Next:** M11, started below; the owner can try M10 meanwhile.
- **Implemented on macOS, Windows pending:** M11 — Repeated measures, summary measures and their graphs (Release 2; ADR-030). Slices 1 to 4 passed on Windows and macOS (GitHub Actions run 51173095072). Slice 5 was added at the owner's request; M11 is complete once it passes on Windows.

  | Slice | Content | State |
  |---|---|---|
  | 1 | The repeated-measures design: a time or condition factor within units, with an optional treatment; the Release 1 analyses refuse it and point to summary measures; guided rule G00 | **Done** (2026-12-22): macOS, and Windows by GitHub Actions run 51113284508. 15 of 15 planted faults caught |
  | 2 | Data › Summary Measures…: the value at a time, the maximum, its time, the area under the curve (trapezoid rule), the slope; missing times chosen, never filled in or extrapolated (migration 013) | **Done on macOS** (2026-12-22). Full suite with slices 1 and 2: 1994 passed, 1 skipped by design, 94% branch coverage; 16 of 16 planted faults caught. **Windows passed** (run 51113284508) |
  | 3 | Part 1: Describe the Data at each time, or each treatment and time, of a repeated-measures design. Part 2: graphs (individual curves; mean ± SD, SEM or CI over time from the stored descriptive result) | **Part 1 done on macOS** (2026-12-22): full suite 2002 passed, 1 skipped by design, 94% branch coverage; 11 of 11 planted faults caught; **Windows passed** (run 51113284508). **Part 2 done on macOS** (2026-12-22): Graph › New from Selected Analysis › Values over time; full suite 2023 passed, 1 failed (fixed, see the testing log), 1 skipped by design, 94% branch coverage; 14 of 14 planted faults caught. **Windows passed** (run 51166121108: 1994 passed, 30 skipped; the macOS jobs of that run were not given a machine) |
  | 4 | Experiment › Design Assistant…: questions in words that lead to a design, or to the data step that must come first; the M11 exit gate (synthetic growth data until the owner approves the use of their data) | **Done on macOS** (2026-12-22): full suite 2039 passed, 1 skipped by design, 94% branch coverage; 24 of 24 planted faults caught; the exit gate passes in real R against NumPy and SciPy. **Windows and macOS passed** (run 51173095072: Windows 2010 passed, 30 skipped; macOS 2039 passed, 1 skipped) |
  | 5 | Added at the owner's request (2026-12-22): Data › One Row per Unit with each column as one unit, for growth curves exported with one row per time and the wells of each culture side by side; the exit gate rewritten for that layout | **Done on macOS** (2026-12-22): 2048 passed, 1 skipped by design; branch coverage 94%; 15 of 15 planted faults caught. With one culture per group (the owner's current experiments) the curves are described and drawn, and the test is refused. Windows by the next automatic run |

  Owner decisions (2026-12-22): the growth curves are exported with time in minutes as rows and three wells of one culture per group as columns (technical repeats), so slice 5 was added; **survival analysis comes next, before mixed models** (the Release 2 order becomes M12 survival, M13 mixed models; ADR-032 to be written first). Evidence gap: the summary-measures source (Matthews et al., 1990) could be read only as an abstract, so the measure rules are this project's choices, listed in ADR-030; they need a full-text check and review. Synthetic data only; not reviewed by the owner.

- **Previous milestone:** M8 — Reports (ADR-027). **Implemented and tested on macOS arm64 (2026-12-19); Windows NOT RUN; not yet tried by the owner.**
  - a report is a list of blocks (heading, text, methods, results, tables, graph, figure, reproducibility) linked to stored results, graphs and figures; no number is copied;
  - generated text is marked as a draft in the window and in the PDF; edited text is followed up when its draft changes; a newer revision is offered, never taken over silently;
  - warnings must be accepted before export and are printed; the reproducibility block goes back to the original files;
  - PDF (A4, US Letter) with a description file; migration 009 (new tables only, backup first); archives include exported reports.

  **Checks passed on macOS:** full suite 1766 passed, 1 skipped by design, 94% branch coverage. All 49 planted faults caught, four of them only after tests were strengthened. Reports calculate nothing, so there is no real-data case of their own.

  **Exit gate** ("The §20 report step passes"): met on macOS. All 16 steps of the PRD §20 scenario now run as a permanent test with real R (`tests/integration/test_acceptance_scenario.py`), with the two missing-value cases.

  Owner decision 2026-12-19: DOCX export is left for a later release.
- **Before that:** M7 — Figure Composer (ADR-026). **Implemented and tested on macOS arm64 (2026-12-18); Windows NOT RUN, so the exit gate is only half met.**
  - shapes: line, arrow, rectangle and ellipse; a filled shape over a graph or image warns before export;
  - multi-select, align, distribute, order, group and lock; page sizes;
  - undo and redo for every change to the page and its objects; shortcuts act only on the view in front;
  - figures with these features use figure version 2; others are unchanged; no database migration.

  **Checks passed on macOS:** full suite 1689 passed, 1 skipped by design, 93% branch coverage. All 51 planted faults caught. The real-data check of histograms and heatmaps was repeated after the rounding change: 37 of 37 agree. The figure editor has no real-data case of its own, because it calculates nothing.

  **Exit gate** ("§18 figure benchmark on both platforms"): met on macOS, 3.2 ms a frame at p95 for one object and 16.2 ms for all 20 (target under 100 ms). Windows not run.

  **Changed in M6 at the owner's request:** automatic histogram bins use the nearest convenient width and are no longer always rounded up. The legend now also names Sturges' rule when that rule set the width; before, it named Freedman–Diaconis.

- **Before that:** M6 — Graph Studio, in three slices (ADR-025). **All three slices are implemented and tested on macOS arm64 (2026-12-18); Windows NOT RUN; not scientifically reviewed.** Slice 1:
  - scatter plots and line graphs from a dataset, with optional series, limits and logarithmic scales on both axes;
  - linked scatter plots of correlations and of regressions with one predictor; the regression line and its confidence band are calculated in R, checked and stored with the result;
  - no hidden aggregation: several values at one position stop a line graph, and a missing value leaves a gap;
  - graphs with two numeric axes use specification version 2; graphs of groups are unchanged; no database migration.

  **Slice 1 checks passed on macOS:** full suite 1515 passed, 1 skipped by design, 93% branch coverage; one test was added afterwards and the unit tests rerun (809 passed). All 39 planted faults caught, four of them only after tests were strengthened. All 22 real-data checks agree (`docs/research/real_data_validation/xy_graphs.json`).

  Slice 2:
  - bar graphs of stored means, always from zero, with every value shown by default;
  - two-way ANOVA results as an interaction graph or grouped bars, always with both factors, which can be swapped;
  - paired results as one line for each pair, also from a dataset; Kruskal–Wallis results as individual values or box plots;
  - one table of suitable graph types for each analysis, used by the service, the checks and the window; a linked graph is refused when a group's number of values differs from the analysis;
  - bars, paired values and two-factor graphs use specification version 2; no database migration.

  **Slice 2 checks passed on macOS:** full suite 1568 passed, 1 skipped by design, 93% branch coverage; one test was added and one extended afterwards, and only their two files rerun (51 passed). All 50 planted faults caught, two of them only after that. All 26 real-data checks agree (`docs/research/real_data_validation/group_graphs.json`).

  Slice 3:
  - histograms of one column, with automatic or chosen bins that are stated in the legend; values are never left out silently;
  - heatmaps with one value per cell; several values in a cell are refused, and empty cells are marked;
  - tick distances, grid, one hand-entered reference line for each numeric axis, greys and own colours with a contrast check;
  - graphs that use any of these have specification version 3; all others are unchanged; no database migration.

  **Slice 3 checks passed on macOS:** full suite 1629 passed, 1 skipped by design, 93% branch coverage; one UI test was strengthened afterwards and its file rerun (4 passed). All 56 planted faults caught, one of them only after that. All 37 real-data checks agree (`docs/research/real_data_validation/histogram_heatmap.json`).

  **M6 exit gate** ("Graph exports checked; annotations linked to revisions"): passed on macOS in `tests/integration/test_m6_exit_gate.py` (stored R responses; ADR-025 lists what it covers). Windows not run.

- **M5** — Statistical engine. All five slices are **implemented and tested on macOS arm64; Windows NOT RUN; not scientifically reviewed**, so no M5 method is marked Verified. Slice 5 (descriptive statistics and the guided rules) was finished on 2026-12-18 (ADR-024):
  - **descriptive statistics** (`domain/descriptives.py`, `descriptives.R`): every design; n, missing, mean, SD, median, quartiles, range and the t interval of the mean; within-pair differences for paired designs; missing values counted and stated; no test, no p-value, no standard error;
  - **guided rules** (`domain/guidance.py`, rule set version 1, 22 rules listed in ADR-024): from the design, the user's answers and counts of units; never from a measured value or a diagnostic; at most one recommendation, with alternatives, limits and sources; says so when nothing fits; opens the ordinary dialogs;
  - the guidance answers are not stored with the analysis (left for the reporting milestone).

  **Slice 5 gate passed on macOS:** 1445 tests pass (1 skipped by design); branch coverage 92%; 31 of 32 planted faults caught (one only after a test was added for it; the other changes no behaviour, because an earlier rule already handles an unanswered outcome); all 149 real-data checks agree (`docs/research/real_data_validation/descriptives.json`). Recorded gaps: no catalogued source for type 7 quantiles, measurement levels or the Pearson–Spearman choice. NIST's nine certified univariate sets were fetched the same day with the owner's approval; the mean and SD meet the criterion on all nine (REPORT.md).
- **M5 slice 4** (correlation and linear regression) — **implemented and tested on macOS arm64 on 2026-12-18; Windows NOT RUN; not scientifically reviewed** (ADR-023):
  - **measured-variables design:** independent units, no groups, two or more numeric variables ticked in the design dialog; no migration, but earlier builds cannot open a project that contains one;
  - **Pearson and Spearman correlation** (`domain/correlation.py`, `correlation.R`): one pair, two-sided, method chosen before the run; Pearson with Fisher's z interval and r²; Spearman exact for n ≤ 9 (all orderings, also with ties), otherwise AS 89 or the t approximation, named, with approximate p-values below 0.001 shown only as "< 0.001";
  - **linear regression** (`domain/linear_regression.py`, `linear_regression.R`): one response, one or more numeric predictors, always an intercept; unadjusted coefficient tests and intervals, overall F, R², VIF; largest studentized residual, leverage and Cook's distance with their units, for review only; every stored fit is checked to be the least-squares fit of the data sent;
  - incomplete units refused, or left out by a recorded choice and listed; linearly dependent predictors, exact fits and constant variables stop with the reason;
  - every group comparison refuses the new design, and the new analyses refuse grouped designs; these results are not linked to graphs yet (scatter and regression graphs belong to M6);
  - dialogs, result panel, draft text, inspector and JSONL view.
  **Slice 4 gate passed on macOS:** 1367 tests pass (1 skipped by design); branch coverage 92%; all 29 planted faults caught (one only after a test was added for it); agreement with SciPy, NumPy, full enumeration and leave-one-out refits (`tests/integration/test_r_correlation.py`, `test_r_regression.py`); real data (UCI concrete and red wine, Student's sleep data, orange trees) agree in all 145 checks (`docs/research/real_data_validation/variables.json`). Recorded gaps: **no certified or published reference for correlation**; linear regression was checked later the same day against NIST's certified sets: 6 of the 7 it can be asked to fit meet LRE ≥ 6, and **Filip fails** (refused as too nearly collinear); citation gaps for Pearson and Fisher's z, Spearman, AS 89, Cook's distance and VIF; the t approximation for tied ranks has no exact reference for n ≥ 10.
  **Fixed in passing:** the PyInstaller spec of the smoke test (not that of the application, corrected in M9) now includes every R script; it listed only one-way ANOVA, so a packaged build would have lacked the methods added since M5 slice 1. **The packaged app has not been rebuilt** to confirm this.
- **M5 slice 3** (Dunnett and Kruskal–Wallis) — **implemented and tested on macOS arm64 on 2026-12-13; Windows NOT RUN; not scientifically reviewed** (ADR-022):
  - **Dunnett** as a third choice in Run One-way ANOVA: every other group against the design's control (reference level), two-sided, simultaneous intervals; equal variances only; refused without a declared control (`no_control`);
  - computed in R by a deterministic double integral (`stats::integrate`, rel.tol 1e-10; critical value by `uniroot`); every p-value and the coverage at the critical value are cross-checked with `mvtnorm::pmvt` (Genz–Bretz, fixed seed), and a disagreement beyond three times its error estimate stops the run; refused with `PACKAGE_MISSING` before R starts if `mvtnorm` is absent (approved and installed 2026-12-12, locked in `renv.lock`);
  - **Kruskal–Wallis** as a fourth family (`domain/kruskal_wallis.py`, `kruskal_wallis.R`, R `stats` only): H corrected for ties with its chi-squared p-value, ε² = H/(N − 1) without an interval, medians, quartiles (type 7), ranges and mean ranks; Dunn's z with the tie-corrected variance for all pairs, unadjusted and Holm-adjusted p; diagnostics for review only; a warning when a group has fewer than 5 units;
  - refusals: Kruskal–Wallis on two groups (points to Mann–Whitney), paired and two-factor designs; Mann–Whitney on three or more groups now points to Kruskal–Wallis; Kruskal–Wallis results are not drawn as linked graphs (they show means);
  - Run Kruskal–Wallis Test dialog (Analysis menu and Analyse button), result panel, draft text, inspector, JSONL view; Dunnett wording in panel, draft text, inspector and graph legends.
  **Slice 3 gate passed on macOS:** 1218 tests pass (1 skipped by design); branch coverage 92%; 23 of 24 planted faults caught, the 24th shown to be equivalent (splitting the S integral at 1 instead of at the computed peak gives the same values); Dunnett agrees with an independent SciPy integral to about 1e-15 (p) and 3e-12 (critical value) and with the exact t-test for one treatment, and loosely with SciPy `stats.dunnett`; Kruskal–Wallis and Dunn agree with SciPy and hand computation (`tests/integration/test_r_dunnett.py`, `test_r_kruskal.py`); real data (PlantGrowth Dunnett and Kruskal–Wallis, InsectSprays Kruskal–Wallis with 67 tied values) agree in all 111 checks (`docs/research/real_data_validation/dunnett_kruskal.json`). Published references (added the same day, owner approval): the worked examples in Dunnett (1955) and Kruskal and Wallis (1952) run through the app agree in 54 of 58 checks; the 4 failures are a printed Dunnett limit that contradicts the paper's own arithmetic, the pigs' H at its last digit (the paper rounds before dividing), and two printed classical ANOVA F values (p agrees; unexplained) (`REPORT.md`). Recorded gaps: no published reference for Dunn's comparisons or ε²; the example data are kept only in the git-ignored `validation_data/sources/published-examples/` (copyrighted tables; not in the repository); citation gaps for Dunn (1964), ε² and the product-correlation reduction (ADR-022).
  **Amended the same day at the owner's request (ADR-022, Decision 3):**
  - **one-sided Dunnett:** a Direction choice (two-sided default; greater = lower limits only; less = upper limits only), the open side stored as null and shown as ∞; one-sided integral in R with the same mvtnorm cross-check; separate analysis name per direction; rerun keeps it;
  - **exact Kruskal–Wallis p-values** when N!/Πnᵢ! ≤ 10,000,000 (permutation of the observed mid-ranks, exact given ties; dynamic programming in R; the chi-squared p always stored too); the small-group warning only when no exact p is available.
  **Gate after the amendment (macOS):** 1247 tests pass (1 skipped by design); branch coverage 92%; all 23 planted faults in the new code caught (18 one-sided Dunnett, 5 exact Kruskal–Wallis). One-sided Dunnett agrees with an independent SciPy one-sided integral (p 1e-9, critical value 1e-8), with the one-sided t-test for one treatment and loosely with SciPy `stats.dunnett(alternative=…)`; exact Kruskal–Wallis agrees with brute-force enumeration. Published: one-sided worked examples of Dunnett (1955) and his Table 1a entry pass all 15 checks; the caps' exact p 0.0486 matches the printed 0.049; Kruskal and Wallis's Table 6.1 matches in 98 of 112 rows, and on every runnable row the app equals an independent exact-fraction enumeration, so the 14 failures lie in the printed table (cause not determined; published correction not checked). Overall 169 of 187 published checks pass (`REPORT.md`). Further gap: no reviewed source for the exact p with ties.
- **M5 slice 2** (two-way ANOVA) — **implemented and tested on macOS arm64 on 2026-12-12; Windows NOT RUN; not scientifically reviewed** (ADR-021):
  - a third analysis family (`domain/two_way.py`); R script `two_way_anova.R` (R `stats` only): `response ~ A + B + A:B` by least squares, Type II (preselected) or Type III sums of squares chosen before the run and recorded in the configuration and the analysis name;
  - each result stores the ANOVA table, partial η² per term with a noncentral-F interval, the cell summaries with t intervals, and Shapiro–Wilk, Brown–Forsythe and cell-SD-ratio diagnostics for review only; equal variances assumed; no pairwise comparisons yet (stated in the draft text);
  - refusals: not a two-factor design; a combination with fewer than two units; an undeclared pair of levels (never relabelled into a declared combination); no variation within combinations;
  - Run Two-way ANOVA dialog, result panel, draft text, inspector, JSONL view; linked graphs of two-way results are refused with a reason;
  - fixed in passing: one-way ANOVA reported a meaningless Brown–Forsythe F (about 1e30) when every group had two units; now "not computed" with the reason.
  **Slice 2 gate passed on macOS:** 1168 tests pass (1 skipped by design); 23 planted faults caught; every number agrees with an independent implementation (cell-means hypotheses, nested NumPy least squares, SciPy) on five deterministic data sets (`tests/integration/test_r_two_way.py`); real data (pbc albumin by trt × sex, 312 randomised patients) agree in all 71 checks. Recorded gaps: no published reference; no reviewed source for the Type II/III choice; `steiger-2004` metadata only (ADR-021).
- **M5 slice 1** (two-group comparisons) — **implemented and tested on macOS arm64 on 2026-12-12; Windows NOT RUN; not scientifically reviewed** (ADR-020):
  - analysis records for more than one method family (`domain/analysis_records.py`); ANOVA records load unchanged; no migration;
  - Welch's t (preselected), Student's t and Mann–Whitney for two independent groups; paired t and Wilcoxon signed-rank for paired designs; R `stats` only (`two_group.R`);
  - each result stores the estimate (second − first level) with its interval, effect sizes (d_s and g_s, d_z, rank-biserial; intervals only where valid), how the p-value was obtained, group and difference summaries, diagnostics for review only, and R's warnings;
  - methods that do not suit the design are refused; incomplete pairs are refused unless leaving them out is chosen before the run, and that choice and the pairs left out are recorded and reported;
  - Compare Two Groups dialog (methods follow the design), result panel, draft text, inspector, JSONL view; two-sample results can be linked to graphs, paired results cannot yet (refused with a reason).
  **Slice 1 gate passed on macOS:** every statistic, p-value and interval agrees with SciPy, the exact rank distributions or the textbook definitions on deterministic fixtures (`tests/integration/test_r_comparisons.py`); 26 planted faults caught; real data (PlantGrowth ctrl vs trt1, ChickWeight day 0 vs 21) agree with SciPy in all 29 checks. Published reference added the same day (owner approval): the paired t-test reproduces Student's (1908) sleep example (Illustration I, R's `sleep` data) at its printed precision (ADR-020). Recorded gaps: no published reference for the other four methods, citation gaps (ADR-020), Hodges–Lehmann under the normal approximation not independently checked.
- **M4 — Experiment Designer: implemented and tested on macOS arm64 on 2026-12-12; Windows NOT RUN** (ADR-019):
  - paired designs: the same unit measured under two conditions, or matched pairs of units (one per condition) with a pair ID column;
  - two crossed independent factors, which may share level names;
  - pseudoreplication checks for each design: extra rows of a unit are measurements of that unit, never extra units or pairs; matched pairs are counted as pairs; every validation summary states the independent units;
  - proposals from a dataset for each design; an independent-groups proposal that looks paired points to the paired design;
  - one-way ANOVA refuses paired and two-factor designs before reading data (paired tests since M5 slice 1; two-way ANOVA since M5 slice 2);
  - the design dialog's design choice, with pair and second-factor columns; panel views by pair and by combination;
  - migration 008 (schema 8): conditions unique per factor, rebuilt with foreign keys off under a checked procedure.
  **Exit gate passed on macOS:** every check in ADR-019's table is tested; 22 planted faults are caught; ChickWeight (day 0 vs day 21, 50 chicks, 45 complete pairs) and penguins (species × sex, refused on its identifiers) match independent counts. Technical replicates per unit and condition are refused, not modelled: **owner decision pending** (ADR-019).
- **M3 — Data Studio: implemented and tested on macOS arm64 on 2026-12-12; Windows NOT RUN** (ADR-018):
  - cell editing with undo/redo, copy/paste (all or nothing), Set to Missing, saved together as a new version with an optional reason; earlier versions read-only;
  - sort, filter and find as views that change nothing; a version picker;
  - column details (names, roles, levels, units, descriptions, LOD/LLOQ/ULOQ) edited as a metadata revision;
  - transformations, each a derived version with its record: type changes (every value converts exactly or nothing changes), calculated columns (+ − × ÷, ln/log10/log2, standardise with sample SD), row filters (reason required; removed rows recorded), wide↔long reshapes into a new dataset (units never mixed, duplicates never combined);
  - Reproduce This Version: re-runs any version's record (imports, revisions, edits, transformations) and reports reproduced, different or not reproducible;
  - twelve data-quality checks that only report, with rows selectable in the grid;
  - migration 007 (schema 7): unknown transformation kinds refused.
  **Exit gate passed on macOS:** every kind of edit and transformation, and imports from CSV and XLSX, reproduce from their records; ten tampered records, missing or damaged files and unrecorded versions are each reported, never passed (`tests/integration/test_reproduction.py`).
- **M2 — Data model: implemented and tested on macOS arm64 on 2026-12-12; Windows NOT RUN** (ADR-017):
  - `date` and `date and time` (no time zone) storage types, read in a declared format; the day/month order is never guessed, and impossible dates are refused;
  - declared levels for nominal and ordinal columns (required for ordinal text), checked at import with the rows listed;
  - LOD, LLOQ and ULOQ recorded as column metadata (values never changed);
  - metadata revisions as new versions that share the data file (the editing dialog arrived in M3);
  - a transformation record for every dataset version, and migration 006 with records back-filled for existing versions.
  **Exit gate passed on macOS:** a real schema-5 project (data, design, analysis, graph) migrates forward to schema 6; its rows are kept, the back-fill is checked, and it opens, reads, runs, revises, imports and archives (`tests/integration/test_migration_006.py`).
- **M1 — Project management: implemented and tested on macOS arm64 on 2026-12-12; Windows NOT RUN** (ADR-016):
  - a lock between two copies of the application (and between windows or services in one copy) on one project;
  - open projects recognised by folder identity, so differently cased paths, links and `..` name the same project;
  - File › Open Recent and the arrow on the toolbar's Open button.
  The M1 exit gate also asks for the P1/P6 tests on both platforms; the Windows half is not run.
  The product owner tried two copies of the development app on 2026-12-12 and confirmed the second copy showed the lock message.
- **M0 — Release foundations: parked, not finished.** The owner moved on to M1 on 2026-12-12. Done on macOS: the packaging prototype, finding R from Finder, bundled lock files. Still open, each needing an owner decision or resource: the Windows run (repository host), Developer ID signing and notarisation (Apple Developer account), a clean machine, the release bundle identifier and icon (`docs/testing/PACKAGING_PROTOTYPE_MACOS.md`).
- **Window design (2026-12-12, owner request):** the Qt window follows the owner's CloneOne desktop design (toolbar of line icons in sections, grey sidebar with counted sections, inspector showing stored provenance, light appearance). New modules `presentation/qt/theme.py`, `icons.py`, `inspector.py`; tests in `tests/ui/test_window_design.py`. Written new for this project: CloneOne is proprietary, so none of its code, icons or logo were copied; only its colour values and layout were followed, at the direction of their rights holder. Menus unchanged. Checked offscreen on macOS; not yet looked at on the real display or on Windows.
- **Three-pane window and import column choice (2026-12-12, owner request):** sidebar sections with counts, item table above the viewer, inspector on the right (`presentation/qt/library.py`). Import can leave columns out; columns blank in every row start unticked; the choice is recorded with the dataset (ADR-007 amendment). Checked offscreen on macOS; not yet looked at on the real display or on Windows.
- **P8 (architecture decision):** complete. The product owner approved PySide6/Qt Widgets with three conditions on 2026-12-11 (ADR-001).
- **P7 (Tauri comparison spike):** exit gate passed on macOS arm64; Windows and Linux NOT TESTED.
- **P6 (archive and recovery):** exit gate passed on macOS arm64.
- **P5 (graphs and figures):** exit gate passed on macOS arm64. The graphics choices await scientific review.
- **P4 (R execution and ANOVA):**
  - **Computational gate:** **Verified on macOS arm64** with real R 4.5.2. Windows NOT RUN.
  - **Scientific status: not yet Verified.** A real-data survey was run on 2026-11-16 (`docs/research/real_data_validation/REPORT.md`):
    - **One-way ANOVA:** checked on observed NIST data against certified values (LRE 13.1 and 10.2, the 64-bit ceiling); awaits scientific review.
    - **Tukey HSD:** checked against an independent implementation only.
    - **NIST SmLs07–09:** below the declared LRE ≥ 6 because 64-bit input caps them at about 4.0.
- **Earlier milestones:** P0, P1, P2 and P3 — Verified on macOS arm64 (Windows NOT RUN)
- **Cross-platform gate:** macOS-only gate approved by the owner for P0 (OD-5), confirmed for P1 and P2 on 2026-11-15, for P3 and P4 on 2026-11-16, and for P5, P6, P7 and P8 on 2026-12-11. Windows remains NOT RUN. ADR-001 makes a Windows run a condition before the shell decision is frozen.
- **Last updated:** 2026-12-18
- **Selected desktop shell:** PySide6/Qt Widgets, approved 2026-12-11 with conditions (ADR-001): a Windows run, a packaging prototype and a Qt licence review must pass before the decision is frozen for release
- **Primary development platform:** macOS 26.6.2, Apple M4 (arm64, 10 cores, 16 GiB), Python 3.13.15 (bundled SQLite 3.50.4), uv 0.12.16, pyarrow 26.0.1, openpyxl 3.1.5, PySide6 6.12.0, R 4.5.2 + jsonlite 2.0.0
- **Secondary validation platform:** Windows (GitHub Actions `windows-latest`), through `.github/workflows/ci.yml` since 2026-12-21; no Windows computer

## Owner decisions (2026-11-15)

| Item | Decision |
|---|---|
| OD-2 Python | 3.13.15 (ADR-004) |
| OD-3 R | Keep 4.5.2; supported range R ≥ 4.5 (ADR-005) |
| OD-4 Git | `git init` done (local, branch `main`); no commits, no remote |
| OD-5 Cross-platform gate | macOS-only gate accepted for P0, confirmed for P1 and P2 (2026-11-15), P3 and P4 (2026-11-16) and P5, P6, P7 and P8 (2026-12-11); Windows reported as NOT RUN |
| OD-6 Licence | Open source under GPL-3.0-or-later; copyright "Sayed Abdullah and PyR stateplot contributors" (ADR-015, 2026-12-11). Replaces the interim all-rights-reserved position (ADR-011) |
| OD-7 `prompt/` folder | Git-ignored; left on disk untouched |
| Package downloads | 2026-12-11 (M0, owner approval): PyInstaller 6.22.3 in the optional `packaging` dependency group, with altgraph 0.17.5, macholib 1.16.4, pyinstaller-hooks-contrib 2026.11 and setuptools 84.2.1 (plus pefile and pywin32-ctypes for Windows only); builds go to Git-ignored `.build-tools/`. Approved for P0. P1–P7 added no Python dependencies; `uv lock --check` passes. 2026-12-11 (owner approval after P8): `PySide6-Essentials` replaces the `PySide6` meta-package, Polars removed, pandas and SciPy moved to development (ADR-004); nothing downloaded. P7 (approved 2026-12-11): Rust 1.100.1 (checksums verified), Tauri crates and 83 npm packages, all inside Git-ignored folders of the project (`.toolchain/`, `node_modules/`, `src-tauri/target/`); npm install scripts blocked. P4 uses the installed R 4.5.2 and jsonlite 2.0.0; nothing was installed |

## P8 exit gate (prompts/P8)

| Criterion | Result | Evidence |
|---|---|---|
| Clear recommendation | **Delivered** | ADR-001: PySide6/Qt Widgets, on three conditions (Windows run, packaging prototype, Qt licence review) |
| Measured evidence | **Delivered** | `docs/testing/PROTOTYPE_BENCHMARK_REPORT.md` (PRD v1.1 §18 matrix, unknowns marked); `docs/testing/P7_SHELL_COMPARISON.md` |
| Unresolved uncertainties | **Listed** | ADR-001 (unknown criteria, sensitivity), benchmark report §5 |
| Licence and deployment risks | **Listed** | ADR-001 rows 7 and 10 and its risks; `THIRD_PARTY_NOTICES.md` (inventory only, no legal review) |
| ADR ready for approval | **Ready** | ADR-001 Proposed; ADR-002 and ADR-003 reviewed; `docs/architecture/ARCHITECTURE_OVERVIEW.md` |
| Approval | **Approved 2026-12-11** | PySide6 with the three conditions. The proposed priority tiers were not commented on separately |


| Criterion | Result | Evidence |
|---|---|---|
| The alternative shell shows the same agreed workflow over the same Python core | **Pass** | Open project, data preview (up to 1,000,000 rows), reference ANOVA (same F = 61, p 6.241e-08 as Qt), stored analyses, result and data graphs, in `apps/desktop_tauri_spike`. No scientific logic in Rust or TypeScript (ADR-014) |
| Bounded capabilities | **Pass** | Only 16 named commands and event listening allowed; strict security policy; paths only from the native dialog or a start-up option; size, row and ID limits on both sides. 15 of 15 forbidden actions refused in the real window |
| Sidecar lifecycle and protocol tests (start-up, crash, restart, cancellation, malformed messages, permissions) | **Pass** | 19 Rust tests, Python protocol and backend tests, and the benchmark lifecycle run. 19 of 19 deliberate faults caught, after 2 tests were added |
| Comparable benchmark report | **Pass, with stated conditions** | `docs/testing/P7_SHELL_COMPARISON.md`: same machine, projects and workflow, measured facts kept apart from assessment. Run on battery with Low Power Mode on |
| Untested platforms marked | **Done** | Windows and Linux: not tested. Packaging: described, not tried |
| Framework decision | **Not made, by design** | Evidence goes to P8 |

### P7 tests
| Layer | Covers |
|---|---|
| `tests/unit/test_jsonl_protocol.py` | Message format, limits, refused input, parameter checks |
| `tests/integration/test_jsonl_backend.py` | The real backend process: every operation, lanes, cancellation, busy rules, stdin closing, preview pictures |
| `apps/desktop_tauri_spike/src-tauri/src/*.rs` (`cargo test`) | Host lifecycle, crash and restart, timeouts, malformed and endless messages, environment allow-list, picture folder, IDs, the real backend |
| `apps/desktop_tauri_spike/tests/grid.test.ts` (`npm test`) | Block loading and visible-window maths of the data grid |
| `scripts/benchmark_p7_shells.py` | Both shells in real windows; lifecycle and permission checks of the Tauri app |


| Criterion | Result | Evidence |
|---|---|---|
| A validated archive can be exported, extracted, reopened and checked | **Pass** | Round trip of a full test project and of the real-data project (253 project files, 10.1 MB); reopened from a different folder |
| Altered and missing files are detected | **Pass** | In the archive before anything is made available, and in the project when it is opened; files can be put back by checksum |
| Malicious archive paths are detected | **Pass** | Refused before anything is written; nothing is created outside the chosen folder |
| No committed project data are lost | **Pass** | Recovery tests with an interrupted write and with changes still in a write-ahead log; copies are kept first |

### P6 tests
| Layer | Covers |
|---|---|
| `tests/unit/test_archive_domain.py` | Safe and unsafe names, the archive's list of contents |
| `tests/integration/test_archive.py` | Export, import, what is left out, privacy, damaged and malicious archives, Stop |
| `tests/integration/test_recovery.py` | Interrupted writes, write-ahead logs, locked databases, missing and changed files |
| `tests/ui/test_archive_view.py` | The export, import and check dialogs |

In 42 deliberate faults, 38 are caught. For the other 4, a second safeguard still blocks the problem (ADR-013).

## P5 exit gate (prompts/P5)

| Criterion | Result | Evidence |
|---|---|---|
| A graph renders from saved source data | **Pass** | Individual values, box plot, mean with error bars, all from the stored Parquet dataset after its checksum is verified |
| Annotations reference the correct stored result | **Pass** | Analysis ID, revision and result ID, enforced by the domain and by database triggers; tested with three different p-values and reordered groups |
| A two-panel figure saves and reopens | **Pass** | Positions in mm survive reopening; a separate process draws the same picture |
| Required exports are generated and validated | **Pass** | PDF and PNG, plus SVG and TIFF; type and page size of every file checked, and PDF, PNG and TIFF also opened with macOS's own reader |
| Stale results are flagged | **Pass** | Warning on the graph and figure; export stops until the user accepts it |
| Real-data check (CLAUDE.md §4.12) | **Checked, review pending** | Box statistics and intervals agree with R on PlantGrowth, box statistics on InsectSprays; `docs/research/real_data_validation/REPORT.md` |

## P4 exit gate (prompts/P4 and PRD v1.1 §19 P4)

| Criterion | Result | Evidence |
|---|---|---|
| Real R subprocess calculates the reference ANOVA and Tukey results within predefined tolerances | **Pass** | `tests/integration/test_r_reference.py` against `prototype_data/reference_groups_expected.json` |
| Persists a traceable analysis revision | **Pass** | Immutable revision, execution record, result and 5 checksummed run files; reopened in a separate process |
| Reports errors safely | **Pass** | 14 distinct failure kinds; a failure is never stored as a result |
| Does not freeze the GUI | **Pass** | Offscreen timer kept firing (gaps < 0.5 s) during a 1.5 s run; Stop works; real Cocoa run checked |
| Real-data scientific validation (PRD §19 P4 note) | **Checked, review pending** | Run after the gate: `docs/research/real_data_validation/REPORT.md`. Not scientifically Verified until the owner reviews it |

**Runtime used:**
- `/usr/local/bin/Rscript`, R version 4.5.2 (2025-10-31), aarch64-apple-darwin20.
- Packages: stats 4.5.2 and jsonlite 2.0.0, from `/Library/Frameworks/R.framework/Versions/4.5-arm64/Resources/library`.
- No `renv` lockfile, because `renv` is not installed.

**Reference results from the real R run** (stored values shown to the precision R returned):

| Quantity | R result | Expected | Tolerance |
|---|---|---|---|
| Units, groups | 18, 3 (6 / 6 / 6) | 18, 3 | exact |
| df | 2, 15 | 2, 15 | exact |
| F | 60.99999999999999 | 61.0 | abs 1e-10 |
| p | 6.241373738222688e-08 | 6.2413737382227e-08 | abs 1e-12 |
| Within-group mean square | 2.0 | 2.0 | abs 1e-10 |
| Means; SD | 10, 15, 19; 1.4142135623730951 each | same | abs 1e-10 |
| Treatment_A − Control | 5 (2.879174439 to 7.120825561), p 5.472174280829467e-05 | 5, p 5.472174281e-05 | abs 1e-10 / 1e-12; half-width 1e-9 |
| Treatment_B − Control | 9 (6.879174439 to 11.120825561), p 3.926658231900859e-08 | 9, p 3.926658232e-08 | same |
| Treatment_B − Treatment_A | 4 (1.879174439 to 6.120825561), p 0.0005321828247658589 | 4, p 0.0005321828248 | same |
| Shapiro–Wilk (residuals) | W 0.91454546783, p 0.10350 | review only | cross-checked with SciPy |
| Brown–Forsythe | F ≈ 0 (2.9e-32), p 1 | review only | cross-checked with SciPy |

**Independent SciPy cross-checks** all pass. Two of the tolerances declared in advance failed on the first run; I investigated each and recorded the change in ADR-009 and the test file:
- **Tukey intervals:** R's `qtukey` is documented as accurate to the 4th decimal place, giving about 2e-8 on the interval bounds.
- **The smallest Tukey p-value:** R and SciPy differ by 1.0e-11 absolute (2.6e-4 relative), and which is closer in that far tail is not established.

### P4 tests
| Layer | Tests |
|---|---|
| `tests/unit/test_analysis_domain.py` | 30: input refusals, configuration, result-consistency checks, schema rejections, exact staging |
| `tests/integration/test_r_engine.py` | 18: fake `Rscript` covering the runtime and process failure kinds, the bounded environment, the working folder, timeout and cancellation (`interrupted` is covered in the service tests) |
| `tests/integration/test_r_reference.py` | 13 real R: reference values, SciPy cross-checks, Tukey coverage, unequal n, exact value transfer, R-side refusals |
| `tests/integration/test_analysis_service.py` | 9: persistence and traceability, immutability triggers, re-run, separate-process reopen, refusals, unavailable R, recorded failures, interrupted-run recovery |
| `tests/ui/test_analysis_view.py` | 4: real-R run through the window, responsiveness, Stop, missing R |

## P3 exit gate (prompts/P3 and PRD v1.1 §19 P3)

| Criterion | Result | Evidence |
|---|---|---|
| The reference design validates | **Pass** | Status `valid`, 0 errors, 0 warnings |
| Malformed variants produce the expected errors and warnings | **Pass** | Table below; structured codes, messages, actions, units and rows |
| Experimental units persisted separately from measurement rows | **Pass** | 18 rows in `experimental_units` and 18 in `unit_conditions`; measurements stay in Parquet. The repeated-measures fixture gives 6 unit rows from 18 data rows |
| Design mappings survive project reopen | **Pass** | Units, assignments, levels, reference level, mapped column IDs and validation status read back identically in a separate process |

**Counts derived from the reference fixture** (`prototype_data/reference_groups.csv`, unchanged):
- 18 data rows; 18 distinct unit identifiers (U01–U18), each in exactly one row.
- 3 levels of `group`: Control 6 (U01–U06), Treatment_A 6 (U07–U12), Treatment_B 6 (U13–U18). Reference level: Control.
- Outcome `response` present for all 18 units (6 per level); no missing values.

These are counts of declared units with explicit assignments, not of rows. Independence was confirmed explicitly in the design.

### Variants validated against the declared reference design
| Fixture | Status | Errors | Warnings |
|---|---|---|---|
| `duplicate_unit_id.csv` (U01 twice) | invalid | `duplicate_unit_rows` | — |
| `unknown_group.csv` (U19, Treatment_Z) | invalid | `unknown_level`, `unknown_unit` | — |
| `missing_unit_id.csv` (row 10 blank) | invalid | `missing_unit_id` | `unit_without_data`, `unequal_group_sizes` |
| `conflicting_group.csv` (U07 recorded as Control) | invalid | `assignment_conflict` | — |
| `missing_group.csv` (row 3 blank) | invalid | `missing_factor_value` | — |
| `missing_response_blank.csv` (U04 outcome blank) | valid with warnings | — | `missing_outcome`, `unequal_group_sizes` |
| `unequal_groups.csv` (U05, U06 absent) | valid with warnings | — | `unit_without_data`, `unequal_group_sizes` |
| Design declared from `unequal_groups.csv` (4/6/6) | valid with warnings | — | `unbalanced_design`, `unequal_group_sizes` |
| `repeated_measures.csv` as independent groups | invalid | `duplicate_unit_rows` (6 units, 18 rows) | — |

Design-level problems are refused before anything is stored: duplicate unit IDs, unassigned units, units assigned to two levels, duplicate assignments, unknown levels, unconfirmed independence and fewer than two levels. Unit tests cover each one.

### P3 tests
| Layer | Tests |
|---|---|
| `tests/unit/test_experiment_domain.py` | 20: design, mapping, data and proposal rules |
| `tests/integration/test_experiments.py` | 13: stored rows, provenance, process-restart reopen, 7 variants, repeated measures, unbalanced design, refused designs and links, database-enforced links, immutable validations |
| `tests/ui/test_data_grid.py` | 2: design dialog and panel for the reference; repeated measures refused as independent units |

## P2 exit gate (prompts/P2 and PRD v1.1 §19 P2)

| Criterion | Result | Evidence |
|---|---|---|
| The reference data import exactly | **Pass** | 18 rows × 3 columns; values equal the CSV parsed independently; types `string`, `string`, `int64`; the XLSX copy gives identical data |
| Originals remain preserved | **Pass** | Raw copy byte-identical; SHA-256 `b2548c91…` matches `prototype_data/README.md`; canonical file never modified |
| Parquet reload produces expected data | **Pass** | Read back with pyarrow and through the reader; reopened in a separate process after save/close |
| Metadata and checksums stored | **Pass** | `raw_files`, `datasets`, `dataset_versions`, `dataset_columns`, `import_operations`, `provenance_events` read directly in tests; manifest lists both files with the database checksums |
| Qt preview without per-cell widgets | **Pass** | `QTableView` + `QAbstractTableModel`; no index widgets; viewport child-widget count unchanged after scrolling 100,000 rows; at most 16,384 rows held as Python objects; real Cocoa display checked from screenshots |
| Import, display, save and reopen with exact counts and matching checksum (PRD) | **Pass** | `test_reference_dataset_survives_save_close_and_process_restart` |

## P2 verification checklist (prompts/P2)

| Required test | Result |
|---|---|
| CSV and XLSX import | Pass (reference CSV, TSV, preamble, semicolon/decimal comma, XLSX, second sheet) |
| Malformed files | Pass (ragged rows, empty file, not a workbook, wrong file type, uncalculated formulas) |
| Encoding | Pass (Latin-1 read as UTF-8 refused with advice; UTF-8 BOM; UTF-16 detected) |
| Delimiters | Pass (comma, tab, semicolon; wrong-delimiter hints) |
| Decimal separators | Pass (`1,5` with comma; `1.5` refused when comma is chosen) |
| Header options | Pass (header row, no header, rows to skip) |
| Duplicate column names | Pass (suggested unique names with warnings; duplicates refused at import; original header kept in metadata) |
| Identifier preservation | Pass (`001` suggested as text and stored as `001`; identifier role with a numeric type refused) |
| Type mismatch | Pass (rows and values listed; nothing written; journal `failed`) |
| Missing-value tokens | Pass (blank and token counts stored separately; tokens suggested only for common markers; censored-looking values never suggested) |
| Empty datasets | Pass (header-only file imports as 0 rows with a warning; empty file refused) |
| Checksum verification | Pass (modified raw file and corrupt or missing Parquet detected; project or dataset not opened) |
| Parquet round-trip | Pass (0.1, 1e-07, 5e-324, max float, -0.0, booleans, quoted line breaks) |
| Version registration | Pass (version 1, immutable by trigger; duplicate dataset names refused; repeat import of the same file stored separately and flagged in the preview) |
| GUI preview | Pass (offscreen dialog and window tests; real display check) |
| Memory behaviour | Pass (bounded row cache; measured peak memory; see below) |
| Interrupted import (PRD §17.3) | Pass (failure injected at 6 stages; cancellation; child process killed mid-import, then detected and cleaned up) |

## Migrations
| Version | File | Content |
|---|---|---|
| 1 | `migrations/001_initial.sql` | PRD v1.1 §11.1 schema minus the ignored `PRAGMA` line |
| 2 | `migrations/002_raw_files_and_import_journal.sql` | `raw_files`; `dataset_versions.raw_file_id` and `size_bytes`; `import_operations` journal; indexes; immutability triggers (ADR-007) |
| 3 | `migrations/003_design_mappings_and_validations.sql` | `design_mappings`, `design_mapping_columns` (composite foreign keys to dataset columns), `design_validations`; triggers for same-experiment assignments, one experiment per dataset and immutable validations (ADR-008) |
| 4 | `migrations/004_analysis_executions.sql` | `analysis_revisions.review_status`, `experiment_id` and `design_validation_id`; `analysis_executions`; `analysis_artifacts`; immutability triggers (ADR-009) |
| 5 | `migrations/005_graphs_and_figures.sql` | Graph and figure names, save counters and links; `image_assets`; `graphic_exports`; triggers that keep a graph tied to its own result (ADR-010) |
| 6 | `migrations/006_data_model_types_and_transformations.sql` | `dataset_column_levels`; `transformations` and `transformation_inputs`; one back-filled record per existing version; every column update refused (ADR-017) |
| 7 | `migrations/007_edit_and_transformation_kinds.sql` | Trigger refusing unknown transformation kinds; adds the six M3 kinds; no data change (ADR-018) |
| 8 | `migrations/008_conditions_unique_per_factor.sql` | `conditions.factor_name`; conditions unique per factor; table rebuilt with foreign keys off, `foreign_key_check` before COMMIT (ADR-019) |

The 001 → 002 → … → 007 upgrade is tested with existing rows, 005 → 006 on a full project built with the current services (ADR-017), 006 → 007 on a real schema-6 project (ADR-018), and 007 → 008 on a real schema-7 project, including a refused upgrade that leaves schema 7 (ADR-019). Upgrades beyond the shipped version are exercised with a test-only migration.

## Data-engine decisions (ADR-003)
- pyarrow handles delimited text, typed conversion, Parquet (zstd, 65,536-row groups) and grid windows. openpyxl reads XLSX.
- Polars was removed and pandas is a development tool only (2026-12-11, ADR-004). Data-engine imports are barred from the domain, application and shared layers by the architecture test.
- Every source is read as text first. Each column is converted only to the user-confirmed type, against explicit patterns; nothing is coerced.

## Performance measurements (single runs, 2026-11-15, Apple M4 16 GiB)
| | CSV 100k rows | CSV 1M rows | XLSX 100k rows |
|---|---:|---:|---:|
| Import | 0.11 s | 0.62 s | 7.4 s |
| Peak process memory after import (74 MiB baseline) | 179 MiB | 432 MiB | 191 MiB |
| Reopen project with checksum verification | 6 ms | 42 ms | 5 ms |
| QTableView jump + repaint, p95 | 9.1 ms | 11.1 ms | 8.9 ms |

Full record: `docs/testing/benchmarks/P2_dataset_benchmark_2026-11-15.md`.

**P5 (2026-12-11, same machine, Qt painting offscreen):** a 100,000-point graph previews in 0.25–0.30 s (target under 2 s) and exports as PDF in 1.3 s. In a 20-object figure, dragging or resizing takes 2.1–2.6 ms a frame at p95 (target under 100 ms). Full record: `docs/testing/benchmarks/P5_graph_benchmark_2026-12-11.md`.

**M6 (2026-12-18, same machine, on battery with Low Power Mode on, single runs):** the first preview of a histogram of 100,000 values takes 0.55 s, and of the largest heatmap (100 × 100 cells, 400 × 400 mm) 0.62 s; the target is under 2 s. That heatmap run peaks at 640 MiB of memory, exports included. The P5 figures above are practically unchanged. Full record: `docs/testing/benchmarks/P5_graph_benchmark_2026-12-18.md`.

**M8 (2026-12-19, same machine, on battery with Low Power Mode on, single runs):** a report of 21 pages (20 graphs, 20 texts of about 400 words) shows its first preview after 3.1 s and a changed text after 0.23 s; the PDF takes 2.4 s. Memory peaks at 522 MiB. The PRD sets no target for reports. The graph and figure results are practically unchanged. Full record: `docs/testing/benchmarks/graph_figure_report_benchmark_2026-12-19.md`.

## Verified functionality (macOS arm64 only)
**P0**
- Package skeleton with layer rules.
- Errors, IDs, logging and configuration.
- Environment checks and command-line interface.
- Minimal Qt window.

**P1**
- Folder projects with SQLite.
- Migrations with backup.
- Read-only integrity inspection.
- Path-containment checks.

**P2**
- New/Open/Close Project in the window (PRD v1.1 §9.2), needed to reach import.
- Import dialog:
  - explicit options;
  - live preview off the GUI thread;
  - column review with names, types, roles, measurement levels and units;
  - background import with progress and cancel.
- Preserved originals with checksums.
- Parquet analytical copies.
- Immutable version records.
- Import provenance.
- Interrupted-import journal and clean-up.
- Read-only virtualised data grid with distinct missing-value display.

**P3**
- Independent-groups experiment design with explicit units, levels, a reference level, assignment records and confirmed independence.
- The user's own unit term and replicate role are recorded with the design.
- Dataset mapping by stable column ID, enforced by the database.
- Design, mapping and data validation with stored results and provenance.
- Experiment › New Design from Dataset… proposes units from the distinct values of the unit-ID column. Columns are preselected only from roles declared at import.
- Design tab: units by level, mapping, validation status and issues, and "Validate again" (runs off the GUI thread).

**P4** (computational gate Verified; scientifically not verified)
- R runtime discovery and checks: version ≥ 4.5 and jsonlite present.
- Isolated `Rscript` process: argument list, own work folder, bounded environment, log files, timeout and cancellation.
- Versioned request and response schemas.
- Exact data transfer through a staged CSV of hexadecimal doubles.
- One-way ANOVA and Tukey HSD in R, with review-only diagnostics.
- 14 distinct failure kinds.
- Immutable revisions, execution records, results and checksummed run files, with review status kept separate.
- Interrupted-run recovery.
- Analysis menu, run dialog with Stop, result view and Run Again.

**Publication defaults (2026-12-11, owner-directed, ADR-012; computational checks pass, scientific review pending):**
- Welch's F test with Games–Howell preselected; classical F with Tukey HSD available.
- η² and ω² effect sizes; draft methods and results text with a list of items for the author.

**P5** (exit gate passed; graphics choices await scientific review)
- Graph tab: three graph types from a stored dataset, with or without an analysis; live preview; draft legend.
- p-values and the overall test taken from the exact stored result; warning and relink when a newer result exists.
- Figure tab: two-panel figures of graphs, images, text and panel labels; select, drag, resize, type exact positions, save and reopen.
- PDF, PNG, SVG and TIFF export with checks, checksums and a lineage file.
- Projects from earlier versions are upgraded after asking, with a backup; unsaved graphs and figures are protected on closing.

**P6** (exit gate passed)
- File › Export Archive…: a checked ZIP copy of the project, listing what was left out.
- File › Import Archive…: every check passes before the project becomes available; nothing is overwritten.
- File › Check Project…: lists problems, recovers an interrupted database write, and puts missing or changed files back by checksum.

**P7** (exit gate passed; comparison only, nothing chosen)
- Tauri 2 spike (`apps/desktop_tauri_spike`) over a new `interfaces` layer: JSON Lines protocol v1.0 with 12 operations (ADR-014).
- Side-by-side measurements of both shells: `docs/testing/P7_SHELL_COMPARISON.md`.
- Display helpers shared by both shells (`domain/reporting.py`, `application/table_window.py`).

**After P4 (2026-11-16, owner-approved):**
- `renv` 1.3.1 installed in the per-user R library; `r-runtime/renv.lock` records R 4.5.2 and jsonlite 2.0.0. Every run records `lock_status` and the R script checksum.
- Numerical centring added to the ANOVA script.
- Real-data survey: 13 of 19 catalogued datasets read after licence checks and loaded into the local, git-ignored project `validation_data/projects/Real-data validation`. As of 2026-12-11 that project holds 25 datasets, 14 valid designs, 13 analyses with 50 revisions, 2 graphs and 1 figure.

## Implemented but not verified
- Windows behaviour of everything above.
- Scientific validity of the one-way ANOVA (real-data checks done, owner review pending), and of Tukey HSD and Games–Howell (no published or certified reference yet).

## Not implemented (by design or later milestones)
- Graphs: densities and overlaid groups in histograms, clustering and linked results in heatmaps, transparency, secondary and symmetric-log axes, free-text annotations (ADR-025).
- Figures: rotation, polygons, snapping and guides, scale bars, image adjustments, resizing a group, copy and paste of objects (ADR-026). Graphs and figures: font choice, undo in the graph editor, browsing earlier versions (ADR-010).
- Time zones, time-only columns, two-digit years and month names in dates (ADR-017).
- Joins and merges, recoding and binning, multi-column formulas, branching dataset histories (ADR-018).
- Per-value censoring states and per-cell missing-value reasons (PRD v1.0 §6.4). Detection and quantification limits are recorded as metadata since M2.
- Per-column missing tokens.
- Merged-cell warnings for XLSX.
- External file links.
- Archives: encryption, signatures, leaving out data files, merging copies, restoring from `backups/` in the window (ADR-013).
- Repeated-measures, mixed, blocked and nested designs (Release 1 "Later"). Paired and two-factor designs are supported since M4 (ADR-019).
- Technical replicates or repeated readings per unit and condition: refused in every design, not averaged. Representing them is an owner decision (ADR-019).
- Follow-up comparisons and a Welch-type alternative for two-way ANOVA (M5 slice 2 runs the omnibus F tests only; ADR-021). Paired designs have the paired t and Wilcoxon signed-rank tests since M5 slice 1 (ADR-020).
- Editing a design or mapping in place (a correction means a new experiment).
- Declaring a design by hand in the GUI. The GUI proposes from a dataset; the API accepts any declared design.
- More than one outcome column in the dialog (the mapping supports several).

## Scientific validation status
P4 reproduces the synthetic reference values and agrees with SciPy, an independent implementation. That is the computational gate only. The one-way ANOVA has since been checked on observed NIST data against certified values, and awaits owner review. Tukey HSD and Games–Howell have only been compared with independent implementations or formulas. None is **scientifically Verified** yet (CLAUDE.md §4.12). P3 checks design consistency and computes no statistics. It was tested on the synthetic reference fixture and its variants only. P2 handles data and does not compute statistics. It was tested only on project-authored synthetic fixtures. Public CSV datasets have since been imported in the real-data survey. No real-world export from instrument software, other Excel versions or other locales has been imported. This is recorded as a gap, not a pass (CLAUDE.md §4.12).

## Known platform differences
- **Windows (not run):**
  - Symbolic-link tests need extra privileges.
  - `os.rename` and `os.replace` behave differently while another program has the file open.
  - Reserved file names (`CON`, `NUL`, …) are replaced in stored raw-file names, but this is tested only on macOS.
- **Case-insensitive filesystems:** since M1 the single-open guard keys on folder identity, so differently cased paths are caught (tested on macOS APFS; ADR-016).
- **Project lock on Windows:** the `msvcrt.locking` branch of `project_lock.py` has not been run.
- **Network or cloud-synced folders:** SQLite locking is unreliable there; projects must be on a local disk.
- **Bundled versions:** SQLite and expat are the versions bundled with the Python build (3.50.4 and 2.8.2 here).

## Open blockers and limitations
- Windows: automatic tests run since 2026-12-21; not yet passed (M9 slice 5).
- **Import memory:** import holds the whole table in memory (about 360 MiB above baseline for 1M × 4 columns). Streaming conversion is a candidate if needed.
- **XLSX speed:** XLSX import is about 70× slower than CSV because the workbook is parsed twice, which is needed to detect uncalculated formulas.
- **Source paths:** `raw_files.source_path` records local absolute paths in the live project. Archives leave them out unless the user chooses otherwise; ADR-013 lists what this does not cover.
- **XML hardening:** `defusedxml` is not needed: tests show that Python's expat 2.8.2 refuses multiplying entities and other files (M9, `docs/testing/SECURITY_REVIEW.md`).
- **Licences:** the notices were compared with the licence files of the packages (M9 slice 4), not by a lawyer. The source is public since 2026-12-21; before a package may be shared, the commit it was built from must be tagged and its source put next to the download, and the list repeated on Windows: `docs/release/LICENCE_CHECKLIST.md`.
- **Git:** published on 2026-12-20, at the owner's request, as the public GitHub repository `sayed6a/PyR-stateplot`. Commit and push only when the owner asks.
- **P7 spike:** development mode only (uses the checkout's `.venv`); `rustfmt` and `clippy` not available in the minimal Rust toolchain, so not run; benchmark taken on battery with Low Power Mode on; UI test automation for Tauri on macOS not tried. See `docs/testing/P7_SHELL_COMPARISON.md` §8.
- **Disk:** the P7 tools and build folders (`.toolchain/`, `src-tauri/target/`, `node_modules/`, about 1.9 GB) were deleted on 2026-12-11 at the owner's request; about 14 GB free. The spike's source and lockfiles remain, so it can be rebuilt after the tools are downloaded again.

## Architecture decisions
| ADR | Status | Decision |
|---|---|---|
| ADR-001 | Accepted with conditions (2026-12-11) | PySide6/Qt Widgets; frozen once the Windows run, packaging prototype and Qt licence review pass |
| ADR-002 | Accepted (prototype); P8 reviewed | Layer rules; R isolated; no `shell=True`; application depends on ports; data engines only in infrastructure |
| ADR-003 | Accepted (prototype); P8 reviewed, dependency proposals pending | pyarrow/openpyxl engines, text-first strict conversion, Parquet layout, virtualised grid; measured performance |
| ADR-004 | Accepted (macOS arm64) | Python 3.13.15; PRD v1.1 §5 pins |
| ADR-005 | Accepted | R 4.5.2, supported R ≥ 4.5 |
| ADR-006 | Accepted (prototype) | Project format v1 |
| ADR-007 | Accepted (prototype) | Raw-file records, import journal, recovery-safe import order, data-file integrity checks |
| ADR-008 | Accepted (prototype) | Declared designs with explicit units and assignments; mapping tables with composite foreign keys (deviates from audit A-3's JSON suggestion); layered validation with stored results |
| ADR-009 | Accepted (prototype) | R protocol 1.0, exact CSV staging, failure kinds, revision and execution records, statistical method definition, recorded tolerance findings |
| ADR-012 | Accepted (prototype) | Publication defaults for one-way comparisons: Welch with Games–Howell preselected, effect sizes, draft manuscript text |
| ADR-010 | Accepted (prototype) | Graphs, figures and exports: specifications without data, results linked by ID and revision, figure layout in mm, checked exports |
| ADR-013 | Accepted (prototype) | Archive format v1, checks before an import is available, recovery, rollback journal kept |
| ADR-011 | Superseded by ADR-015 | All rights reserved during the prototype |
| ADR-015 | Accepted (2026-12-11) | Open source under GPL-3.0-or-later; dependency compatibility; condition 3 of ADR-001 narrowed to a release checklist |
| ADR-014 | Accepted (P7 spike only) | `interfaces` layer, JSON Lines protocol v1.0, least-privilege Tauri host; does not decide the shell |
| ADR-016 | Accepted for M1 (2026-12-12; Windows not run) | Operating-system project lock held by every writing operation; folder identity for the single-open guard; recent-projects list in the data folder |
| ADR-017 | Accepted for M2 (2026-12-12; Windows not run) | Date types in a declared format with a calendar check; declared levels and limits; metadata revisions sharing the data file; a transformation record per version; migration 006 back-fill |
| ADR-019 | Accepted for M4 (2026-12-12; Windows not run) | Paired (same unit, matched units) and two crossed factors; pseudoreplication checks for each design; independent units counted as units or pairs, never rows; one-way ANOVA refuses other designs; migration 008 with the foreign-keys-off rebuild procedure |
| ADR-024 | Accepted for M5 slice 5 (2026-12-18; Windows not run) | Descriptive statistics as a family for every design, missing values counted and stated, no test or standard error; a guided choice of method by 22 fixed, versioned rules that never see a measured value; unsupported structure and outcomes stated; citation gaps recorded |
| ADR-028 | Accepted for M9 slice 3 (2026-12-19; Windows not run) | Tab reaches every control on every system; a focus ring; a key for every command; the window's texts in a gettext catalogue with the English text as key; stored texts of the scientific core stay in English; no translation included |
| ADR-027 | Accepted for M8 (2026-12-19; Windows not run) | Reports as blocks linked to stored results, graphs and figures; no copied numbers; drafts marked and followed up when they change; warnings accepted and printed; PDF through Matplotlib; migration 009; DOCX left for the owner's decision |
| ADR-026 | Accepted for M7 (2026-12-18; Windows not run) | Shapes as figure objects drawn by the export renderer; align, distribute, order, group and lock as pure functions; undo by whole states; figure version 2 only where needed |
| ADR-025 | Accepted for M6 slices 1 to 3 (2026-12-18; Windows not run) | Graph Studio in three slices; scatter and line graphs as specification version 2; regression line and band calculated in R and stored; no hidden aggregation; linked graphs of correlation and one-predictor regression; bars from zero; two factors side by side; one line for each pair; suitable graph types for each analysis; histograms and heatmaps without hidden aggregation; reference lines marked as entered by hand; specification version 3 |
| ADR-023 | Accepted for M5 slice 4 (2026-12-18; Windows not run) | Measured-variables design (no groups, no migration); Pearson and Spearman correlation and linear regression as two families; missing values refused or left out by a recorded choice; Spearman exact for n ≤ 9, approximate p-values limited to "< 0.001"; dependent predictors never dropped; grouped designs refused; no graph links yet; citation gaps recorded |
| ADR-022 | Accepted for M5 slice 3 (2026-12-13; Windows not run) | Dunnett as a one-way post-hoc option (equal variances, control = reference level, two-sided), computed by a deterministic integral and cross-checked by `mvtnorm`; Kruskal–Wallis as a fourth family with Dunn's z (Holm) and ε²; two levels refused (Mann–Whitney); Kruskal–Wallis results not drawn as means; citation gaps recorded |
| ADR-021 | Accepted for M5 slice 2 (2026-12-12; Windows not run) | Two-way ANOVA as a third family; Type II preselected, Type III optional, chosen before the run; at least two units per combination; partial η² with noncentral-F intervals; two-way results not drawn as one-factor graphs; Brown–Forsythe marked not computed when undefined (also one-way); citation gaps recorded |
| ADR-020 | Accepted for M5 slice 1 (2026-12-12; Windows not run) | Method families in analysis records; Welch/Student/Mann–Whitney and paired t/Wilcoxon in R; refusals by design; the incomplete-pair policy chosen before the run and recorded; paired results not drawn as independent means; citation gaps recorded |
| ADR-018 | Accepted for M3 (2026-12-12; Windows not run) | Cell edits and transformations as derived versions with one record each; exact conversions and refusals instead of made-up values; reproduction from records with a 1e-12 relative tolerance; quality checks that only report; migration 007 |

## Next permitted milestone
**M9 slices 1 to 4 (2026-12-20):** see the table at the top. Slice 5 is next and needs the owner. Slice 4 decisions of the owner (2026-12-20): the first release is version 0.1.0; the author's name and address are confirmed; no DOI is registered. Owner review wanted for slice 3: working with the keyboard in the visible window, and the reading of "separate UI strings from code" in ADR-028. Still needed from the owner for the release candidate: a Windows computer or a repository host for the automatic tests; an Apple Developer account and a Windows signing arrangement; an application identifier and an icon; the scientific review of M5 to M8.

M5's slices are all implemented on macOS (exit gate: each method passes reference tests and a real-data case, or the gap is recorded). Before M5 is closed: the owner's review, and the open decisions below. **M6** was started on 2026-12-18 at the owner's request, before that review. Release 1 scope and milestone order approved 2026-12-11.

**M6 slice 1 (2026-12-18):** see ADR-025, `docs/testing/README.md` and `docs/research/real_data_validation/REPORT.md`. Windows not run; not yet tried by the owner in the window. Owner review wanted: showing the confidence band of the fitted mean and not a prediction band; refusing a line graph with several values at one position; refusing a linked graph of a regression with several predictors; drawing the fitted line under the points.

**M6 slice 2 (2026-12-18):** see ADR-025 (Decisions 7 to 10). Windows not run; not yet tried by the owner in the window. Owner review wanted: refusing a logarithmic or cut axis for bars; at most four levels side by side; no condition means on the graph of paired values; only a note, and not a refusal, when means are drawn after a Mann–Whitney test.

**M8 (2026-12-19):** see ADR-027. Windows not run; not yet tried by the owner in the window. Owner review wanted: the wording of the draft lines; a report shows the current state of a saved graph or figure, while results stay at the linked revision; a figure too large for the page is refused and not scaled.

**M7 (2026-12-18):** see ADR-026. Windows not run; not yet tried by the owner in the window. Owner review wanted: one object aligns to the page and several to each other; groups do not nest; undo reaches back beyond a save; a filled shape over data warns but is allowed.

**M6 slice 3 (2026-12-18):** see ADR-025 (Decisions 11 to 13). Windows not run; not yet tried by the owner in the window. Owner review wanted: the automatic bin width (nearest convenient number since the owner's decision of 2026-12-18); the note below 20 values; refusing logarithmic histograms; Cividis as the default scale; the 3:1 contrast warning; stopping a heatmap whose names or numbers do not fit.

**M5 slice 5 (2026-12-18):** see ADR-024, `docs/testing/README.md` and `docs/research/real_data_validation/REPORT.md`. Windows not run; not yet tried by the owner in the window. Owner review wanted: the rule table in ADR-024; describing data that have missing values, while the tests refuse them; leaving out the standard error. NIST's certified univariate sets were fetched with the owner's approval and all nine meet the criterion.

**M5 slice 4 (2026-12-18):** see ADR-023, `docs/testing/README.md` and `docs/research/real_data_validation/REPORT.md`. Windows not run; not yet tried by the owner in the window. The NIST StRD linear-regression sets were fetched with the owner's approval (REPORT.md, certified reference). Owner review wanted: whether refusing NIST's Filip set (nearly collinear predictors) is an acceptable limit; refusing correlation on grouped designs; showing approximate Spearman p-values below 0.001 only as a limit; unadjusted coefficient tests.

**M5 slice 3 (2026-12-13):** see ADR-022, `docs/testing/README.md` and `docs/research/real_data_validation/REPORT.md`. Windows not run; not yet tried by the owner in the window. Owner review wanted: Dunn's test with Holm as the Kruskal–Wallis follow-up; computing Dunnett by integral with `mvtnorm` as a cross-check rather than the reported value; refusing Kruskal–Wallis on two groups; refusing Kruskal–Wallis graphs. The owner asked on 2026-12-13 to keep the transcribed example data: they are in the git-ignored `validation_data/sources/published-examples/` (with a provenance README), never committed, because the papers' catalogue entries say not to copy their tables into the repository. Owner review wanted also for the exact Kruskal–Wallis limit (10 million assignments) and the one-sided Dunnett direction choice.

**M5 slice 2 (2026-12-12):** see ADR-021, `docs/testing/README.md` and `docs/research/real_data_validation/REPORT.md`. Windows not run; not yet tried by the owner in the window. Owner review wanted: the Type II preselection.

**M5 slice 1 (2026-12-12):** see ADR-020, `docs/testing/README.md` and `docs/research/real_data_validation/REPORT.md`. Windows not run; not yet tried by the owner in the window. Owner decision pending: technical replicates (ADR-019). (`mvtnorm` for Dunnett was approved and installed on 2026-12-12; used since slice 3.)

**M4 (2026-12-12):** see ADR-019 and `docs/testing/README.md`. Windows not run; not yet tried by the owner in the window. Open owner decision: whether to represent technical replicates (ADR-019, Limitations).

**M3 (2026-12-12):** see ADR-018 and `docs/testing/README.md`. Windows not run; not yet tried by the owner in the window.

**M2 (2026-12-12):** see ADR-017 and `docs/testing/README.md`. Windows not run.

**M1 (2026-12-12):** see ADR-016 and `docs/testing/README.md`. Windows not run.

**ADR-001 conditions (M0, parked):**
- **Windows run:** **partly met 2026-12-22.** The whole test suite passes on Windows (run 51059074473, commit `5586876`: 1886 passed, 30 skipped as POSIX-only), after four runs that found and fixed real faults (M9 slice 5). Not yet shown: Windows 11 itself (GitHub's machine runs Windows Server 2025, build 26100), the window on a real display, benchmarks on Windows.
- **Packaging prototype:** **partial**, `docs/testing/PACKAGING_PROTOTYPE_MACOS.md` and, since 2026-12-22, `docs/testing/PACKAGING_WINDOWS.md`: the Windows package builds on a clean GitHub machine, its files match, its environment check passes and the frozen smoke test passes all 59 checks with numbers identical to the checkout. Not shown on Windows: the window of the package, finding R without `PATH`, an installer and a signature.
  - **Done:** PyInstaller 6.22.3 builds a 250 MB app (104.5 MB as a compressed disk image). It starts through LaunchServices in about 1.1 s once Matplotlib's font cache exists. A frozen build reproduces the reference ANOVA (F = 61, p within 1e-12) and exports PDF, PNG, SVG and TIFF; the PNG and PDF are byte-identical to the development ones.
  - **Three packaging bugs found and fixed:** Qt version metadata missing; a 16 s start at every launch (Matplotlib cache); PDF and SVG export missing from the frozen build.
  - **Not done:** Developer ID signing and notarisation (needs an Apple Developer account), a clean machine, a Windows installer, the release bundle identifier and icon.
  - **Finding R from Finder: done 2026-12-12** (owner approval; ADR-009 amendment). Search order: `PYR_STATEPLOT_RSCRIPT`, the path saved in the new Settings dialog (File › Settings…, the app menu on macOS), `PATH`, then the standard install locations. The status bar says where R was found. With a stripped environment (`env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin`) the packaged app found R in a standard location, and the frozen smoke test passed. Windows and Linux locations are tested with fake folders only. The product owner tried the Settings dialog in the development app on 2026-12-12 and confirmed it works.
  - **Lock files bundled: done 2026-12-12.** `renv.lock` and `uv.lock` are in the app's `environment/` folder; packaged runs record "matches renv.lock", and archives include both files.
- **Qt licence checklist:** prepared on 2026-12-20, **not passed** (`docs/release/LICENCE_CHECKLIST.md`). Since 2026-12-22 nothing is open; the source of the exact build is attached at the release, and Windows is not checked.

Still open from earlier milestones: scientific review of ADR-010, ADR-012 and `REPORT.md`; a published Tukey, Games–Howell or Dunn reference; the two printed ANOVA F values in Kruskal and Wallis (1952) that are not reproduced (p agrees); citation gaps for Dunn (1964), ε² and the Dunnett product-correlation reduction (ADR-022).

Owner decisions from P4 (2026-11-16): OD-5 confirmed for P4; `renv` install and R package lock approved; reading the catalogued datasets and loading those that fit the available tools approved (see `docs/research/real_data_validation/`).

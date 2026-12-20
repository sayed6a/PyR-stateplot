# ADR-009 — R protocol 1.0, analysis records and the one-way ANOVA method

- **Status:** Accepted for the prototype
- **Date:** 2026-11-16
- **Owners:** Engineering (statistical choices to be reviewed by the product owner)
- **Related requirements:** PRD v1.1 §13, §17, §19 P4, §20; PRD v1.0 §9, §13; `prompts/P4`; CLAUDE.md §4.5–4.7, §4.9–4.12; audit A-4, A-6, A-11 to A-17; ADR-005

## Context
P4 runs the reference one-way ANOVA and Tukey HSD in a separate `Rscript` process. It must persist a traceable, immutable record of every attempt, keep the GUI responsive, and keep execution status separate from scientific review. R's `arrow` package is not installed, and `renv` is not installed either (ENVIRONMENT_AUDIT).

## Decision

### Statistical method (documented exactly; computed only by R)
- **Model.** Fixed-effects one-way ANOVA, `response ~ group`, ordinary least squares with `stats::aov`, using the classical F test, which assumes equal variances. The data have one row per experimental unit. Group levels follow the design's order, with the reference level first.
- **Comparison family.** `stats::TukeyHSD` at family-wise confidence level 1 − alpha. It covers all k(k−1)/2 pairwise differences of group means and uses the Tukey–Kramer adjustment when group sizes differ (kramer-1956; conservative per hayter-1984). Every comparison reports `estimate = mean(group_b) − mean(group_a)`, with both groups named explicitly (A-15). R checks the contrast order and stops if it is unexpected.
- **Diagnostics** (owner-approved scope for A-17). These are review information, never gates. The method is never switched on their results (rasch-2011, zimmerman-2004).
  - Shapiro–Wilk on the model residuals (shapiro-wilk-1965).
  - Brown–Forsythe: an ANOVA of the absolute deviations from the group medians, in base R (brown-forsythe-1974). On the reference data it matched `car::leveneTest(center = median)` (both F = 0), and it is cross-checked against SciPy's `levene(center='median')`.
  - The ratio of the largest to the smallest group SD.
- **Refused inputs.** The analysis refuses, without dropping or altering any value:
  - missing outcomes (complete-case analysis is not implemented);
  - non-finite or non-numeric outcomes, and integers beyond 2^53;
  - empty groups, or groups with a single unit;
  - missing, unknown or duplicated unit or group values;
  - no within-group variation;
  - a design whose latest stored validation is `invalid`.

  Each is checked twice: in Python before anything is stored, and again in R.
- **Settings.** `alpha` sets the Tukey confidence level, and the reference level sets the factor order (A-14).

### Protocol 1.0 (PRD §13; schemas in `infrastructure/statistics/schemas.py`)
- **Request.** `operation`, the paths and the column names, plus `settings.alpha`, `posthoc`, `reference_level` and the ordered `levels`. Validated with Pydantic before it is written.
- **Response.** The §13.3 shape (A-11), with `group_summaries` as an array of records (A-12), explicit `diagnostics`, `warnings` and `environment` (R version, platform, `stats` and `jsonlite` versions), and a `model` block. Unknown fields are rejected and numbers must be finite.
- **Status codes.** R writes its result to a temporary file, renames it into place, and exits with a status code:

  | Exit code | Meaning |
  |---|---|
  | 0 | Completed |
  | 1 | Analysis refused (a `failed` result is still written) |
  | 2 | Unusable request (no output file; audit A-16) |
- **Data transfer** (A-13). A staged CSV in the run's work folder, one row per unit. The response column is written as C99 hexadecimal doubles, so R reads exactly the stored bits; this is tested, including subnormals and −0. R writes the JSON with 17 significant digits, which round-trips doubles. No data array is sent as JSON.
- **Exit status is not trusted.** A run counts as successful only when the output file exists, parses and matches the schema, echoes the request identifiers, and is consistent with what was sent (counts, degrees of freedom, contrast pairs, p-values in [0, 1], estimates inside their intervals, confidence level matching alpha).

### Process isolation (`r_process.py`)
- R is found in a fixed search order (amended 2026-12-12, see below; originally only `PYR_STATEPLOT_RSCRIPT` or `PATH`). Its version must be at least 4.5 (ADR-005), and `jsonlite` must be present.
- R is started from an argument list, never `shell=True`. The working directory is a fresh temporary folder, which `TMPDIR` also points to.
- The environment is an allow-list: HOME, PATH, locale and the `R_LIBS*` variables. A test checks that other variables do not reach R.
- stdout and stderr go to log files.
- On timeout (120 s by default) or cancellation, the process group is sent SIGTERM, then SIGKILL.

### Failure states (PRD §13.4), all distinct
`r_not_found`, `unsupported_r_version`, `package_missing`, `input_missing`, `invalid_dataset`, `invalid_configuration`, `timeout`, `process_failed`, `output_missing`, `output_malformed`, `schema_invalid`, `analysis_failed`, `cancelled` and `interrupted`. Execution status is one of `completed`, `completed_with_warnings`, `failed`, `cancelled` or `timed_out`. A failure is never stored as a result.

### Records (migration 004)
- **Revisions.** `analysis_revisions` stores the immutable configuration, dataset version, experiment and the design validation it relied on. Its `execution_status` can change only from `running`. `review_status` is separate (A-4) and starts as `not_reviewed`. Re-running creates a new revision.
- **Execution records.** `analysis_executions` holds one record per revision: status, failure kind, engine and version, runtime and package versions, exit code, timings and error (A-6).
- **Files.** `analysis_artifacts` lists the request, staged input, response, stdout and stderr, copied to `analyses/results/<execution_id>/` with SHA-256. They are registered with the project's integrity checks and listed in the manifest.
- **Results.** `analysis_results` holds the validated result. Results, artifacts and finished executions are immutable (triggers).
- **Order of writing.** The revision and a `running` execution are recorded *before* R starts. After the run, the files and the final state are recorded in one transaction. Temporary files are deleted only afterwards.
- **Interruption.** A run interrupted by a crash is reported by inspection and recorded as `interrupted` on the next open.
- **Provenance events.** `analysis.started`, `analysis.executed`, `analysis.interrupted`.

### GUI
- **Run dialog.** Analysis › Run One-way ANOVA… shows the method text, the R runtime check and the input checks. The run happens on a worker thread with a Stop button.
- **Analysis tab.** Shows the execution status and "not reviewed", the F test, the groups, the Tukey comparisons, the diagnostics labelled as review information, R warnings, and the provenance (R version, packages, executable, run files).
- **Run Again** creates a new revision.

## Evidence (macOS arm64, R 4.5.2, jsonlite 2.0.0, 2026-11-16)
- **Reference values.** Real R reproduces `prototype_data/reference_groups_expected.json` within the tolerances declared in `tests/integration/test_r_reference.py`. Counts and degrees of freedom are exact; F, means and SDs within absolute 1e-10; p-values within absolute 1e-12; the Tukey half-width 2.120825561 within 1e-9.
- **Independent SciPy cross-checks** pass: F, p, Tukey estimates, p-values and intervals, Shapiro–Wilk, Brown–Forsythe, and the unequal-n Tukey–Kramer case. Two tolerances declared in advance failed and were changed only after investigation; both changes are recorded in the test file:
  1. **Tukey intervals.** R's interval bound 2.879174439385847 against SciPy's 2.8791744198006035. R documents that `qtukey` "will be accurate to the 4th decimal place". R's quantile gives coverage 0.9499999977 under both CDFs, which agree to about 5e-13. The intervals are now compared at 1e-7, and their implied coverage is tested against 0.95 at 1e-8.
  2. **Smallest Tukey p-value.** R 3.926658231900859e-08 against SciPy 3.925637870327847e-08: 1.0e-11 absolute, 2.6e-4 relative. Which is more accurate in this far tail is not established. The comparison is now made at the larger of 1e-10 absolute and 1e-6 relative.
- **Failure paths.** All 14 failure kinds are tested: 13 with a fake `Rscript` or a stub engine, and `interrupted` through the service's recovery. The R-side refusals are tested with the real R.
- **Persistence, immutability and reopening.** Tested, including reopening in a separate process.
- **GUI responsiveness.** A 50 ms timer kept firing with gaps under 0.5 s during a 1.5 s run.

## Consequences and limitations
- **Not scientifically validated yet.** This is the deterministic computational gate only. No real-data scientific validation (PRD v1.0 §19.2) has been done, because no external dataset has been approved. The analysis must not be called scientifically Verified.
- **R packages are not locked.** There is no `renv.lock`; `renv` is not installed. Each run records the R version, platform, package versions and library paths instead. A locked R environment is an owner decision (installation needed).
- **Tukey interval precision.** It is limited by R's `qtukey` (about 1e-8 for the reference). This is recorded in each stored configuration (`posthoc_precision_note`).
- **Windows.** Not run. Killing a process group works differently there: `CREATE_NEW_PROCESS_GROUP` plus `kill`, with no tree kill.
- **Size of stored inputs.** The staged input is copied into the project for every run, which grows with dataset size.
- **Not implemented** (none was planned for P4): Welch ANOVA, other post-hoc families, complete-case or imputation options, and review workflow actions.

## Revisit triggers
- Real-data validation case approved.
- `renv` decision.
- P5: graph annotations must reference a stored analysis revision.
- P8: Arrow transfer instead of CSV.

## Amendment — 2026-11-16 (after the real-data survey)
- **Numerical centring.** The R script fits `aov` to `response − mean(response)`. In exact arithmetic this changes no statistic: sums of squares, F, p, Tukey differences and intervals, residuals and SDs are all shift-invariant, and group means are computed from the original values. It removes cancellation for data with many constant leading digits.
  - On NIST StRD SmLs07–09, agreement with the exact ANOVA of the stored doubles rose from 4.8–7.2 to 13.8–15 significant digits.
  - Agreement with NIST's decimal certified values stays at LRE ≈ 4.0. That is the ceiling set by representing those inputs as 64-bit floats, not a property of the method.
  - The project-chosen criterion (LRE ≥ 6 against certified) is therefore not met for SmLs07–09. Precision beyond 64-bit input is an open design item.
  - Evidence: `docs/research/real_data_validation/REPORT.md`, and `tests/integration/test_r_reference.py::test_many_constant_leading_digits_keep_accuracy`.
- **Protocol 1.0 response.** `model.centring` reports the constant used.
- **Run records.** Each execution records the SHA-256 of the R script (`runtime.script_sha256`) and whether the R found matches `r-runtime/renv.lock` (`runtime.lock_status`). The lockfile, written by renv 1.3.1, records R 4.5.2 and jsonlite 2.0.0 (owner approval 2026-11-16).
- **Status.**
  - The one-way ANOVA F test has been run on observed real data (NIST SiRstv and AtmWtAg) against certified values, reaching the 64-bit ceiling (LRE 13.1 and 10.2), and awaits scientific review.
  - Tukey HSD agrees with an independent implementation on real data (PlantGrowth), but no published or certified Tukey reference has been accessed.


## Amendment — 2026-12-12 (finding R outside a terminal; M0 packaging)
- **Problem.** An app opened from Finder (or the Windows Start menu) gets a short `PATH` (`/usr/bin:/bin:/usr/sbin:/sbin` on macOS) that does not contain R. The packaged prototype therefore could not run any analysis unless `PYR_STATEPLOT_RSCRIPT` was set (`docs/testing/PACKAGING_PROTOTYPE_MACOS.md`).
- **Decision.** The rule "R is found through `PYR_STATEPLOT_RSCRIPT` or `PATH`; its path is never guessed" is replaced by a fixed, documented search order (`bootstrap/dependency_check.py::locate_rscript`):
  1. `PYR_STATEPLOT_RSCRIPT`;
  2. the path saved in **Settings** (`settings.json` in the application data folder, schema version 1, written atomically);
  3. `PATH`;
  4. the standard install locations:
     - macOS: `/opt/homebrew/bin`, `/usr/local/bin`, `/Library/Frameworks/R.framework/Resources/bin`, `/opt/local/bin`;
     - Windows: `R\R-*\bin` and `bin\x64` under `ProgramW6432`, `ProgramFiles`, `ProgramFiles(x86)` and `LOCALAPPDATA\Programs`, in that folder order, newest release first within each folder;
     - Linux: `/usr/bin`, `/usr/local/bin`, then `/opt/R/*/bin`, newest first.
- **What keeps this traceable.**
  - The search is deterministic and needs an executable file; nothing is downloaded or installed.
  - The executable path, version, packages and lock status are still recorded with every run (`runtime.executable`), so a result always says which R produced it.
  - The status bar and the Settings dialog say where R was found ("found on PATH", "chosen in Settings", "found in a standard install location").
  - An explicit choice (environment variable or Settings) whose file is missing is reported, never replaced by another R. An unreadable settings file stops the search with a message for the same reason.
- **No restart needed.** `REngine` accepts a resolver; it is asked again whenever the runtime check is refreshed, which the window does after Settings are saved.
- **Lock files in the packaged app.** The PyInstaller spec copies `r-runtime/renv.lock` and `uv.lock` into the bundle's `environment/` folder, where `bootstrap/services.py::environment_file` finds them when frozen. Runs from the packaged app can therefore record `matches renv.lock`, and archives include both files.
- **Limitations.** The Windows and Linux locations are tested with fake folders only; they have not been run on those systems. If several R installations exist, the first in the order above wins; the user can pin one in Settings.
- **Tests.** `tests/unit/test_r_discovery.py`, `tests/unit/test_environment_files.py`, `tests/integration/test_r_engine.py::test_a_resolver_is_asked_again_when_the_check_is_refreshed`, `tests/ui/test_settings_dialog.py`.

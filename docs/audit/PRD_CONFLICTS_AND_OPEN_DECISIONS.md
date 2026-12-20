# PRD conflicts, ambiguities and open decisions

- **Audit date:** 2026-11-13
- **Documents compared:** PRD v1.0, PRD v1.1, `CLAUDE.md`, `MASTER_PROMPT.md`, `prompts/00` and `P0`–`P8`.
- Nothing here has been resolved by the audit. Each item states a recommendation; the product owner decides.

## 1. Decisions needed before P0 starts

| ID | Decision | Why it blocks | Recommendation |
|---|---|---|---|
| OD-1 | **Product and package name.** The working folder and the owner's wording said "Pyr plotstate"; both PRDs said "Scientific Analysis Studio" with package `scientific_studio` and command `scientific-studio`. | The name is baked into `pyproject.toml`, the import path, the entry point and the window title in P0. | **RESOLVED 2026-11-13 by the product owner: the product is named "PyR stateplot".** Applied to the root copies of `CLAUDE.md`, `MASTER_PROMPT.md`, both PRDs and the prompts. Derived identifiers (chosen by the engineer, open to correction): display name `PyR stateplot`, distribution and command `pyr-stateplot`, Python package `pyr_stateplot`. The PRD file names keep `Scientific_Analysis_Studio` so that existing path references stay valid; the copies under `prompt/` are the unrenamed originals. |
| OD-2 | **Python version.** PRD v1.1 §4.3 pins 3.14.10. Installed: 3.14.7 and 3.13.15. | `.python-version` and the lockfile are created in P0. | Let uv install a managed 3.14.10 (about 100 MB, no change to system Pythons). If the download is not wanted, use 3.14.7 and record it in an ADR. |
| OD-3 | **R version.** PRD v1.1 §4.4 pins R 4.6.2. Installed: 4.5.2, which reproduces every reference value (see `ENVIRONMENT_AUDIT.md` §3). | P0 must show "R detected or a clear setup warning"; P4 has an "unsupported R version" failure state, which needs a defined supported range. | Do not upgrade R now. Define the supported range as R ≥ 4.5 for the prototype, record the actual version in every result, and write an ADR noting the deviation from the 4.6.2 pin. Upgrade later if the owner prefers exact conformance. |
| OD-4 | **Git and remote.** The folder is not a Git repository and has no remote. | A committed lockfile, CI and the Windows half of the P0 gate all depend on it. | `git init` at the start of P0 (local, reversible). Create a private GitHub repository when the owner is ready; until then Windows CI is `NOT RUN`. No commits or pushes without being asked. |
| OD-5 | **P0 exit gate wording.** PRD v1.1 §19 P0: "the app launches on **both** target OSes … CI runs the same smoke tests." `prompts/P0`: passes when the app launches "on the **available reference platform**" with cross-platform status explicit. | With no Windows host and no CI remote, the PRD wording cannot be met; the prompt wording can. | Accept the prompt wording for P0, with P0 reported as "Verified on macOS arm64; Windows NOT RUN". This is a documented exception under `MASTER_PROMPT.md`, and needs the owner's explicit agreement. |
| OD-6 | **Licence of the project itself.** PRD v1.1 §7 lists a `LICENSE` file; neither PRD says which licence. PySide6 is LGPLv3/GPLv3/commercial (§5.4). | P0 creates `LICENSE` and `THIRD_PARTY_NOTICES.md`. | Leave the repository proprietary/unlicensed ("all rights reserved", no `LICENSE` grant) during the prototype and record the Qt licence review as open. Choosing a licence is a business decision for the owner. |
| OD-7 | **The `prompt/` folder** now duplicates the root copies. | Two editable copies of the PRDs invite divergence. | Owner deletes `prompt/` or it is added to `.gitignore` in P0. The audit left it untouched. |

## 2. Conflicts between PRD v1.0 and PRD v1.1

| ID | Conflict | Sections | Consequence | Recommendation |
|---|---|---|---|---|
| C-1 | **Raster export format.** v1.0 requires the prototype to "Export PDF and TIFF". v1.1 requires PDF and PNG, with SVG and TIFF tested only "if the selected renderers support them". | v1.0 §22 step 10; v1.1 §1 step 13, §14.3, P5 | Decides the P5 acceptance test. | Follow v1.1 (PDF + PNG mandatory). Attempt TIFF and SVG in P5 and report the result, since v1.0 §11.5 makes all four mandatory for the MVP. ADR at P5. |
| C-2 | **Depth of the Tauri candidate.** v1.0 says build "two equivalent vertical slices" and lists 12 steps both must perform. v1.1 defines a thin spike: project open, dataset preview, R round trip, simple graph preview, benchmarks "where practical". `prompts/P7` repeats the thin scope and, in the same file, says "Implement equivalent scope" and not to compare against "an intentionally incomplete shell". | v1.0 §22; v1.1 §2.1, §3.1, P7; `prompts/P7` | The architecture comparison in P8 will rest on an unequal comparison: no figure composition, import or export on the Tauri side. | Follow v1.1 (thin spike), and state in the P8 ADR exactly which criteria were not compared like-for-like. If figure editing is the deciding factor, the owner may need to authorise a small Tauri canvas test. |
| C-3 | **Project folder layout.** Names differ: `graphs/exported` vs `graphs/exports`; `figures/{projects,publication,assets,exported}` vs `figures/{documents,exports}`; `provenance/environments` vs top-level `environments/R`; v1.0 also has `data/derived`, `data/external`, `data/metadata`, `experiments/`, `scripts/`, `assets/`, `backups/`. | v1.0 §15.1; v1.1 §10 | Folder names become part of project format version 1. Changing them later needs a project-format migration. | Use the v1.1 layout for format version 1, create directories lazily, and record the choice in an ADR in P1. |
| C-4 | **Milestone naming.** v1.0 uses M0–M12 for the product; v1.1 uses P0–P8 for the prototype, but v1.1 §9.1 says "Do not build every module screen in M0". | v1.0 §21; v1.1 §9.1, §19 | Minor; risk of reading "M0" as the product milestone. | Read "M0" in v1.1 §9.1 as "P0". Use P-numbers for prototype work everywhere. |
| C-5 | **Report generation.** v1.0's acceptance scenario includes generating a report; v1.1 excludes a report editor and has no report step. | v1.0 §20 step 12; v1.1 §2.2 | Not a true conflict (MVP versus prototype), but the prototype will not exercise the report link in the provenance chain. | No report in the prototype. Note it as untested evidence in P8. |
| C-6 | **Schema breadth.** v1.0 lists 48 tables including `dataset_files`, `environment_manifests`, `execution_records`, `analysis_diagnostics`, `file_assets`. v1.1 defines 16 tables and says it is "intentionally limited". | v1.0 §15.3; v1.1 §11 | Not a conflict in intent, but the reduced schema leaves gaps that the prototype workflow itself needs. See section 3, A-1 to A-6. | Follow v1.1 and add only what a milestone demonstrably needs, each through a new numbered migration and an ADR. |

## 3. Ambiguities and gaps inside PRD v1.1

### Schema (§11)

| ID | Issue | Affects | Recommendation |
|---|---|---|---|
| A-1 | **No place to record the preserved original file.** `dataset_versions` has one `relative_path` and one `sha256`, which describe the Parquet copy. The raw CSV/XLSX in `data/raw` needs its own path, size and checksum (CLAUDE.md integrity rule 1; P2 gate "matching checksum"). | P2 | Add a small managed-file table (or raw-file columns) in a P2 migration. Decide by ADR. |
| A-2 | **No import journal.** §15.1 requires "a recovery journal or staged-import record" for interrupted imports; the schema has none. | P2, P6 | Add a staged-operation table or an on-disk journal in P2. |
| A-3 | **No dataset-to-design mapping.** P3 requires mapping dataset rows/columns to experimental units and conditions, but no table links `datasets` or `dataset_columns` to `experimental_units`/`conditions`. Only `experiments.configuration_json` is available. | P3 | Start with a versioned, schema-validated mapping in `configuration_json`; add tables only if validation queries need them. |
| A-4 | **Scientific review status is missing.** `analysis_revisions.execution_status` exists, but CLAUDE.md rule 6 and v1.0 §9.7 require execution status and scientific review status to be separate. | P4 | Add a `review_status` column in the P4 migration. |
| A-5 | **Figure-to-graph link is not enforced.** `figure_objects.source_reference` is free text, so the database cannot guarantee that a panel points at an existing graph. P5 requires panels to "remain linked to their source graph objects". | P5, P6 | Either a nullable `graph_id` foreign key, or enforcement in the integrity checker. Decide in P5. |
| A-6 | **Engine and runtime versions** are required on every result (CLAUDE.md rule 5) but have no column; they would live only inside `result_json`. `analysis_results` also has no link to the log file. | P4 | Acceptable inside a validated `result_json` for the prototype; state it explicitly in the P4 ADR. |
| A-7 | **`PRAGMA foreign_keys = ON` is the first line of the migration.** SQLite ignores this pragma inside a transaction, and §11.2 says migrations run in a transaction. | P1 | Set the pragma on the connection, outside the migration transaction, and verify it with `PRAGMA foreign_keys` after connect. |
| A-8 | **`project.json` and the `projects` table duplicate** name, description and timestamps, with no stated source of truth. | P1 | SQLite is authoritative; `project.json` is a small identity/version file rewritten on save. Record in the P1 ADR. |
| A-9 | **WAL mode** is allowed only "if the backup/checkpoint workflow is implemented correctly", which is P6. | P1, P6 | Use the default rollback journal in P1; revisit WAL in P6 with evidence. |
| A-10 | `graphs` has no `name`; `figures` and `graphs` have no `updated_at`; no revision concept for graphs although v1.0 §10.6 needs stale-annotation detection. | P5 | Minimal additions in the P5 migration. |

### R contract (§13)

| ID | Issue | Recommendation |
|---|---|---|
| A-11 | **Example response and example script disagree.** §13.3 shows `environment: {engine, r_version, packages}` and a `diagnostics` array. The §13.5 script emits `environment: {R: <version string>, packages}` and no `diagnostics`. | The Pydantic schema is the contract. Write the script to the §13.3 shape; emit `diagnostics` as an explicit list. |
| A-12 | **`group_summaries` shape.** §13.3 shows an array; the script builds a named list, which serialises as a JSON object keyed by group name. | Use an array of records with an explicit `group` field, so order and names are unambiguous. |
| A-13 | **R reads CSV, the project stores Parquet.** The script uses `read.csv(input_data_path)`; the analytical copy is Parquet; R `arrow` is not installed. §22 lists this as an open decision. | For the prototype, Python writes a per-analysis staging CSV from the Parquet version and records its checksum. Full-precision round-trip must be tested. Revisit Arrow transfer in P8. |
| A-14 | **`settings.alpha` and `settings.reference_level` are in the request but unused** by the script (TukeyHSD is called with defaults, factor levels are alphabetical). | Pass `conf.level = 1 - alpha` to `TukeyHSD`, and apply `reference_level` with `relevel`, or remove the fields from protocol 1.0. Unused settings in a stored configuration misrepresent what was run. |
| A-15 | **Contrast names are parsed from strings.** `Treatment_B-Treatment_A` is split on `-`; a group label containing a hyphen would be mis-parsed. | Have R emit `group_a` and `group_b` as separate fields from the factor levels, not from the row name. |
| A-16 | **No result file when the request itself is unreadable.** The script stops before the `tryCatch` if the JSON is malformed or fields are missing, so the adapter sees a non-zero exit and no output. | That is a legitimate distinct failure state (§13.4 "output file missing"); the adapter must map it, and a test must cover it. |
| A-17 | **Diagnostics content is unspecified.** v1.0 §9.6 and §20 step 8 require diagnostics and warnings; v1.1 gives an empty array. | For the prototype, return residual-based checks computed in R (for example Levene/Bartlett or Shapiro–Wilk on residuals) labelled as "review" information, never as pass/fail gates. Confirm scope with the owner at P4. |

### Other

| ID | Issue | Sections | Recommendation |
|---|---|---|---|
| A-18 | **Grid editing.** The UI test list says the grid "displays **and edits** the fixture", while P2 delivers a "basic Qt data grid", dataset versions are immutable, and `prompts/P2` asks for a "read-only preview" where "editing can be limited". | §17.4, §19 P2; `prompts/P2` | Read-only grid in P2, following the prompt. Editing would need a derived-version workflow, which is out of prototype scope unless the owner asks for it. |
| A-25 | **TSV.** `prompts/P2` asks for "CSV/TSV import"; v1.1 lists CSV and XLSX only (TSV is an MVP item in v1.0 §8.4). | v1.1 §2.1, §19 P2; `prompts/P2` | TSV comes almost free with an explicit delimiter option. Include it in P2 with its own test. |
| A-26 | **P8 refers to weights that do not exist.** `prompts/P8` says to evaluate "against the weights in PRD v1.1 section 3"; §3.4 lists criteria with no weights. | v1.1 §3.4; `prompts/P8` | Owner sets the weights before P7 results are known, so the scoring cannot be fitted to the outcome. |
| A-19 | **Navigation sidebar.** §9.1 lists six items; the same section says to show functional navigation only for completed modules. | §9.1 | In P0 show the six entries with unfinished ones visibly disabled. |
| A-20 | **GUI test tooling.** No Qt test helper (such as `pytest-qt`) is in the baseline, but P0 needs a headless smoke test. | §5.2, §17.4 | Use `QT_QPA_PLATFORM=offscreen` with plain pytest in P0. Propose `pytest-qt` only when interaction tests need it. |
| A-21 | **Polars in the base install** although it is "adapter only" and CLAUDE.md §6 says to keep unused libraries out until a milestone needs them. | §5.1 | Resolve it in P0 to prove the pin, and decide by ADR whether it stays in the base dependencies before P2. |
| A-22 | **Static type checking.** v1.0 Appendix A mentions "linting, typing and tests"; the v1.1 baseline has Ruff and pytest only. | v1.0 App. A; v1.1 §5.2 | Not required for P0. Propose a type checker as a separate dependency change if wanted. |
| A-23 | **Benchmarks for Windows and installer size** (§18) cannot be produced on this machine. | §18 | Report as `NOT RUN` in P8 unless a Windows host or CI is provided. |
| A-24 | **All version numbers in §5** are stated as checked on 2026-11-13 but are unverified here. | §5 | Verified only by the real resolver run in P0 (see `ENVIRONMENT_AUDIT.md` §4). |

## 4. Items that need an ADR

| ADR | Topic | When |
|---|---|---|
| ADR-001 | Desktop shell (PySide6 vs Tauri) | Opened as "Proposed" in P0, decided in P8 |
| ADR-002 | Runtime boundaries: Python core, isolated R process, layer rules | P0, finalised in P8 |
| ADR-003 | Data interchange and storage (name fixed by `prompts/P8`) | Opened when first needed, finalised in P8 |
| ADR-004 | Interpreter and dependency baseline as actually resolved; any deviation from §5 pins; Polars placement | P0 |
| ADR-005 | R version policy and supported range (OD-3) | P0 |
| ADR-006 | Project format v1: folder layout, `project.json` vs SQLite authority, journal mode (C-3, A-8, A-9) | P1 |
| ADR-007 | Raw-file records and import journal (A-1, A-2) | P2 |
| ADR-008 | Design mapping representation (A-3) | P3 |
| ADR-009 | R protocol 1.0 as implemented, CSV staging, review status, execution record (A-4, A-6, A-11 to A-17) | P4 |
| ADR-010 | Figure-to-graph linkage and export formats (A-5, C-1) | P5 |

ADR-001 to ADR-003 keep the numbers and file names that `prompts/P8` expects.

## 5. Security, licensing and cross-platform risks for P0/P1

- **Qt licensing.** PySide6 is LGPLv3/GPLv3 or commercial. Fine for a private prototype; a distribution model needs a licence review first (v1.1 §5.4). Not a blocker for P0.
- **Transitive licences are unknown** until the lockfile exists. P0 should list direct and transitive packages with licences in `THIRD_PARTY_NOTICES.md` as "unreviewed".
- **Paths.** The repository path contains a space; Windows adds case-insensitivity and reserved names. All paths through `pathlib`; project-internal paths stored relative with forward slashes.
- **Subprocess safety.** R must be invoked with an argument list, a fixed script path, a bounded working directory and a timeout (v1.1 §13.1). Relevant from P4, but the R detection in P0 must already follow it.
- **Path traversal.** Project open (P1) and archive import (P6) must reject paths that escape the project root, including symlinks and `..` entries in ZIP members.
- **No secrets** are present in the repository, and none are needed for the prototype.
- **Cross-platform claims.** Only macOS arm64 can be verified here. Every report must mark Windows as `NOT RUN` until evidence exists.

## 6. P0 readiness checklist

- [x] Both PRDs, `CLAUDE.md`, `MASTER_PROMPT.md` and the prompts are at the repository root.
- [x] Reference hardware matches PRD v1.1 §4.1 (Apple M4, 16 GB).
- [x] Git, uv 0.12.16, Rscript, `jsonlite` 2.0.0 and a C toolchain are present.
- [x] The PRD's reference ANOVA and Tukey values are confirmed correct by R.
- [x] OD-1 name confirmed: PyR stateplot (`pyr-stateplot`, `pyr_stateplot`).
- [x] OD-2 decided 2026-11-15: Python 3.13.15 (ADR-004). 3.14.10 and 3.13.18 exist on python.org but are not offered by the installed uv 0.12.16.
- [x] OD-3 decided 2026-11-15: keep R 4.5.2, supported range R ≥ 4.5 (ADR-005).
- [x] OD-4 `git init` approved and done 2026-11-15 (local only). Remote/CI plan: none yet.
- [x] OD-5 macOS-only P0 gate accepted as a documented exception (2026-11-15, later the same day); Windows reported as NOT RUN.
- [x] OD-6 decided 2026-11-15: all rights reserved during the prototype (ADR-011).
- [x] OD-7 decided 2026-11-15: `prompt/` is git-ignored and left untouched on disk.
- [x] Network access for `uv lock`/`uv sync` approved 2026-11-15; 37 packages installed (1.8 GiB).
- [x] At least a few GiB of disk kept free; more before P7 (about 13 GB free after P7, 2026-12-11).

**Blockers for P0:** none technical. P0 is waiting only on the owner's answers to OD-2 to OD-6 and review of this audit, which the pack makes a required gate ("P0 — only after repository audit is reviewed").

**Update 2026-11-15:** owner decisions recorded above. P0 has started within the approved scope; see `docs/PROJECT_STATE.md`. Remaining blockers: package-download approval (OD network item), the cross-platform gate (OD-5) and OD-7.

**Update 2026-11-15 (later):** all P0 owner decisions are now made and P0 is Verified on macOS arm64 under the OD-5 exception; see `docs/PROJECT_STATE.md`.

**P1 resolution 2026-11-15:** C-3, A-7, A-8 and A-9 are resolved by ADR-006 (v1.1 layout plus `backups/`, lazy folders; foreign keys set per connection; SQLite authoritative over `project.json`; rollback journal until P6).

**P2 resolution 2026-11-15:** A-1 and A-2 are resolved by ADR-007 (migration 002: `raw_files`, `import_operations` journal, immutability triggers). A-18: the grid is read-only in P2 (ADR-003). A-25: TSV is supported through the delimiter option. A-21: Polars is not used through P2 and stays installed unchanged; removal or an optional extra is proposed for P8 (ADR-003).

**OD-5 extension 2026-11-15:** the owner confirmed that the macOS-only gate also covers P1 and P2. Windows remains NOT RUN; P3 onward need a fresh confirmation.

**P3 resolution 2026-11-16:** A-3 is resolved by ADR-008. The mapping is stored in tables (`design_mappings`, `design_mapping_columns`) with composite foreign keys to dataset columns, not in `configuration_json` as suggested here. The reason: SQLite then rejects a column of another dataset version, and P4 can query the mapping. The macOS-only gate (OD-5) has not yet been confirmed for P3.

**OD-5 extension 2026-11-16:** the owner confirmed that the macOS-only gate also covers P3. Windows remains NOT RUN; P4 onward need a fresh confirmation.

**P4 resolution 2026-11-16 (ADR-009):**
- **A-4:** `review_status` is separate from execution status.
- **A-6:** runtime and package versions are kept in `analysis_executions`, with log and input files as checksummed artifacts.
- **A-11:** the response follows §13.3, with diagnostics.
- **A-12:** group summaries are an array of records.
- **A-13:** data reach R as a staged CSV of hexadecimal doubles, giving exact transfer.
- **A-14:** alpha sets the Tukey confidence level, and the reference level sets the factor order.
- **A-15:** R reports `group_a` and `group_b` and checks the contrast order.
- **A-16:** exit 2 means no output file and is reported as `invalid_configuration`.
- **A-17:** diagnostics follow the owner-approved scope (Shapiro–Wilk on residuals, Brown–Forsythe, SD ratio), shown for review only.
- **Open:** an R package lockfile (`renv` not installed) and the macOS-only gate (OD-5) for P4.

**Owner decisions 2026-11-16 (after P4):**
- The macOS-only gate (OD-5) also covers P4.
- `renv` may be installed and the R packages locked.
- The catalogued datasets may be read where their terms allow, and those that fit the available tools loaded into PyR stateplot.

**P5 resolution 2026-12-11 (ADR-010):**
- **A-5:** `figure_objects.graph_id` and `asset_id` are foreign keys, with triggers.
- **A-10:** graphs have a name; graphs and figures have a save counter and an update time.
- **C-1:** PDF, PNG, SVG and TIFF all work.
- The macOS-only gate (OD-5) also covers P5; P6 onward need a fresh confirmation.

**P6 resolution 2026-12-11 (ADR-013):**
- **A-9:** the rollback journal stays; write-ahead logging is not used.
- **PRD v1.0 §15.5:** original data files and analysis files cannot be left out of an archive, because the project would then fail its own integrity check.
- The macOS-only gate (OD-5) also covers P6 and P7; P8 needs a fresh confirmation.

**P7 resolution 2026-12-11 (ADR-014):**
- **C-2:** the thin spike was built as v1.1 defines it, over the same Python core. `docs/testing/P7_SHELL_COMPARISON.md` states what was compared like for like (start-up, data preview, analysis, graph preview, memory) and what was not (import, design, figures, export, archives exist only in Qt). Whether figure editing must be compared in Tauri before choosing is for the owner to decide in P8.
- **A-26:** still open. P8 needs weights for the PRD v1.1 §3.4 criteria. The owner sets them, ideally before reading the P7 numbers in detail.
- P7 downloads were approved and installed inside the project (Rust, Tauri crates, npm packages). About 13 GB of disk remained free afterwards.
- The macOS-only gate (OD-5) covered P7; P8 needs a fresh confirmation.

**P8 resolution 2026-12-11 (ADR-001 Proposed):**
- **A-26:** the PRD gives no weights. ADR-001 uses verdicts from evidence and three proposed priority tiers, with a sensitivity check, instead of invented scores. The owner confirms or changes the tiers when approving.
- **C-2:** the unequal scope is stated in ADR-001. Figure composition is "A demonstrated, B unknown", and the recommendation holds even when that criterion is left out.
- The macOS-only gate (OD-5) covered P8. ADR-001 makes a Windows run a condition before the shell decision is frozen.
- PRD v1.0 §3.1, §16.2 and §23 would record the selected shell once the owner approves; they are not edited before then.
- **Owner decision 2026-12-11:** PySide6/Qt Widgets approved with the three conditions of ADR-001. PRD v1.0 §3.1, §16.2 and §23 carry dated notes; their original text is kept.
- **OD-6 decided 2026-12-11:** open source under GPL-3.0-or-later; copyright "Sayed Abdullah and PyR stateplot contributors" (ADR-015, superseding ADR-011).
- **A-21 resolved 2026-12-11:** Polars removed; pandas and SciPy moved to development; PySide6-Essentials replaces the PySide6 meta-package (owner approval; ADR-004).

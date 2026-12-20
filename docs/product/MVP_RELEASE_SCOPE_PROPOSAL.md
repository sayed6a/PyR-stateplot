# Release 1 (MVP) scope — proposal for the product owner

- **Date:** 2026-12-11
- **Status:** **Approved by the product owner on 2026-12-11**: the scope in §2 and the milestone order in §3, starting with M0. Each milestone still gets its own task and exit report.
- **Basis:** PRD v1.0 §4.1 (MVP), §4.4 (non-goals), §8–§12, §20 (acceptance scenario), §21 (M0–M9); ADR-001 (PySide6, with conditions); ADR-015 (GPL-3.0-or-later); the prototype state in `docs/PROJECT_STATE.md`.

## 1. Where the prototype already stands against PRD §4.1

| §4.1 item | Prototype state (macOS only) | Gap to the MVP |
|---|---|---|
| 1. Create, open, save, recover projects | **Done** (P1, P6) | Lock between two copies of the app; recent projects |
| 2. Import CSV, TSV, Excel | **Done** (P2) | Dates and categorical types; per-column missing tokens; merged-cell warning |
| 3. Edit data in a spreadsheet | **Not started**: the grid is read-only | Editing as new dataset versions, copy/paste, sort, filter, search, undo |
| 4. Variables and measurement metadata | **Partial**: set at import | Editing after import; limits of detection; permissible levels |
| 5. Define a design | **Partial**: independent groups only | Paired and matched designs; two crossed factors |
| 6. Units, samples, factors, replicates | **Partial**: units, levels, assignments, replicate role | Pairing, blocking and technical replicates as structure |
| 7. Validate data against the design | **Done** for independent groups | The same for new designs |
| 8. Core statistical analyses | **Partial**: one-way ANOVA (classical and Welch) with Tukey HSD and Games–Howell, effect sizes | t-tests, paired tests, two-way ANOVA, Dunnett, nonparametric tests, correlation, regression, descriptives |
| 9. Estimates, uncertainty, diagnostics | **Done** for one-way ANOVA | The same for each new method |
| 10. Core 2D graphs | **Partial**: individual values, box, mean with CI | Scatter, line, bar, histogram, regression, heatmap |
| 11. Multi-panel figures | **Partial**: graphs, images, text, panel labels; drag and resize in mm | Shapes, multi-select, align, z-order, lock, group, undo |
| 12. Reports | **Not started**: draft methods text only (ADR-012) | Report model and export |
| 13. Provenance, checksums, environment | **Done** for the existing objects | Transformations and reports |
| 14. Portable archive | **Done** (P6) | — |
| 15. Package and test on macOS and Windows | **Not started** | ADR-001 conditions 1 and 2 |

**Scientific status:** nothing is scientifically Verified yet. The one-way ANOVA has real-data evidence awaiting the owner's review. Tukey HSD and Games–Howell still lack a published or certified reference (CLAUDE.md §4.12).

## 2. Proposed scope

Release 1 keeps every §4.1 item, but bounds its breadth so that each part can be finished, validated and tested on both platforms. **In** means part of Release 1. **Later** means Release 2 or after, consistent with §4.2 and §4.4.

| Area | In Release 1 | Later |
|---|---|---|
| Spreadsheet | Cell editing that creates a new dataset version (originals never change), copy/paste, sort and filter views, search, row/column selection, keyboard navigation, undo/redo within a session | Formulas and derived columns typed into cells (PRD: "later phase"), freeze panes |
| Metadata | Editing names, roles, units, levels and detection limits after import, recorded as a new version | Per-cell missing reasons and censoring limits |
| Transformations | Filter/subset, derived column from a defined list of operations (arithmetic, log, standardise), long↔wide reshape (needed for paired designs), each recorded as a derived version | Joins, split/merge columns, dataset combination |
| Designs | Independent groups (done), paired/matched, two crossed independent factors | Repeated measures, mixed, nested, blocked and survey designs (§4.2) |
| Statistics | Descriptive statistics; independent, Welch and paired t-tests; one-way (done) and two-way ANOVA; Tukey (done), Games–Howell (done), Dunnett; Mann–Whitney, Wilcoxon signed-rank, Kruskal–Wallis with a stated post-hoc method; Pearson and Spearman correlation; simple and multiple linear regression | Everything else in the §9.3 catalogue and the specialist candidates |
| Guided workflow | Documented, testable rules that recommend among the Release 1 methods from the design and variable types, with explanations and alternatives (§9.2). Never from a normality-test p-value alone | AI-assisted explanations |
| Graphs | The existing three, plus scatter, line, bar/grouped bar, histogram, error bars, basic regression and basic heatmap (§10.3); annotations linked to results (done for the existing ones) | The wider 239-type catalogue; interactive HTML |
| Figures | Shapes (line, arrow, rectangle, ellipse), multi-select, align and distribute, z-order, lock, group, undo/redo, page sizes; PDF, PNG, SVG and TIFF export (done) | Rotation, snapping and guides, calibrated scale bars, image adjustments |
| Reports | A report made of linked blocks (text, methods, results tables, graphs, figures, reproducibility), exported as PDF; generated text marked as a draft | DOCX and other formats (format decision in M8), citations manager, equations |
| Packaging | Signed and notarised macOS app; Windows installer; R installed by the user, found automatically or chosen in Settings, with clear guidance | Bundled R |
| Quality | §20 acceptance scenario as a permanent end-to-end test on both platforms; keyboard navigation and focus states (§17.4); UI strings kept separate from code (§17.5) | Translations; screen-reader audit |
| Not in Release 1 | Plugins, cloud and collaboration, RNA-seq/microbiome/survival/mixed models, GIS, 3D, image analysis (§4.4) | — |

## 3. Proposed milestone order (PRD §21, adjusted to the prototype)

Each milestone has its own prompt, exit gate and report, as in P0–P8.

| Milestone | Proposed content | Exit gate |
|---|---|---|
| **M0** Engineering foundation | ADR-001 conditions:<br>- CI on macOS and Windows (workflow ready in `.github/workflows/ci.yml`; needs a repository host);<br>- a packaging prototype for both platforms;<br>- the Qt licence checklist;<br>- R found when the app is launched from Finder or the Start menu | Tests pass on both platforms in CI; an installed app starts on a clean machine; ADR-001 frozen or revisited |
| **M1** Project management | Lock between two copies of the app; recent projects; case-insensitive path guard | Existing P1/P6 tests on both platforms, plus the new ones |
| **M2** Data model | Dates, categorical and ordinal types; metadata revisions; transformation records | Migrations tested forward from schema 5 |
| **M3** Data Studio | Editing as versions, transformations, data-quality checks | Edits and transformations reproducible from their records |
| **M4** Experiment Designer | Paired and two-factor designs, validation | Pseudoreplication checks for each design |
| **M5** Statistical engine | The Release 1 method set and the guided rules | Each method passes reference tests and a real-data case, or the gap is recorded (CLAUDE.md §4.12) |
| **M6** Graph Studio | The §10.3 graph types and their annotations | Graph exports checked; annotations linked to revisions |
| **M7** Figure Composer | The editing features above | §18 figure benchmark on both platforms |
| **M8** Reports | Report model and PDF export | The §20 report step passes |
| **M9** Stabilisation | §20 scenario on both platforms, recovery, security review, signed installers, release notes, `CITATION.cff` | Release candidate |

## 4. Validation needs that shape the order
- Every new method needs reference outputs (R itself, NIST StRD or published analyses) and a lawful real-data case. `docs/research/datasets_catalog.json` lists candidates, but each needs its terms checked and approval before download.
- Dunnett needs the R package `mvtnorm`, which is a dependency decision still open. Tukey, Games–Howell and Dunnett need a published reference. *Update 2026-12-13:* `mvtnorm` approved (2026-12-12) and Dunnett implemented (ADR-022); the published references are still needed.
- The owner's scientific review of ADR-010, ADR-012 and `REPORT.md` is still pending. Methods are not marked Verified before that review.

## 5. Decisions for the owner
1. Approve, change or cut the scope in §2, in particular the statistics list, the designs, and PDF-only reports for Release 1.
2. Approve the milestone order in §3, starting with M0.
3. For M0:
   - where the code is hosted for CI (for example a public GitHub repository, which publishes the project);
   - the packaging tool;
   - Apple Developer and Windows code-signing arrangements.

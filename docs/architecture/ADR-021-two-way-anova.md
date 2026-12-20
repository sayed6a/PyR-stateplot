# ADR-021 — Two-way ANOVA: two crossed between-unit factors, Type II or Type III sums of squares

- **Status:** Accepted for M5 slice 2 (implemented 2026-12-12; Windows not run; not scientifically reviewed)
- **Date:** 2026-12-12
- **Owners:** Engineering; scope approved by the product owner on 2026-12-11 (Release 1 milestone M5)
- **Related requirements:** PRD v1.0 §9 (statistical engine); integrity rules 2, 4, 5, 6, 7, 9, 11 and 12 of the project instructions; `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M5 (exit gate: "each method passes reference tests and a real-data case, or the gap is recorded"); builds on ADR-009 (R protocol 1.0), ADR-019 (two-factor designs) and ADR-020 (method families)

## Context
- ADR-019 lets a design cross two between-unit factors. Until now no analysis accepted it: one-way ANOVA and the two-group tests refused it with "two-way ANOVA, planned for M5".
- When the numbers of units in the combinations of levels differ (unbalanced data, the usual case), the main effects can be tested in more than one way. The two choices in common use are Type II and Type III sums of squares. They agree on balanced data and on the interaction, and differ for the main effects otherwise.

## Decision
### Records
- A third family, `family = "two_way_anova"`, in `domain/two_way.py` (standard library only): `TwoWayConfiguration` (both factors with their column, levels and reference level, alpha, the type of sums of squares), `TwoWayInput`, `TwoWayResult` (terms, residual, cell summaries, partial η², diagnostics) and `check_two_way_consistency`. `analysis_records` dispatches on the family; an unknown family now raises an error instead of loading as ANOVA. No migration.

### Method (R script `two_way_anova.R`, protocol 1.0, R `stats` only)
- Model `response ~ A + B + A:B`, fitted by least squares (`stats::lm.fit`) on explicit model matrices, after a numerical centring of the response (as for one-way ANOVA; the sums of squares do not change).
- Each term's sum of squares is the increase in the residual sum of squares when the term's columns are removed:
  - **Type II (preselected):** A against A + B, B against A + B, A:B against the full model. A main-effect test does not depend on how the factors are coded.
  - **Type III (option):** every term against the full model, with sum-to-zero coding of both factors.
- Every F uses the full model's residual mean square; p from `pf`.
- **Effect size:** partial η² = SS(term) / (SS(term) + SS(residual)) for each term, with an interval from inverting the noncentral F distribution in its noncentrality λ, then λ / (λ + df₁ + df₂ + 1), the same construction as the one-way η² interval.
- Cell summaries: n, mean, SD and the t interval of each combination of levels.
- **Diagnostics, for review only:** Shapiro–Wilk of the residuals; Brown–Forsythe (ANOVA of the absolute deviations from the cell medians); the ratio of the largest to the smallest cell SD.
- **Equal variances are assumed** in every combination of levels. There is no Welch version in this slice; the dialog and the draft text say so.
- **No pairwise or simple-effect comparisons** are computed in this slice. The draft text says none were computed and asks the author which were planned.

### Why Type II is preselected
Type II tests each main effect adjusted for the other main effect without depending on the coding of the factors. Type III depends on sum-to-zero coding and tests main effects averaged over the unweighted cells. The choice is made in the dialog before the data are analysed, and is recorded in the configuration, the analysis name and the draft text. **No reviewed source in the catalogue covers this choice** (see the gaps below). The preselection is an engineering default for scientific review, not a recommendation backed by a cited source.

### Input rules (refused, never adapted)
- The design must be two-factor (`design_not_two_factor`). One-way ANOVA and the two-group tests now point a crossed design to *Analysis › Run Two-way ANOVA*.
- One row per unit, levels as declared, a finite outcome for every unit, and **at least two units in every combination of levels**. These are the one-way rules applied to the combinations, with messages that name the combination.
- A unit whose pair of levels is not declared is refused even when its combined label would read like a declared combination (levels "x × y" and "z" against "x" and "y × z").
- R refuses data with no variation within any combination ("F is undefined").

### Brown–Forsythe when it is undefined (also fixes one-way ANOVA)
When every combination (or, for one-way ANOVA, every group) has exactly two units, both absolute deviations from the median are equal. The ANOVA of the deviations then has a residual of rounding noise only. Before this change the one-way script reported F ≈ 10³⁰ and p ≈ 10⁻⁴⁶ in that case: a misleading diagnostic, found while testing this slice. Both scripts now mark the diagnostic as not computed when the within-group variation of the deviations is below 10⁻¹⁰ of their total variation, and say why.

### Graphs and views
- **A two-way result cannot be linked to a graph yet.** A graph of one factor would hide the other factor and the interaction that the analysis tested. `spec_from_analysis` refuses with a message; an interaction graph is planned. *Update 2026-12-18: the interaction graph and grouped bars exist (ADR-025, Decision 9). One-factor graphs are still refused.*
- The Qt panel, the JSONL view, the inspector and the draft text show the ANOVA table, partial η², the cells and the diagnostics from the stored result. The draft text never calls a result significant, reports each F with its partial η² and interval, and notes that a main effect averages over the other factor.
- The Analysis menu and the **Analyse** toolbar button offer *Run Two-way ANOVA…*. The dialog shows the method, the choice of sums of squares and its description, and reuses the shared dialog's worker-thread planning and refusal display.

## Evidence and validation
- **Reference tests** (`tests/integration/test_r_two_way.py`, real R) on five deterministic data sets: balanced 2×2 and 3×4, unbalanced 3×2 and 2×3, and an unbalanced 2×2 with an offset of 10⁶. Both types are compared with an independent implementation (`tests/fixtures/two_way_reference.py`):
  - Type III from linear hypotheses on the cell means (no model matrix, no coding);
  - Type II from nested NumPy least-squares fits;
  - balanced data also against the textbook closed forms;
  - SciPy for the F p-values, `ncf` with `brentq` for the partial η² intervals, `levene(center="median")`, `shapiro` and the t intervals.
  The tolerances are declared in the module docstring. The tests also check that the types share the interaction and differ on unbalanced main effects, that level order does not change F, that alpha sets every interval, the R refusals, exit status 2 for an unusable request, and that a tampered result is refused.
- **Real data** (`scripts/validation/real_data_two_way.py`; local approved source, no download): pbc (survival 3.8.6), albumin by treatment × sex in the 312 randomised patients after a recorded filter (cells 137, 21, 139, 15). Both types were run through the app and compared with the independent implementation on the plain CSV: 71 of 71 checks agree (`docs/research/real_data_validation/two_way.json`). Albumin was measured at entry and sex was not randomised, so this exercises the method; it is not an analysis plan. No published two-way analysis of these variables was available, so this is agreement with an independent implementation, not reproduction of a published result.
- **Fault planting:** recorded in `docs/testing/README.md`.

## Citation status and gaps
- Cited: `lazic-2010` (experimental units; partly reviewed), `wasserstein-lazar-2016-asa` (reporting p-values; full text reviewed), `steiger-2004` (noncentral intervals for η²; **metadata only, full text not read**).
- **Gaps (not cited, recorded here):**
  - a reviewed source for the choice between Type II and Type III sums of squares, and for the preselection of Type II;
  - a reviewed source for partial η² and its noncentral-F interval beyond `steiger-2004`'s metadata;
  - Brown and Forsythe (1974) for the median-centred test (the same gap as for one-way ANOVA).
- **Not checked independently:** none of the reported numbers; every one is compared with the Python reference.

## Consequences
- Two-factor designs can now be analysed; repeated-measures and mixed designs still cannot.
- Two-way ANOVA is **not Verified**: it passes reference tests and a real-data case against an independent implementation, but has not been compared with a published or certified reference and is not scientifically reviewed. The M5 exit gate is met for slice 2 with these gaps recorded.
- Follow-up comparisons and a Welch-type or robust alternative remain to be designed.
- Windows has not been run (ADR-001 condition).

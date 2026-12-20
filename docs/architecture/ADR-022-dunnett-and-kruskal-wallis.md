# ADR-022 — Dunnett's comparisons with a control, and the Kruskal–Wallis test with Dunn's comparisons

- **Status:** Accepted for M5 slice 3 (implemented 2026-12-13; amended the same day for one-sided Dunnett and exact Kruskal–Wallis p-values, Decision 3; Windows not run; not scientifically reviewed)
- **Date:** 2026-12-13
- **Owners:** Engineering; scope approved by the product owner on 2026-12-11 (Release 1 milestone M5); R package `mvtnorm` approved by the owner on 2026-12-12
- **Related requirements:** PRD v1.0 §9 and the MVP method list ("appropriate Tukey/Dunnett comparisons … Kruskal–Wallis and suitable post-hoc methods"); integrity rules 2, 4, 5, 6, 7, 9, 11 and 12 of the project instructions; `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M5 (exit gate: "each method passes reference tests and a real-data case, or the gap is recorded"); builds on ADR-009 (R protocol 1.0), ADR-012 (one-way defaults), ADR-020 (method families) and ADR-021

## Context
- One-way ANOVA compared every pair of groups (Tukey HSD or Games–Howell). Many experiments plan only comparisons with a control, and Tukey's adjustment for all pairs is then wider than it needs to be.
- The rank-based alternative to one-way ANOVA was missing. Mann–Whitney (ADR-020) covers two groups and refuses more.
- Dunnett's probabilities come from a multivariate t distribution. R's `stats` cannot compute it, which is why the owner approved `mvtnorm` 1.5-0 (GPL-2 only, used in a separate R process; `THIRD_PARTY_NOTICES.md`).

## Decision 1: Dunnett is a comparison procedure of the one-way family
- `PostHocMethod.DUNNETT` joins Tukey HSD and Games–Howell. It is allowed only with the equal-variance model (`ALLOWED_POSTHOC`). The configuration shape, the protocol and the stored-record shape are unchanged apart from the new value, so no migration or version change is needed. Tukey and Games–Howell results keep exactly their stored form: the new `dunnett` model block is left out when empty.
- **The control is the design's reference level**, which `ordered_levels` already puts first. Without a declared reference level the plan is refused (`no_control`), and the user is told to declare it or choose Tukey. The control is never guessed. R refuses a request whose control is not the first level.
- Each comparison is stored as `group_a` = control and `group_b` = treatment, with estimate = mean(treatment) − mean(control), a simultaneous interval at 1 − α, the adjusted p-value and the pooled df N − k. The consistency check expects exactly the k − 1 pairs with the control, the pooled df and the engine's procedure name.
- **Two-sided by default; one-sided by explicit choice** (amendment, Decision 3).
- The F test, effect sizes, group summaries and diagnostics are those of the classical analysis, identical to the Tukey run on the same data (tested).

### How the probabilities are computed
- In a one-way design with independent groups, the Dunnett statistics have correlations λᵢλⱼ with λᵢ = √(nᵢ/(nᵢ + n₀)). So Tᵢ = (λᵢZ + √(1 − λᵢ²)Zᵢ)/S with independent normals and S = √(χ²_df/df). Given Z and S, the events |Tᵢ| < t are independent. P(max|Tᵢ| ≥ t) is therefore a double integral, which the R script evaluates **deterministically** with `stats::integrate`:
  - relative tolerance 1e-10;
  - log1p/expm1 for the small-probability end;
  - z integrated over [0, ∞) by symmetry;
  - S integrated with its log density, split where the integrand peaks.
  The critical value is the root of that probability minus α (`uniroot`, tolerance 1e-10), bracketed by the unadjusted and the Bonferroni t quantiles. With one treatment the script uses the t distribution directly.
- **Why not `mvtnorm` alone.** Measured on this Mac (scratch probes, 2026-12-13):
  - `mvtnorm::qmvt`'s coverage at its critical value was off by 1e-5 to 6e-5 whatever its tolerance;
  - it took up to 95 s for ten groups;
  - `pmvt` needs about 1 s per p-value for 1e-6 accuracy.
  The integral agrees with the exact t probability to 2.4e-11 (relative) up to a residual df of 1e5, and to 2.6e-8 at df 1e7, where the density of S is a spike of width about 2e-4 (without the split one integral misses it and returns 0; tested directly in `test_r_dunnett.py`). Splitting at 1 instead of at the computed peak gives the same values within the tolerance, so the exact split point is not critical; the split itself is. The integral agrees with `pmvt` within `pmvt`'s own error estimate. It takes about 0.1 s per probability and 1–3 s per critical value for up to 20 treatments (all timings in this record were measured on the development Mac on battery with Low Power Mode on, and would be shorter on mains power).
- **`mvtnorm` cross-checks every run.** `pmvt` (Genz–Bretz, absolute error about 1e-4, fixed seed 20261213) recomputes every adjusted p-value and the coverage at the critical value. If any difference exceeds three times `pmvt`'s own error estimate plus 1e-6, the run stops with a failure and reports no result. The check's algorithm, seed, mvtnorm version, largest difference and error estimate are stored with the result (`model.dunnett.cross_check`). Two independent algorithms therefore agree on every stored Dunnett result.
- If `mvtnorm` is not installed, the engine refuses a Dunnett run before starting R (`package_missing`). Tukey and Games–Howell do not need it, and `REQUIRED_PACKAGES` stays `jsonlite` only.

## Decision 2: the Kruskal–Wallis test is a fourth family
- `family = "kruskal_wallis"` (`domain/kruskal_wallis.py`, standard library only; R script `kruskal_wallis.R`, R `stats` only). Records dispatch on the family as before, and no migration is needed.
- **Test:** `stats::kruskal.test`. H is corrected for ties. Both the tie correction factor and the number of tied values are stored. The p-value is exact for small samples and otherwise comes from the chi-squared approximation with k − 1 df (amendment, Decision 3). When any group has fewer than 5 units **and** the exact p-value is not available, the plan warns (`small_groups`, not a refusal), and the diagnostic and the draft text say so. Kruskal and Wallis (1952) tabulate exact values for three groups of up to five; the threshold 5 follows that table range and is an engineering choice.
- **Comparisons (preselected and the only option):** Dunn's z for every pair, from the mean ranks of the joint ranking, with the tie-corrected variance (N(N + 1)/12 − Σ(t³ − t)/(12(N − 1)))(1/n_a + 1/n_b). The two-sided normal p-values are adjusted by **Holm's procedure** over all k(k − 1)/2 pairs (`stats::p.adjust`).
  - Both p-values are stored and shown, as `holm-1979`'s review asks.
  - Holm gives no confidence intervals, so none are shown. The estimate is the difference in mean ranks.
  - The comparisons are computed whatever H is; Holm controls the family-wise error rate on its own, without a gate on the omnibus test.
  - `posthoc = "dunn"` and `p_adjustment = "holm"` are recorded, so other procedures can be added explicitly.
- **Effect size:** ε² = H/(N − 1), descriptive, with no interval.
- **Summaries:** for each group, n, median, quartiles (R type 7, recorded), range and mean rank.
- **Diagnostics, for review only:** the tie correction, the smallest group size, and the ratio of the largest to the smallest interquartile range. The last is relevant because H reads as a shift in location only when the distributions have a similar shape (kruskal-wallis-1952).
- **What H tests is stated in the dialog, the draft text and the author checklist:** whether the groups come from the same distribution. No text calls a result significant.

### Design rules (refused, never adapted)
- Independent groups with one factor and **at least three levels**:
  - two levels are refused (`two_levels`) and pointed to Mann–Whitney, which gives exact p-values and a shift estimate;
  - paired designs are refused, pointing to Wilcoxon (a Friedman test is not available);
  - two-factor designs are refused, pointing to two-way ANOVA.
- The other input rules are the one-way rules: one row per unit, declared levels, a finite outcome for every unit, at least two units per group. R also refuses data in which every value is the same.
- Mann–Whitney on a factor with three or more levels now points to the Kruskal–Wallis test (the parametric two-group tests still point to one-way ANOVA).

### Graphs
- A Dunnett result can be linked to the existing graphs. Brackets are drawn only for the stored pairs with the control, and the legend says "Dunnett, adjusted for the k − 1 comparisons with the control (…)".
- **A Kruskal–Wallis result cannot be linked to a graph yet.** The linked graphs show means and intervals, which are not what a rank test compares. `spec_from_analysis` refuses with a message. A linked box plot with Dunn's comparisons is planned. A box plot of the data can be drawn without a link. *Update 2026-12-18: linked box plots and individual values exist, with the H test and Dunn's p-values (ADR-025, Decision 7). Graphs of means are still refused.*

### User interface
- **One-way ANOVA dialog:** a third test choice, *Classical F test with Dunnett: each group against the control*. The inspector names the control.
- **Kruskal–Wallis:** *Analysis › Run Kruskal–Wallis Test…*, also under the toolbar's **Analyse** button. The dialog has nothing to choose except alpha, which is recorded but used by no calculation, because no intervals are computed.

## Evidence and validation
- **Dunnett reference tests** (`tests/integration/test_r_dunnett.py`, real R, tolerances in the module docstring) cover five deterministic data sets: equal sizes, unequal sizes, ten groups at α = 0.10, a strong effect, and an offset of 10⁶. They are compared with `tests/fixtures/dunnett_reference.py`, which integrates the *coverage* probability with SciPy `quad` over the whole z line and SciPy's chi distribution and finds the critical value with `brentq`, a different formulation from the R script.
  - Agreement on the smoke case: p-values within 2e-15, critical value within 4e-12.
  - With one treatment, the result equals the pooled t-test (SciPy).
  - SciPy `stats.dunnett` agrees within its own Monte Carlo error (tolerance 1e-3 on p).
  - The tests also cover the F test being identical to Tukey's, the control-first refusal, the refusal without `mvtnorm` (R never starts) and a tampered comparison list.
- **Kruskal–Wallis reference tests** (`tests/integration/test_r_kruskal.py`) cover six data sets: no ties, many ties, groups of two, six groups, an offset of 10⁹, and a strong effect. They are checked against:
  - SciPy `kruskal` (H, p);
  - SciPy `rankdata` (mean ranks, ties);
  - the textbook Dunn formula, a separate vectorised Holm, and NumPy type-7 quartiles, all at relative 1e-12.
  They also check that level order only reorders the pairs, R's own refusals, and tampered results.
- **Real data** (`scripts/validation/real_data_dunnett_kruskal.py`; local approved sources, no download; `docs/research/real_data_validation/dunnett_kruskal.json`): 111 of 111 checks agree.
  - PlantGrowth: Dunnett, ctrl against trt1 and trt2, against the reference integral and SciPy; Kruskal–Wallis.
  - InsectSprays: Kruskal–Wallis with 67 tied counts among 72 plots.
  No published Dunnett or Kruskal–Wallis analysis of these data was available, so this is agreement with independent implementations, not reproduction of a published result.
- **Fault planting:** recorded in `docs/testing/README.md`.

## Decision 3 (amendment, 2026-12-13): one-sided Dunnett and exact Kruskal–Wallis p-values
Both were asked for by the product owner on 2026-12-13.

### One-sided Dunnett
- `AnalysisConfiguration.alternative`: `two_sided` (default), `greater` or `less`, chosen in the one-way dialog only when Dunnett is chosen. Any other procedure with a one-sided direction is refused (`one_sided_needs_dunnett`). The direction is stored in the configuration for Dunnett only, so Tukey and Games–Howell configurations keep their stored form; older Dunnett records read as two-sided. The request carries `settings.alternative` (protocol 1.0, optional field with a two-sided default).
- `greater` gives lower limits only (Dunnett: "exceeds the standard by at least"); `less` gives upper limits only. **The open side is stored as null, never as an infinite number**; screens show it as "−∞" or "∞", and the draft text says "one-sided lower (upper) confidence limit". The schema and the domain consistency check both refuse limits that do not match the direction.
- Probability: P(max Tᵢ ≥ u) = 1 − E[Πᵢ(1 − qᵢ)], qᵢ = Φ((λᵢz − us)/rᵢ), with the same deterministic double integral (z over the whole line, split at 0; S split at its peak). For `less` the statistics are negated first. With one treatment the one-sided t-test is used exactly. The `mvtnorm::pmvt` cross-check uses the one-sided region (lower −∞) and stops the run on disagreement, as for two-sided.
- The run's name includes the direction ("One-way ANOVA with Dunnett (one-sided, greater)"), so a one-sided analysis is a separate analysis, not a revision of the two-sided one. Rerun keeps the direction.
- Tests: an independent SciPy integral of the one-sided coverage (formulated differently from the R exceedance); the one-sided pooled t-test with one treatment; SciPy `stats.dunnett(alternative=…)` as a loose check; the one-sided integral against `pt` up to df 1e7; and a planted 1% error stopped by the cross-check.
- Published check: Dunnett's one-sided worked examples (fabric lower limits with t 2.42; blood-count upper limits with t 2.11), and his Table 1a entry for p = 2 and df 12. All 15 checks pass under rules fixed before the run. Dunnett states that his one-sided tables were computed without the approximation behind the two-sided ones. Our fabric critical value is 2.4165 (printed 2.42), and our value for equal groups of five is 2.1081 (printed 2.11).

### Exact Kruskal–Wallis p-values
- The p-value is **exact** when the number of distinct assignments of the N units to groups of the observed sizes, N!/Πnᵢ!, is at most `EXACT_MAX_ASSIGNMENTS` = 10,000,000. It is the share of those assignments of the observed (mid-)ranks whose H is at least the observed H. The rule depends only on the group sizes, is applied identically in Python and R, and is checked on every result (exact if and only if under the limit; the stated count; p a whole number of assignments over the count).
- Otherwise the p-value comes from the chi-squared approximation. **The chi-squared p is always stored as well**, and both are shown, labelled by method.
- R computes the distribution by dynamic programming over the ranks, not by listing assignments. Doubled mid-ranks are whole numbers and the statistic is scaled to an integer, so equal H values compare exactly. The enumerated total must equal the count.
- **Why this limit:** the largest case measured under it, six groups of two (7.48 million assignments), took 16.9 s. Other measurements: (5, 5, 5) 0.09 s; (6, 6, 5) 0.27 s. Run time follows the number of distinct partial sums rather than the count, so some cases above the limit are fast ((8, 8, 8): 5.3 s) and others slow ((3, 3, 3, 3, 3): 48 s). A rule that depends only on group sizes and is easy to state was preferred to a run-time guess. All timings were measured on battery with Low Power Mode on.
- Tests: brute-force enumeration (itertools) on small cases with and without ties; the rule at its limit ((6, 6, 5) exact; (6, 6, 6) chi-squared). Published check: the bottle caps' exact p 0.0486 against the printed 0.049 (pass). On Kruskal and Wallis's Table 6.1 the app equals an independent exact-fraction enumeration on every row, and the printed table disagrees with that enumeration on 14 rows (`REPORT.md`).

## Citation status and gaps
- Cited and reviewed in the catalogue:
  - `dunnett-1955` (introduction, worked examples, allocation; partly reviewed);
  - `kruskal-wallis-1952` (sections 1–2 and 4, by OCR; partly reviewed);
  - `holm-1979` (full text).
- **Gaps (not cited, recorded here):**
  - Dunn (1964), *Multiple comparisons using rank sums*, for the z statistic and its tie-corrected variance. The formula follows the common textbook form and is checked numerically, but no reviewed source is cited.
  - A reviewed source for ε² = H/(N − 1) as a Kruskal–Wallis effect size.
  - A reviewed source for the product-correlation reduction used for Dunnett's probabilities. It is the structure Dunnett (1955, section III) builds on, but that section is not yet reviewed in the catalogue.
  - A reviewed source for the exact Kruskal–Wallis p-value **with ties** (permuting the observed mid-ranks, which makes the p-value exact given the ties). Kruskal and Wallis's Table 6.1 assumes no ties.
- **Published references (added 2026-12-13, owner approval):** the worked examples in Dunnett (1955, section II: fabric; blood counts with groups of 6, 4 and 5) and Kruskal and Wallis (1952, sections 2.1 and 2.2: bottle caps; pig birth weights with ties) were run through the app (`scripts/validation/published_dunnett_kruskal.py`). 54 of 58 checks pass under rules written before the run. Our Dunnett critical values (2.880; 2.513) are below or near his table values (2.94; 2.50), as he says his two-sided tables are conservative and approximate for unequal sizes. Failures: one printed Dunnett limit (−0.25) that contradicts the paper's own arithmetic (−1.25; ours −1.256); H for the pigs at its last digit (the paper divides rounded intermediates); and the two classical ANOVA F values the Kruskal–Wallis paper prints (p agrees; unexplained; ours equals SciPy). Rerun after Decision 3 with the exact and one-sided checks: 169 of 187 pass; the new failures are 14 rows of Kruskal and Wallis's Table 6.1 where the printed table disagrees with exact enumeration. The example data are kept in the git-ignored `validation_data/`, not in the repository (copyrighted tables); see `REPORT.md`.

## Consequences
- Release 1's method list now has Dunnett and a rank-based alternative to one-way ANOVA with a stated post-hoc method. Neither is **Verified**: each passes reference tests and a real-data case against independent implementations, and both reproduce published worked examples at their printed precision apart from the recorded failures; Dunn's comparisons and ε² have no published reference, and neither method is scientifically reviewed. The M5 exit gate is met for slice 3 with these gaps recorded.
- `mvtnorm` is needed only for Dunnett, as a run-time cross-check. If a future installer bundles R, its GPL-2-only licence must enter that licence decision (already listed).
- Still to design: a Welch-type comparison with a control, Friedman for repeated conditions, and a linked box plot for rank results.
- Windows has not been run (ADR-001 condition).

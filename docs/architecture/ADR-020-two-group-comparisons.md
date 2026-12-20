# ADR-020 — Two-group comparisons: t-tests, rank tests, paired tests and the incomplete-pair policy

- **Status:** Accepted for M5 slice 1 (implemented 2026-12-12; Windows not run; not scientifically reviewed)
- **Date:** 2026-12-12
- **Owners:** Engineering; scope approved by the product owner on 2026-12-11 (Release 1 milestone M5)
- **Related requirements:** PRD v1.0 §9 (statistical engine), §9.2 (guided choices); integrity rules 2, 4, 5, 6, 9, 11 and 12 of the project instructions; `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M5 (exit gate: "each method passes reference tests and a real-data case, or the gap is recorded"); builds on ADR-009 (R protocol 1.0), ADR-012 (Welch default) and ADR-019 (paired designs)

## Context
- Until now the only method was one-way ANOVA. Its records, the engine port and the views assumed an ANOVA result.
- M5 adds methods. Slice 1 covers the two-group comparisons: three for two independent groups (Welch's t, Student's t, Mann–Whitney) and two for the paired designs of ADR-019 (paired t, Wilcoxon signed-rank).
- A paired design can have incomplete pairs (ChickWeight: 5 of 50 chicks have no day-21 weight). Integrity rule 4 forbids dropping them silently.

## Decision
### Records for more than one method family
- `domain/comparisons.py` (standard library only) holds `ComparisonConfiguration`, the input checks, `ComparisonResult` and the consistency checks. `domain/analysis_records.py` loads either family. A comparison's stored configuration and result carry `family = "two_group_comparison"`; ANOVA records carry no family key and load as before. No migration is needed: `analysis_revisions.method_id` already holds the method.
- `AnalysisRun.configuration` and `.result` are unions of the two families. Graphs, the draft text, the inspector, the JSONL view and the Qt panel each branch on the family.

### Methods (R script `two_group.R`, protocol 1.0, R `stats` only)
| Method | R call | Estimate (second − first level) | Effect size |
|---|---|---|---|
| Welch's t (preselected) | `t.test(var.equal = FALSE)` | difference in means, t interval | Cohen's d_s with the pooled SD, **descriptive only**: an interval would assume equal variances |
| Student's t | `t.test(var.equal = TRUE)` | difference in means | d_s with a noncentral-t interval; Hedges' g_s = d_s × J(df), where J is the exact gamma-function correction; g_s has no interval |
| Mann–Whitney | `wilcox.test(conf.int = TRUE)` | Hodges–Lehmann shift and its interval | rank-biserial r = 2U/(n₁n₂) − 1, descriptive |
| Paired t | `t.test(paired = TRUE)` | mean of the within-pair differences | d_z with a noncentral-t interval |
| Wilcoxon signed-rank | `wilcox.test(paired = TRUE, conf.int = TRUE)` | pseudomedian of the differences and its interval | matched-pairs rank-biserial (T⁺ − T⁻)/(T⁺ + T⁻), descriptive |

- **Exact or approximate p-values.** R's own rules decide: exact without ties (and without zero differences) and with fewer than 50 units per group or 50 pairs; otherwise the normal approximation with continuity correction. Each result records how its p-value was obtained. R's warnings about ties are kept with the result, which then completes *with warnings*.
- **Zero differences** are left out of the signed ranks, as R does. Their number is reported as a diagnostic and in the difference summary.
- **Noncentral-t intervals for d.** R's `uniroot` inverts `pt(t, df, ncp)`. The search bracket grows outward from t in doubling steps, so `pt` is not evaluated deep in a tail. An earlier fixed ±10 bracket made R warn about precision there (found on a 5-pair test case on 2026-12-12). R's warnings are still recorded if they occur.
- **Diagnostics are for review only:** Shapiro–Wilk on the residuals or the differences, the SD ratio, and counts of tied values and zero differences. A diagnostic never switches the method (zimmerman-2004).
- **Two-sided only, in slice 1.** The alternative is recorded so that one-sided tests can be added explicitly later.

### Design rules (refused, never adapted)
- Two-sample methods need an independent-groups design with exactly two levels. On a paired design they are refused with `design_not_independent`; with more levels, `not_two_levels` points to one-way ANOVA (testing pairs one by one would not control the error rate).
- Paired methods need a paired design (`design_not_paired`).
- One-way ANOVA's refusal of paired designs now names the paired tests as the alternative.

### The incomplete-pair policy
- `MissingOutcomePolicy.REFUSE` is the default. Incomplete pairs stop the analysis (`incomplete_pairs`) and are listed by name.
- `EXCLUDE_INCOMPLETE_PAIRS` must be chosen before the run, and applies to paired methods only. The plan names the pairs left out (warning `incomplete_pairs_excluded`). The configuration records the policy, and the result lists the pairs. The draft text states how many pairs were left out. The engine attaches the list from the plan, and the consistency check compares it with the plan.
- With independent groups, units without a value are refused as before: complete-case analysis of independent groups is not offered.
- Leaving out incomplete pairs is a complete-case analysis. If the reason values are missing is related to the outcome (for example, chicks that died before day 21), the estimate can be biased. The software cannot know the reason, so the dialog, the draft text's author checklist and this ADR leave that judgement to the author.

### Graphs
- A two-sample comparison can be linked to the existing graphs. The legend states the test, statistic, estimate and interval as stored (rule 7: nothing is recalculated).
- **A paired result cannot be linked to a graph yet.** A graph of the two condition means would hide the pairing the analysis used. A graph that joins each pair is planned; until then `spec_from_analysis` refuses with a message. *Update 2026-12-18: the graph that joins each pair exists (ADR-025, Decision 10). Graphs of two separate groups are still refused.*

### User interface
- The Analysis menu and the toolbar's **Analyse** button offer *Compare Two Groups…* and *Run One-way ANOVA…*. The comparison dialog lists only the methods that suit the design: Welch's t preselected for independent groups, paired t first for paired designs. For paired designs it also offers the incomplete-pair policy. It reuses the ANOVA dialog's worker-thread planning, cancellation and refusal display.

## Evidence and validation
- **Reference tests** (`tests/integration/test_r_comparisons.py`, real R) compare every statistic, p-value and interval against independent references on deterministic fixtures. The fixtures cover ties, zero differences, unequal sizes and ≥ 50 units or pairs:
  - SciPy 1.18: `ttest_ind`, `ttest_rel`, `mannwhitneyu`, `wilcoxon`, `shapiro`, `nct`;
  - exact null distributions counted in the test, for the exact Hodges–Lehmann intervals;
  - textbook definitions, for the effect sizes.
  The tolerances are declared in the module docstring.
- **Real data** (`scripts/validation/real_data_comparisons.py`, local approved sources, no download):
  - PlantGrowth ctrl vs trt1 after a recorded filter (Welch's t, Student's t, Mann–Whitney);
  - ChickWeight day 0 vs day 21 (refused by default; paired t and Wilcoxon on the 45 complete pairs with the recorded exclusion).
  Both are compared with SciPy on the plain CSV. No published analysis of these comparisons was available, so this is agreement with an independent implementation, not reproduction of a published result.
- **Published reference (added 2026-12-12, owner approval):** R's `sleep` data are the data of Student (1908), Illustration I. Through the app, the paired t-test reproduces his printed difference-column figures: mean 1.58, S.D. (divisor n) 1.17 and z 1.35, all equal at the printed 2 decimals. His table probability .9985 compares with 1 − p/2 = 0.99858; the 0.0005 tolerance for that comparison was set after seeing the value, because his figure comes from interpolating a 4-decimal table. Read from the Wikisource transcription, not a scan; its patient-5 value for drug 1 (−1.0) contradicts its own printed means, and R's −0.1 agrees with them. Recorded in `comparisons.json`.
- **Fault planting** (26 faults across the R script, engine, schemas, domain, service, graphs and dialog): results recorded in `docs/testing/README.md`.

## Citation status and gaps
- Cited and reviewed in the catalogue:
  - `welch-1947` (prose; most formulas not verified);
  - `delacre-2017-welch-default` (main text);
  - `mann-whitney-1947` (prose, mean and variance; tables not verified);
  - `zimmerman-2004` (full text);
  - `lazic-2010`;
  - `wasserstein-lazar-2016-asa`.
- **Gaps (not cited, recorded here):**
  - Wilcoxon (1945) for the signed-rank and rank-sum tests;
  - Hodges and Lehmann (1963) for the shift estimate and the pseudomedian;
  - Kerby (2014) for the rank-biserial correlations;
  - Hedges (1981) for the small-sample correction J;
  - Student (1908) as a method source (its Illustration I is now used as a published reference; see below);
  - the d_s, g_s and d_z definitions in `lakens-2013-effect-sizes`, which the catalogue lists as only partly reviewed (the eta and omega squared passages).
  The methods follow R's documented behaviour, and the formulas are checked numerically against independent implementations. But no reviewed source is cited for them. Until those sources are reviewed, the text shown to users names the effect sizes without a citation.
- **Not independently checked:** the Hodges–Lehmann estimate and interval when R uses the normal approximation. R then finds them by root-finding; tests check only their order and range.

## Consequences
- Every M5 method from now on adds a family, or a method within one, without a schema change.
- None of the five methods is **Verified**. Each passes reference tests and a real-data case against an independent implementation. The paired t-test now also reproduces a published analysis (Student 1908) at its printed precision; the other four have no published or certified reference yet. None is scientifically reviewed. The M5 exit gate is met for slice 1 with these gaps recorded.
- Windows has not been run (ADR-001 condition).

# ADR-023 — Measured-variables designs, Pearson and Spearman correlation, and linear regression

- **Status:** Accepted for M5 slice 4 (implemented on macOS 2026-12-18; Windows not run; not scientifically reviewed).
- **Date:** 2026-12-13; amended 2026-12-18 (limit of approximate Spearman p-values; stopping rules for exact fits)
- **Owners:** Engineering. Release 1 scope approved by the product owner on 2026-12-11 ("Pearson and Spearman correlation; simple and multiple linear regression"). The bounds below are engineering choices recorded for owner review.
- **Related requirements:** PRD v1.0 §9.3 (modules 8 and 9), §9.4–9.6; integrity rules 2, 4, 5, 6, 9, 11 and 12 of the project instructions; `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M5 (exit gate: "each method passes reference tests and a real-data case, or the gap is recorded"); builds on ADR-008 and ADR-019 (designs), ADR-009 (R protocol 1.0) and ADR-020 (method families, recorded handling of missing values).

## Context
- Every design so far groups units by one or two factors. Correlation and regression relate **quantitative variables measured on the same units**, and none of the existing designs can say "each unit was measured once on these variables".
- Correlating values pooled across the groups of an experiment can mislead: the groups can create or hide an association. The app should not offer correlation on a grouped design by default.
- R's `stats::cor.test` computes Spearman's p-value in three different ways. It was checked on this Mac (2026-12-13) against a count of every permutation:
  - exact for n ≤ 9 (all agreed to 1e-10);
  - an Edgeworth-series approximation (AS 89) for 10 ≤ n < 1290 without ties (0.10430 against the exact 0.10488 at n = 10);
  - the t approximation with ties or for n ≥ 1290.

  The method used must therefore be stored and shown with each p-value.

## Decision 1: a fourth design type, measured variables
- `DesignType.MEASURED_VARIABLES` ("measured variables"): independent units, **no factors**, and each unit measured once on two or more numeric variables (one or more since M10: one variable can be described, and correlation and regression refuse it; ADR-029).
  - The design needs a unit identifier column.
  - The mapping lists the variables, stored in the mapping's existing outcome slots. Which variable is the response and which are predictors is chosen **per analysis**, because correlation is symmetric and one dataset can support several regressions.
- **Checks:**
  - one row per unit; extra rows are errors, never extra units;
  - every variable column is numeric;
  - the user confirms independence;
  - missing values are reported per variable.
- **Storage:** no migration. The design-type and mapping-role columns have no constraints, and the configuration JSON already holds the design type. A project containing this design type cannot be read by builds from before this slice; this is recorded under Consequences.

## Decision 2: correlation (family `correlation`)
- **Scope:** one pair of variables (x, y) per analysis, two-sided. The method, Pearson or Spearman, is chosen before the run and stored. A correlation matrix with multiplicity adjustment is left for later.
- **Missing values:** refused by default. The user may choose before the run to **leave out incomplete units**; the units left out are then recorded and reported, as for paired designs (ADR-020).
- **Refusals:**
  - fewer than 4 complete units;
  - a variable that does not vary;
  - x and y being the same column;
  - for Pearson, |r| = 1 within rounding (1 − |r| < 1e-12): the t test is undefined, and one variable may have been calculated from the other;
  - a design that is not measured-variables.
- **Pearson** (`stats::cor.test`):
  - r, with the t statistic on n − 2 df and its two-sided p (exact under bivariate normality);
  - a 1 − α confidence interval for r from Fisher's z transformation (approximate; labelled so);
  - r², descriptive.
- **Spearman:**
  - ρ is Pearson's r of the mid-ranks.
  - **p for n ≤ 9:** computed by enumerating all n! orderings of the y ranks (at most 362,880). It is exact, and with ties exact given the ties. Without ties it must equal R's exact AS 89 value; otherwise the run stops, as with Dunnett's `mvtnorm` check.
  - **p for n ≥ 10:** R's AS 89 Edgeworth approximation without ties (n < 1290), otherwise the t approximation. The method is stored and shown.
  - **Approximate p-values below 0.001 are shown only as "< 0.001"** (added 2026-12-18). R's AS 89 returns exactly 0 for strong correlations, which is never true. Both approximations were compared with the exact null distribution without ties for n = 10 to 14, counted by a separate algorithm:

    | | AS 89 | t approximation |
    |---|---|---|
    | Largest error at n = 10 | 0.0011 | 0.013 |
    | Largest error at n = 14 | 0.00014 | 0.0059 |
    | Largest exact p where the series gives 0 | 0.00021 (n = 10) | not applicable |
    | Largest exact p where the approximation is below 0.001 | 0.00094 | 0.0016 |

    So "p < 0.001" was true for AS 89 at every size checked. For the **t approximation it can be slightly optimistic at small n**: the exact p was up to 0.0016. That approximation is used with ties, where no exact reference was computed for n ≥ 10. The engine's value is stored with the limit (`p_less_than`), and the tooltip explains it.
  - No confidence interval: no reviewed method is catalogued.
- **Diagnostics (review only, never a gate):**
  - Pearson: a Shapiro–Wilk test of each variable. Normal margins are necessary, not sufficient, for bivariate normality, and the text says so.
  - Spearman: the number of tied values.

## Decision 3: linear regression (family `linear_regression`)
- **Model:** one response and one or more quantitative predictors from the design's variables, always with an intercept; R `stats::lm` (QR decomposition). Not in this slice: factor (categorical) predictors, interactions, transformations inside the model, weights and regression through the origin.
- **Missing values:** as for correlation (refuse, or leave out incomplete units before the run, recorded).
- **Refusals:**
  - fewer than p + 2 complete units (at least one residual df);
  - a response that does not vary;
  - a response that is also a predictor;
  - predictors that are linearly dependent (aliased in the QR decomposition; named). Predictors are never dropped automatically. R's tolerance is 1e-7, so a predictor whose spread is tiny compared with its size (for example a time in seconds since 1970 over a few seconds) is also reported as dependent on the intercept;
  - a response that the predictors fit exactly, within rounding (root mean square residual at most 1,000 machine epsilons of the largest response): there is no residual variation to base standard errors on.
- **Results stored:**
  - each coefficient with its estimate, standard error, t, df, two-sided p and 1 − α confidence interval. These are **not** adjusted for multiplicity, and the text says so.
  - the overall F test (all slopes zero), with its df and p;
  - R², adjusted R², the residual standard error and the residual df.
- **Diagnostics (review only, never a gate):**
  - Shapiro–Wilk of the residuals;
  - the largest absolute externally studentized residual, the largest leverage and the largest Cook's distance, each with its unit;
  - each predictor's variance inflation factor when there are two or more predictors.

  No threshold is applied, and nothing is removed.
- **Consistency checks:**
  - n and the df;
  - the order of the coefficients;
  - each estimate inside its interval;
  - t = estimate / SE;
  - R² in [0, 1];
  - adjusted R² from R², n and p;
  - F from R²;
  - the **least-squares property itself**, recomputed from the stored coefficients and the data (added 2026-12-18): the residuals sum to zero, are uncorrelated with every predictor and give the stored residual standard error, and each slope's standard error follows from it, the predictor's spread and its VIF. No other set of coefficients passes.
- A unit with leverage 1 (the fit passes through it exactly) has no studentized residual or Cook's distance; it is set aside for those two measures and the note says so. With one residual df no studentized residual exists.

## Decision 4: what this slice does not do
- Correlation and regression results are **not linked to graphs** in this slice. Scatter and regression graphs belong to M6. A request to link them is refused with that reason. *(Changed by ADR-025 on 2026-12-18: both can be drawn as linked scatter plots; a regression only with one predictor.)*
- No stepwise selection, robust or rank regression, partial correlation, or correlation matrix.

## Validation plan
- **Independent references in the tests:**
  - for correlation: SciPy `pearsonr` (with its Fisher-z interval) and `spearmanr`, plus a brute-force permutation count;
  - for regression: NumPy least squares with hand-written formulas for SE, t, p, F, R², leverage, Cook's distance and VIF.
- **Real data (already local, licence-checked):** UCI concrete compressive strength (1,030 mixtures; strength on eight ingredient and age variables) and the red wine quality data.
- **Certified reference:** the NIST StRD linear-regression datasets (Norris, Pontius, Longley, Wampler, Filip) give certified coefficients. Fetched on 2026-12-18 with the owner's approval after a terms check; used locally, not bundled. Result: every certified quantity agrees to at least 6 digits on Norris, Pontius, Longley and Wampler3–5; Wampler1–2 are refused as exact fits, as intended; the two no-intercept sets do not apply; **Filip fails**, because its predictors are dependent to R's 1e-7 tolerance and the app refuses the fit. That limit is recorded, not worked around.

## Citation status and gaps
- Catalogued and used: `shapiro-wilk-1965`, `lang-altman-2015-sampl`, `wasserstein-lazar-2016-asa`.
- **Not catalogued (gaps):** Pearson's correlation and Fisher's z interval; Spearman (1904); Best and Roberts (1975, AS 89); Cook (1977) for Cook's distance; a source for variance inflation factors.

## Consequences
- Correlation and linear regression run through the same plan, run, rerun, storage, draft-text, inspector and JSONL paths as the other families. `domain/result_tables.py` now picks the display tables for every family in one place.
- Every existing analysis refuses the new design with a reason (`design_has_no_groups`), and the two new analyses refuse every grouped design (`design_not_measured_variables`). A test of those refusals found that the two-group comparisons crashed on the new design; fixed before release.
- Evidence is in `docs/testing/README.md` (2026-12-18) and `docs/research/real_data_validation/REPORT.md`: agreement with independent implementations on deterministic data and on four real data sets. Linear regression was also checked against NIST's certified values, with one failure (Filip, above). Correlation has no certified or published reference. Neither method is marked Verified: scientific review is pending.
- Projects with a measured-variables design cannot be opened by builds from before this slice: their design type is unknown to them.

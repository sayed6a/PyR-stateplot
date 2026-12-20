# ADR-012 — Publication defaults for one-way comparisons

- **Status:** Accepted for the prototype; statistical choices await the owner's scientific review
- **Date:** 2026-12-11
- **Owner direction:** 2026-11-16, "work as a statistic expert and identify what could be best for scientific publication"
- **Related:** ADR-009; CLAUDE.md §4.4, §4.5, §4.11, §4.12; PRD v1.0 §9

## Decision
1. **Welch's F test with Games–Howell is the preselected test; the classical F test with Tukey HSD stays available.** The choice is made before the run and stored with the revision. It is never switched on a diagnostic.
   - Delacre et al. (2019) recommend Welch's test by default when comparing means; testing variances first and then switching is advised against (rasch-2011, zimmerman-2004).
   - The software cannot know whether the author chose the test in advance, so the draft text asks.
2. **Effect sizes.** η² and ω² come from the sums of squares. η² has a noncentral-F interval for the equal-variance analysis only, because that interval assumes equal variances. Differences between means with simultaneous intervals remain the main estimates.
3. **Draft manuscript text** (methods, results, and a list of what only the author can supply). It repeats stored values and recalculates nothing. It never calls a result significant, and is marked as a draft until the result is reviewed. Writing p-values below 0.001 as "p < 0.001" is a project formatting choice.
4. **Compatibility.** Configurations stored before this change (version 1) load as the classical test. The R protocol number stays 1.0 because only this application reads it; the script checksum stored with each run identifies the exact version.

## Evidence (R 4.5.2, macOS arm64)
- Welch's own worked example (1951, §6): F = 3.35 on 2 and 22.6 df, reproduced within 0.01 and 0.1.
- With two groups, F equals Welch's t² and the df agree to 1e-9 (SciPy).
- With several groups, F, df, p, estimates, limits and effect sizes agree with independent Python calculations (`tests/integration/test_r_welch.py`).
- Real data (PlantGrowth): Welch's F(2, 17.1) = 5.181, p = 0.0174; matches the formulas and SciPy.

## Limitations
- **R's `ptukey` is imprecise at low df.** Against the exact two-group case its error is below 1e-7 at 5 or more df and up to 1.5e-4 between 2 and 5. Below 2 df it is undefined, so the analysis is refused with a reason. The test tolerance was declared as 1e-7 first and failed below 5 df; it is now 2e-4 there.
- **Games–Howell has no published numerical reference here.** The 1976 paper was verified by metadata only, not read. The checks above are computational.
- **Dunnett's test** (treatments against a control) needs the R package `mvtnorm`, which is not installed. *Superseded 2026-12-13:* mvtnorm was installed with the owner's approval and Dunnett was added as a third procedure (ADR-022).
- ω² has no interval. Welch results carry no η² interval.

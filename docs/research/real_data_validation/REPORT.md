# Real-data survey and validation report — 2026-11-16

Owner approval (2026-11-16): read each catalogued dataset where available, recommend analyses, assign each to PyR stateplot's tools, and load the assigned data into PyR stateplot.

- **Reproduce:** `uv run python scripts/validation/real_data_survey.py`.
- **Machine-readable record:** [`survey.json`](survey.json) holds licences, sources, SHA-256 checksums, profiles, PyR identifiers and every number below.
- **Where the data are:** only in the git-ignored `validation_data/` folder. Nothing external is in the repository, and nothing is approved for bundling.
- **PyR project:** `validation_data/projects/Real-data validation`. Open it with File › Open Project.
- **Runtime:** R 4.5.2, stats 4.5.2 and jsonlite 2.0.0, matching `r-runtime/renv.lock`, with Python 3.13.15.

## Summary

| | Count |
|---|---|
| Catalogue entries | 19 |
| Read (licence/terms checked first) | 13 |
| Not read: available, but no applicable tool yet, plus size, install or terms reasons | 4 |
| Excluded on licence grounds | 2 |
| Datasets loaded into PyR stateplot | 25 (NIST counts as 11 files) |
| Designs created and validated | 14 (all valid) |
| Analyses run | 12 one-way ANOVA + Tukey, each in two revisions (before and after a numerical fix) |

PyR stateplot has one statistical tool so far: **one-way ANOVA with Tukey HSD on independent experimental units** (P4). It also has import and design validation (P2, P3). A dataset was analysed only when that tool is the right method for its design. Every other dataset is assigned to the recommended method and marked *pending tool*.

## What the survey found

1. **Certified numerical check (NIST StRD, SRD 140)** — lower and average difficulty pass. All 8 datasets of lower and average difficulty agree with the certified values to LRE 9.9–15, meeting the criterion declared before comparison (LRE ≥ 6). This includes the two sets of observed real measurements: SiRstv (silicon resistivity, LRE 13.1) and AtmWtAg (atomic weight of silver, LRE 10.2).
2. **The three higher-difficulty sets (SmLs07–09) do not meet the criterion** (LRE 3.9–4.0).
   - **Cause:** the inputs. Values such as 1000000000000.4 carry 13 constant leading digits and cannot be stored exactly as 64-bit floats. Exact rational arithmetic on the stored values gives a between-groups sum of squares of 1.680156 instead of 1.68, which caps any double-precision calculation at LRE ≈ 4.0.
   - **What it is not:** R's numerical method on those values. The survey also found that this method could be improved, and it was (point 3).
3. **Numerical fix in the analysis engine.** The first run (revision 1) agreed with the exact result for the stored values to only 4.8–7.2 digits on SmLs07–09. The R script now centres the response on its mean before fitting. This changes no statistic in exact arithmetic, only rounding. After the fix, revision 2 agrees with the exact result to 12.8–15 digits on every dataset. Against the certified values it reaches the 64-bit ceiling wherever the input limits accuracy (SiRstv, AtmWtAg, SmLs04–09). Where the stored values are exact (SmLs01–03), it agrees to 13.0–14.9 digits. Both revisions are kept in the project, each with the R script checksum.
4. **Real data exposed an identifier problem: penguins.** `Individual ID` in `penguins_raw.csv` is not unique (344 rows, 190 distinct IDs, 94 IDs under more than one species). The design validator refused to treat it as an experimental-unit ID. Study + species + ID is unique, but 60 species/ID pairs occur in two seasons. Whether these are the same birds is not documented, so independence is left for scientific review and no design was created.
5. **Real data exposed a type-suggestion limit: wine quality (red).** Two columns look like whole numbers in the first 200 preview rows but contain decimals later (row 355 onwards). The import refused with the affected rows listed, as designed. It succeeded after the columns were re-declared as decimal numbers, and both attempts are in the import journal.
6. **Repeated measurements are not counted as units.** ChickWeight gives 50 chicks from 578 rows and sleepstudy 18 subjects from 180 rows. Both were refused as independent-groups designs.

## Dataset by dataset

Licence column: what was checked at the source on 2026-11-16. "Local use" means the data are read on this machine for evaluation; none is redistributed.

| # | Dataset | Access and terms | Read | Design (from the data) | Recommended analysis | PyR tool | Loaded / result |
|---|---|---|---|---|---|---|---|
| 1 | **NIST StRD ANOVA** (11 files), DOI 10.18434/T43G6C | NIST Standard Reference Database 140: free SRD, copyrighted under the SRD Act; published to evaluate statistical software. Local evaluation use only, not bundled | Yes | One factor, 2–9 treatments, 5–2001 replicates per cell; SiRstv and AtmWtAg are observed measurements, SmLs01–09 generated | One-way fixed-effects ANOVA (certified) | **One-way ANOVA — available** | Loaded; 11 designs valid; ANOVA run. See the NIST table |
| 2 | **PlantGrowth** (R datasets 4.5.2; Dobson 1983) | Part of R; local use | Yes | 30 plants, 3 groups × 10 (ctrl, trt1, trt2); one row per plant | One-way ANOVA. Follow-up: Dunnett for treatments against control; Tukey for all pairs. Welch ANOVA if variances differ (delacre-2017-welch-default) | **One-way ANOVA + Tukey — available**; Welch (2026-12-11) and Dunnett (2026-12-13) available since | Loaded; design valid; ANOVA F(2, 27) = 4.846, p = 0.0159. See below |
| 3 | **InsectSprays** (R datasets; Beall 1942, doi 10.1093/biomet/32.3-4.243) | Part of R; local use | Yes | 72 plots, 6 sprays × 12 | Counts: Poisson / negative-binomial GLM, or ANOVA on a documented variance-stabilising transformation as in Beall (1942) | Pending (GLM / transformation workflow) | Loaded; design valid (72 units); ANOVA deliberately not run |
| 4 | **Iris** (UCI 53, DOI 10.24432/C56C76) | CC BY 4.0 (attribution) | Yes | 150 plants, 3 species × 50; 4 measurements | Multivariate: MANOVA / linear discriminant analysis / PCA. UCI's values differ from Fisher's published ones | Pending (multivariate) | Loaded; design valid (150 units); not run |
| 5 | **Palmer penguins** v0.1.0 (Horst, Hill & Gorman 2020) | CC0 1.0 (package licence) | Yes | 344 rows; `Individual ID` not unique (see finding 4); 2 body-mass and 11 sex values missing | Species × sex linear model / two-way ANOVA; Welch if variances differ; explicit handling of missing values | Pending: unit identity needs review (two-way ANOVA available since M5 slice 2) | Loaded; design **not created** (identifier review) |
| 6 | **ChickWeight** (R datasets; Crowder & Hand 1990) | Part of R; local use | Yes | 50 chicks, 4 diets, 578 repeated weights | Linear mixed model (diet × time, chick random effects) or growth curves; never treat rows as chicks (lazic-2010) | Pending (mixed models) | Loaded; proposal: 50 units from 578 rows; refused as independent groups |
| 7 | **sleepstudy** (lme4 2.0.6; Belenky et al. 2003) | GPL ≥ 2 package; local use | Yes | 18 subjects × 10 days | Linear mixed model with random intercept and slope per subject | Pending (mixed models) | Loaded; proposal: 18 units from 180 rows; refused |
| 8 | **Orange** (R datasets) | Part of R; local use | Yes | 5 trees × 7 ages | Nonlinear (logistic) mixed growth model | Pending (nonlinear models) | Loaded (35 rows); no between-tree factor |
| 9 | **rats** (survival 3.8.6; Mantel et al. 1977) | LGPL ≥ 2 package; local use | Yes | 100 litters × 3 rats; time, status, treatment, sex | Survival: Kaplan–Meier, Cox model stratified by litter or with a frailty term | Pending (survival) | Loaded (300 × 5) |
| 10 | **pbc** (survival 3.8.6; Fleming & Harrington 1991) | LGPL ≥ 2 package; local use | Yes | 418 patients (312 randomised + 106 followed); censored times | Survival: KM, Cox PH, analysing the randomised cohort separately | Pending (survival); two-way ANOVA used only to exercise the method (M5) | Loaded (418 × 20); albumin by trt × sex in the 312 randomised patients agrees with an independent implementation (M5 slice 2) |
| 11 | **Wine quality** (UCI 186, DOI 10.24432/C56S3T; the catalogue had a typo) | CC BY 4.0 | Yes | Red 1,599 and white 4,898 wines; 11 physicochemical predictors; ordinal quality score | Multiple or ordinal regression; reproduce only the paper's specified models (Cortez et al. 2009) | Pending (regression) | Loaded (red after re-declared types, finding 5; white) |
| 12 | **Bike sharing** (UCI 275, DOI 10.24432/C5W894) | CC BY 4.0 | Yes | 731 daily and 17,379 hourly records, 2011–2012 | Count regression (Poisson / negative binomial) with temporal dependence; time-series models | Pending (regression, time series) | Loaded (day 731 × 16, hour 17,379 × 17) |
| 13 | **Concrete strength** (UCI 165, DOI 10.24432/C5PK67) | CC BY 4.0 | Yes | 1,030 mixtures, 8 quantitative predictors | Multiple / nonlinear regression (Yeh 1998) | Pending (regression) | Loaded (1,030 × 9) from UCI's CSV export; the original `.xls` cannot be imported (PyR reads `.xlsx`) |
| 14 | **Electricity load** (UCI 321, DOI 10.24432/C58C86) | CC BY 4.0 | **No** | 370 series × 140,256 timestamps (678 MB text, 249 MB ZIP) | Multiple seasonal time series | Pending (time series) | Not downloaded: size, and no applicable tool yet. Fetch when large-data/time-series work starts |
| 15 | **airway / GSE52778** (Himes et al. 2014) | Bioconductor package (LGPL source); GEO data terms not reviewed | **No** | 4 cell lines × treated/untreated; gene counts | Negative-binomial GLM (DESeq2/edgeR) with a paired design; FDR (benjamini-hochberg-1995) | Pending (RNA-seq) | Not downloaded: needs Bioconductor packages (not approved) and a GEO terms review |
| 16 | **QIIME 2 Moving Pictures** | Data terms unresolved | **No** | 2 people × 4 body sites × 5 times; 16S reads | Alpha/beta diversity, PERMANOVA, longitudinal models | Pending (microbiome) | Not downloaded: terms unresolved |
| 17 | **NHANES** (CDC) | Public-use; cycle and module not chosen, terms to confirm | **No** | Complex multistage survey | Design-based estimation with weights, strata and PSUs | Pending (survey) | Not downloaded: no cycle or published analysis selected |
| 18 | **Lord et al. 2020 Data S1** | CC BY-NC-SA 4.0 (article) | **Excluded** | — | — | — | Use a synthetic nested fixture instead |
| 19 | **Jensen et al. 2018 supplement** | Publisher copyright | **Excluded** | — | — | — | Design used only as a description |

## NIST StRD: certified values against PyR

LRE is the log relative error, roughly the number of agreeing significant digits; values are capped at 15. Each figure is the minimum over the 9 certified quantities (df, sums of squares, mean squares, F, R², residual SD). The criterion LRE ≥ 6 against the certified values was declared before comparison and is provisional, project-chosen and for review.

| Set | Difficulty | Rows | Ceiling for 64-bit input | Rev 1 vs certified | **Rev 2 vs certified** | Rev 2 vs exact (stored values) | Meets LRE ≥ 6 |
|---|---|---:|---:|---:|---:|---:|---|
| SiRstv (observed) | lower | 25 | 13.06 | 12.76 | **13.06** | 15.00 | yes |
| SmLs01 | lower | 189 | 15.00 | 15.00 | **14.92** | 15.00 | yes |
| SmLs02 | lower | 1,809 | 15.00 | 14.19 | **14.18** | 14.22 | yes |
| SmLs03 | lower | 18,009 | 15.00 | 12.98 | **12.98** | 12.98 | yes |
| AtmWtAg (observed) | average | 48 | 10.15 | 9.11 | **10.15** | 15.00 | yes |
| SmLs04 | average | 189 | 10.05 | 10.05 | **10.05** | 14.87 | yes |
| SmLs05 | average | 1,809 | 9.94 | 9.94 | **9.94** | 13.65 | yes |
| SmLs06 | average | 18,009 | 9.94 | 9.94 | **9.94** | 12.81 | yes |
| SmLs07 | higher | 189 | 4.03 | 4.03 | **4.03** | 15.00 | **no** |
| SmLs08 | higher | 1,809 | 3.92 | 3.92 | **3.92** | 14.18 | **no** |
| SmLs09 | higher | 18,009 | 3.91 | 3.91 | **3.91** | 13.76 | **no** |

**Ceiling for 64-bit input** is the LRE of the *exact* ANOVA of the stored 64-bit values against the certified decimal values. No double-precision calculation can exceed it. Reaching LRE ≥ 6 on SmLs07–09 would need decimal or extended-precision import. That is not implemented, and it is recorded as an open item.

## PlantGrowth: one-way ANOVA with Tukey HSD (revision 2)

| Quantity | PyR (R) | SciPy (independent implementation) |
|---|---|---|
| F(2, 27) | 4.846087862380136 | 4.846087862380136 (relative difference about 1e-15) |
| p | 0.015909958325622937 | 0.015909958325622926 |
| Group means (SD), n = 10 each | ctrl 5.032 (0.583), trt1 4.661 (0.794), trt2 5.526 (0.443) | — |
| trt1 − ctrl | −0.371, 95% CI −1.062 to 0.320, p_adj 0.391 | p_adj 0.391 |
| trt2 − ctrl | 0.494, 95% CI −0.197 to 1.185, p_adj 0.198 | p_adj 0.198 |
| trt2 − trt1 | 0.865, 95% CI 0.174 to 1.556, p_adj 0.0120 | p_adj 0.0120 |
| Diagnostics (review only) | Shapiro–Wilk W 0.966, p 0.438; Brown–Forsythe F 1.12, p 0.341; SD ratio 1.79 | — |

**Limitation:** the published source (Dobson 1983) was not available here, so this is agreement with an independent implementation, not a reproduction of a published result.

**Scientific note:** for treatments compared with a control, Dunnett's procedure is the natural comparison family. Tukey's all-pairs family is wider than the question needs.

## Update 2026-12-11: new R script and PlantGrowth under Welch (ADR-012)

The R script gained Welch's test, so every analysis was run again as a new revision. All NIST figures are identical to revision 2.

PlantGrowth with the now-recommended analysis:

| Quantity | PyR (R) | Independent check |
|---|---|---|
| Welch's F | 5.1810 on 2 and 17.13 df, p = 0.01739 | Welch formula in Python: identical to 12 digits |
| trt1 − ctrl | −0.371, 95% CI −1.172 to 0.430, adjusted p 0.4746 | SciPy: p 0.4746 |
| trt2 − ctrl | 0.494, 95% CI −0.101 to 1.089, adjusted p 0.1129 | SciPy: p 0.1129 |
| trt2 − trt1 | 0.865, 95% CI 0.114 to 1.616, adjusted p 0.0237 | SciPy: p 0.0237 |
| Effect size | η² 0.264, ω² 0.204 | — |

Both tests lead to the same reading of these data. They are reported together here only to check the software; a study should report the test chosen in advance.

## Update 2026-12-11: graphs and figures (P5, ADR-010)

Run with `scripts/validation/real_data_graphics.py`; results in `graphics.json`. The tolerance, a relative difference of 1e-12, was set before the first comparison.

| Check | Data | Reference | Largest relative difference |
|---|---|---|---|
| n, quartiles, median and whiskers of each box (calculated in Python) | PlantGrowth, 3 groups | R `quantile(type = 7)` and the 1.5 IQR rule | 2.0e-16 |
| Same | InsectSprays, 6 groups | same | 0 |
| Means and 95% confidence intervals handed to the renderer | PlantGrowth (Welch, revision 2) | R `t.test` for each group | 1.7e-16 |

All 30 and 72 observations were drawn. A two-panel PlantGrowth figure was exported as PDF, PNG, SVG and TIFF; the sizes were correct and the figure was checked by eye. It shows Welch's F(2, 17.1) = 5.181, p = 0.017, and Games–Howell p = 0.47, 0.11 and 0.024, as stored.

The R script changed again (it now stores group intervals), so every analysis has a new revision. The NIST figures are identical to the previous revision.

**Limitations:**
- The interval check uses R on both sides, by different functions. It shows that the right numbers reach the graph; it is not an independent check of R.
- InsectSprays holds counts. It was used to check the drawing only; a one-way ANOVA is not recommended for it.
- The comparison covers the numbers handed to the renderer. Separate automated tests check where they land on the page.
- No published figure was reproduced.

**Status:** awaiting scientific review.

## Update 2026-12-12: paired and two-factor designs (M4, ADR-019)

Run with `scripts/validation/real_data_designs.py`; results in `designs.json`. The script reads the two local sources below (no download) and works in a temporary project, so the validation project is unchanged. Every count from the application is compared with a plain-CSV count made independently in the same script.

| Check | Data | Application | Independent count |
|---|---|---|---|
| Rows after the recorded filter (days 0 and 21 kept) | ChickWeight | 95 | 95 |
| Independent units (chicks) in the same-unit paired design | ChickWeight | 50 | 50 |
| Complete pairs / incomplete pairs | ChickWeight | 45 / 5 | 45 / 5 |
| Chicks without a day-21 weight, named in the warning | ChickWeight | 8, 15, 16, 18, 44 | 8, 15, 16, 18, 44 |
| One-way ANOVA refuses the paired design; the rows as independent groups are refused | ChickWeight | yes / yes | — |
| Units from `Individual ID` (rows) | Penguins (raw) | 190 (344) | 190 (344) |
| IDs with several rows / under several species / with conflicting sex | Penguins (raw) | 114 / 94 / 31 | 114 / 94 / 31 |
| Species × sex design refused | Penguins (raw) | yes | — |

- **ChickWeight.** The paired design is valid with one warning naming the five chicks that have no day-21 weight. The design does not drop them; the analysis will have to report them. The data file does not say why they have no weight; no reason is assumed. Days 0 and 21 were chosen to exercise the design check; this is not an analysis plan.
- **Penguins.** As in the 2026-11-16 survey (finding 4), `Individual ID` cannot be the unit. Under the two-factor design the application now also reports the IDs with conflicting sex. `NA` was declared as the missing-value marker at import, because R writes missing values that way; it is not assumed.
- **A bug found by the real data, fixed:** the per-outcome `incomplete_pair` warning repeated the chicks that lacked a row (already reported) instead of naming only units with a missing value. A Python `defaultdict` read had added the missing condition. The unit test that now pins this down fails on the old code.

**Limitations:** these checks cover design structure and counts, not statistics. Paired and two-factor analyses come in M5. Matched-pairs designs were tested on synthetic data only; no suitable approved local dataset with a pair identifier was available, and this is recorded as a gap.

**Status:** design checks match the independent counts; awaiting scientific review.

## Update 2026-12-12: two-group comparisons (M5 slice 1, ADR-020)

Run with `scripts/validation/real_data_comparisons.py`; results in `comparisons.json`. The script uses the same two local sources (no download) in a temporary project. Every statistic from the application (R) is compared with SciPy 1.18 run on the plain CSV in the same script. The relative tolerance of 1e-9 was declared before the run. All 29 checks agree.

| Check | Data | Application (R) | SciPy on the CSV |
|---|---|---|---|
| Rows after the recorded filter (trt2 left out) | PlantGrowth | 20 | 20 |
| Welch's t, df, p | PlantGrowth trt1 − ctrl | t = −1.19126, df = 16.5236, p = 0.250383 | same within 1e-9 |
| Difference in means, Welch 95% CI | PlantGrowth | −0.371 (−1.0295 to 0.2875) | same |
| Student's t, p, 95% CI | PlantGrowth | t(18) = −1.19126, p = 0.249023, −1.0253 to 0.2833 | same |
| Cohen's d_s, Hedges' g_s | PlantGrowth | −0.53275, −0.51018 | from their definitions: same |
| Mann–Whitney W, p (normal approximation: 4.17 occurs in both groups) | PlantGrowth | W = 32.5, p = 0.198596 | same |
| Rank-biserial r | PlantGrowth | −0.35 | from U: same |
| Default policy refuses the incomplete pairs | ChickWeight day 0 vs 21 | `incomplete_pairs` | — |
| Pairs analysed / left out (recorded policy) | ChickWeight | 45 / chicks 8, 15, 16, 18, 44 | 45 / same chicks |
| Paired t, df, p | ChickWeight 21 − 0 | t = 16.5808, df = 44, p = 1.5e-20 | same |
| Mean difference, 95% CI | ChickWeight | 177.62 g (156.03 to 199.21) | same |
| Cohen's d_z | ChickWeight | 2.4717 | from the differences: same |
| Wilcoxon V, p (normal approximation: tied differences) | ChickWeight | V = 1035, p = 5.35e-9 | same |

- R's own warnings about ties ("cannot compute exact p-value with ties") are kept with the Mann–Whitney and Wilcoxon results, which therefore complete *with warnings*.
- The draft text for ChickWeight states that 5 pairs were left out as chosen before the analysis. Its checklist asks the author why their values are missing. The data file does not say why these chicks have no day-21 weight. If they died or were removed, leaving them out is a complete-case analysis that may be biased; the software cannot decide this.
- Days 0 and 21 and the pooling over the four diets exercise the methods; they are not an analysis plan for ChickWeight. Likewise, ctrl against trt1 is one of the three PlantGrowth comparisons, chosen only to test the two-sample methods.
- **A precision warning found by testing, fixed:** with a fixed ±10 search bracket, R's noncentral `pt` warned "full precision may not have been achieved" at a bracket end far from the root (5 synthetic pairs). The bracket now grows from t in doubling steps.

**Limitations:** no published analysis of these comparisons was available, so this is agreement with an independent implementation, not reproduction of a published result. The Hodges–Lehmann estimates and intervals under the normal approximation are not checked independently (ADR-020). Matched-pairs comparisons were tested on synthetic data only. Citation gaps are listed in ADR-020.

**Published reference added later the same day (owner approval):** R's `sleep` data (Student 1908, Illustration I; `validation_data/sources/r-sleep/sleep.csv`, exported from R 4.5.2 as for the other R datasets) were run as a same-unit paired design through the app (10 patients, paired t-test). Student's printed figures for the difference column (drug 2 − drug 1), read from the Wikisource transcription of the paper:

| Quantity | Student (1908), as printed | PyR (R) | Rule |
|---|---|---|---|
| Mean difference | 1.58 | 1.58 | equal at 2 decimals |
| S.D. (divisor n, as Student defines it) | 1.17 | 1.1669 (from the stored SD 1.2300 × √(9/10)) | equal at 2 decimals |
| z = mean / S.D. | 1.35 | 1.3540 | equal at 2 decimals |
| Probability that the mean is positive | .9985 (his table, interpolated) | 0.99858 (1 − p/2; t(9) = 4.0621, two-sided p = 0.002833) | absolute 0.0005, **set after seeing the value** |

- All agree. The first three are the strict comparison; the probability is a loose check, because Student interpolated in a 4-decimal table (for drug 1 alone his .8873 differs from the exact t probability .8912 by 0.004).
- The transcription gives patient 5 under drug 1 as −1.0, which contradicts its own printed mean (0.75) and difference (0.0). R's value (−0.1) reproduces every printed mean and S.D., so the transcription is wrong there. The figures were not checked against a scan of the 1908 paper.

**Status:** agreement with SciPy on real data; the paired t-test also reproduces a published analysis at its printed precision; awaiting scientific review; not Verified.

## Update 2026-12-12: two-way ANOVA (M5 slice 2, ADR-021)

Run with `scripts/validation/real_data_two_way.py`; results in `two_way.json`. The script reads the local pbc file (no download) in a temporary project. The app's results (R) are compared with the independent Python implementation used by the reference tests (`tests/fixtures/two_way_reference.py`: Type III from hypotheses on the cell means, Type II from nested NumPy least squares, SciPy for p-values, intervals and diagnostics), run on the plain CSV. Tolerances were declared before the run: relative 1e-9; partial η² interval bounds absolute 1e-7; Shapiro–Wilk W absolute 1e-6 and p absolute 1e-4. All 71 checks agree.

**Data:** pbc, serum albumin (g/dl) by treatment (trt 1 = D-penicillamine, 2 = placebo) × sex. A recorded filter leaves out the 106 patients without a treatment value (followed but not randomised): 418 rows → 312 patients. Cells: 1 × f 137, 1 × m 21, 2 × f 139, 2 × m 15 (unbalanced). Design validation: valid with warnings.

| Term | Type II: F(1, 308), p | Type III: F(1, 308), p | Partial η² (95% CI), Type II |
|---|---|---|---|
| trt | 0.0437, 0.835 | 0.459, 0.499 | 0.00014 (0 to 0.0122) |
| sex | 0.824, 0.365 | 0.554, 0.457 | 0.0027 (0 to 0.0258) |
| trt × sex | 1.092, 0.297 | 1.092, 0.297 | 0.0035 (0 to 0.0283) |

- Residual: 308 df, SS 54.4888 (both types). Cell means (SD): 3.498 (0.444), 3.633 (0.430), 3.526 (0.387), 3.503 (0.488).
- Diagnostics (review only): Shapiro–Wilk of the residuals W = 0.9800, p = 0.00024; Brown–Forsythe F = 1.377, p = 0.250; SD ratio 1.26.
- The two types differ for the main effects because the cells are unbalanced, and agree for the interaction, as expected. Every number above agrees with the independent implementation.
- Albumin was measured at entry, before treatment could act, and sex was not randomised. These data exercise the method; they are not an analysis plan for pbc.
- **A misleading diagnostic found by testing, fixed (also in one-way ANOVA):** with exactly two units in every group or combination, the Brown–Forsythe test is undefined, but the one-way script reported F ≈ 10³⁰ and p ≈ 10⁻⁴⁶. Both scripts now mark it as not computed and say why. None of the real-data results reported above had two units per group.

**Limitations:** no published two-way analysis of these variables was available, so this is agreement with an independent implementation, not reproduction of a published result. Penguins (species × sex) remain unanalysed until the identifier question (finding 4) is reviewed. Citation gaps, including the choice between Type II and Type III, are listed in ADR-021.

**Status:** agreement with an independent implementation on real data; awaiting scientific review; not Verified.

## Update 2026-12-13: Dunnett and the Kruskal–Wallis test (M5 slice 3, ADR-022)

Run with `scripts/validation/real_data_dunnett_kruskal.py`; results in `dunnett_kruskal.json`. The script reads the local PlantGrowth and InsectSprays files (no download) in a temporary project and compares the app's results (R) with independent implementations on the plain CSV:
- for Dunnett, the reference integral of `tests/fixtures/dunnett_reference.py` and SciPy `stats.dunnett`;
- for Kruskal–Wallis, SciPy `kruskal` with the reference Dunn and Holm calculations of `tests/integration/test_r_kruskal.py`.

Tolerances were declared before the run: Dunnett p absolute 1e-9, critical value and limits 1e-8 (limits in standard errors), SciPy's Monte Carlo Dunnett 1e-3 on p, everything else relative 1e-12. **All 111 checks agree.** Both designs validated as valid.

**PlantGrowth, Dunnett against ctrl** (classical F(2, 27) = 4.846 as before; two-sided critical value 2.3334 on 27 df):

| Comparison | Difference | 95% simultaneous CI | Adjusted p |
|---|---|---|---|
| trt1 − ctrl | −0.371 | −1.022 to 0.2795 | 0.323 |
| trt2 − ctrl | 0.494 | −0.1565 to 1.145 | 0.153 |

The run's mvtnorm cross-check differed by 1.3e-15 (mvtnorm computes two comparisons exactly). The earlier scientific note on this page asked for Dunnett as the natural family for PlantGrowth; it is now available.

**PlantGrowth, Kruskal–Wallis:** H(2) = 7.988, p = 0.0184 (chi-squared approximation; 2 tied values); ε² = 0.275. Dunn with Holm: trt1 − ctrl z = −1.118, adjusted p = 0.264; trt2 − ctrl z = 1.689, adjusted p = 0.182; trt2 − trt1 z = 2.807, adjusted p = 0.0150.

**InsectSprays, Kruskal–Wallis:** H(5) = 54.69, p = 1.5e-10; 67 of the 72 counts are tied with another (tie correction 0.996); ε² = 0.770. Dunn with Holm separates sprays C, D and E from A, B and F (9 of the 15 pairs with adjusted p below 0.05; the other 6 pairs above 0.5). Counts were analysed on their original scale: a rank test needs no transformation. Beall's (1942) transformation-based ANOVA, or a count model, remains the analysis this dataset's row above recommends.

**Limitations:** no published Dunnett or Kruskal–Wallis analysis of these data was available, so this is agreement with independent implementations, not reproduction of a published result. The worked examples in Dunnett (1955) and Kruskal and Wallis (1952) are candidate published checks; their data are in the owner's copies of the papers, which were not read for this slice. Citation gaps (Dunn 1964, ε², the product-correlation reduction) are listed in ADR-022.

**Status:** agreement with independent implementations on real data; awaiting scientific review; not Verified.

**Published references added later the same day (owner approval):** the worked examples in Dunnett (1955, section II) and Kruskal and Wallis (1952, sections 2.1 and 2.2) were run through the app (`scripts/validation/published_dunnett_kruskal.py`; record `published_dunnett_kruskal.json`). The papers are the owner's copies, identified by the checksums in `docs/research/open_access_sources.json`. The Kruskal–Wallis paper is an image-only scan, so its pages were rendered and read as images. The papers are copyrighted and their catalogue entries say not to copy their tables into the repository, so the transcribed example data are **not stored here**; the record holds each data file's SHA-256, and the script takes the folder as an argument. Before the app was run, the transcriptions were checked against every printed sum, mean, variance and rank sum (the pigs also against ΣT = 960), and the comparison rules were written down (in the script's `RULES`): printed figures at their printed precision; Dunnett's table critical values within stated bounds, because he says his two-sided tables are conservative and only approximate for unequal sizes.

| Example | What was compared | Result |
|---|---|---|
| Dunnett (a): fabric, a standard and three processes, 3 each | means, s² = 19, s, SE of a difference, df 8, differences, two-sided limits | All agree. Our critical value 2.880 against his conservative 2.94, as he describes; our limits (0.75, 21.25), (−8.25, 12.25), (−15.25, 5.25) lie inside his (0, 22), (−9, 13), (−16, 6), which use the allowance rounded to 11 |
| Dunnett (b): blood counts, groups of 6, 4 and 5 | sums, means, s² = 1.3805, s, df 12, two-sided limits | All agree except one printed limit. Our critical value 2.513 against his 2.50 from equal-n tables. Drug B (0.840, 4.416) against (0.85, 4.41). **Drug A: ours (−1.256, 2.556) against printed (−0.25, 2.55): fails the rule.** The printed −0.25 contradicts the paper's own arithmetic on the same line (8.90 − 8.25 − 1.90 = −1.25), so it looks like a misprint; ours is within 0.01 of −1.25 |
| Kruskal–Wallis 2.1: bottle caps, 5, 3 and 4 days, no ties | rank sums, H = 5.656, χ² p = 0.059, df, no tie correction | All agree |
| Kruskal–Wallis 2.2: pig birth weights, 8 litters, 56 pigs, 47 tied values | rank sums, ΣT = 960, correction 0.9945, H before correction 18.464, H = 18.566, χ² p = 0.010 | All agree except H at its last digit. **Ours 18.5654 against printed 18.566: fails the rule.** The paper divides its rounded intermediates (18.464 / 0.9945 = 18.5661); ours uses the unrounded ones, and both printed intermediates agree with ours |
| Classical one-way ANOVA printed with each Kruskal–Wallis example (an extra check of the ANOVA) | F and p | p agrees for both (0.051, 0.011). **F does not: caps ours 4.2198 against printed 4.2284; pigs ours 2.9913 against printed 2.987. Unexplained.** Ours equals SciPy `f_oneway` on the same data. The caps digits were re-read on a high-resolution render and no change of one or two values that keeps the printed ranks gives 4.2284. The pig F is quoted from Snedecor, whose book is not available here |

- **54 of 58 checks pass.** The 4 failures stay failures in the record; the explanations above were written after the run and change no rule.
- Not compared at the time: Dunnett's one-sided limits and Kruskal and Wallis's exact probabilities, because the app did not yet compute them (both added later the same day; see below). Their improved small-sample approximations (0.044 and 0.045 for the caps; 0.006 and 0.005 for the pigs) are not compared: the app does not compute them. Dunn's comparisons and ε² appear in neither paper, so they still have no published reference.
- Pages 586–587 of the Kruskal–Wallis paper give H, the tie correction 1 − ΣT/(N³ − N) and their combination (equations 1.2–1.4), which settles the formulas the catalogue entry had flagged as garbled by OCR; they match the implementation.

**Status (published references):** Dunnett's two-sided comparisons and the Kruskal–Wallis H test reproduce the published worked examples at the printed precision, apart from one apparent misprint and one rounding difference in the papers. Awaiting scientific review; not Verified.

**Exact Kruskal–Wallis p-values and one-sided Dunnett (added later on 2026-12-13, at the owner's request; ADR-022 Decision 3).** The same script, rerun with new checks whose rules were written before each run. The earlier checks give the same outcomes. **169 of 187 checks pass** (record `published_dunnett_kruskal.json`, run 12:40 UTC; the 18 failures are the 4 above and 14 Table 6.1 rows).

| Check | What was compared | Result |
|---|---|---|
| Caps, exact p | our exact p against the printed 0.049 (their Table 6.1, sizes 5, 4, 3) | **Pass:** 0.04863, exact by enumeration of all 27,720 assignments. The pigs (more than 10 million assignments) correctly fall back to the chi-squared approximation |
| Kruskal and Wallis's Table 6.1 (exact probabilities for three groups of up to five) | every row whose groups all have at least two units (112 rows): the app run on the ranks 1..N arranged to give the tabled H, against the tabled probability at 3 decimals | **98 of 112 pass.** For the 109 rows whose H can occur, the app equals an independent enumeration of every assignment in exact fractions. The 14 failures are in the printed table: 3 printed H values cannot occur for their group sizes ((4, 2, 2) 4.3750; (4, 3, 2) 6.4222 and 4.4667); the whole (4, 3, 2) and (5, 3, 3) blocks and the (4, 3, 3) row at H = 4.7091 differ from the enumeration (and no other group sizes up to five fit those blocks); 3 rows differ in the last digit ((4, 4, 4) at 5.6538: 0.0545 against .054; (5, 4, 2) at 5.2682: 0.0505 against .050; (5, 5, 5) at 7.98: 0.0105 against .010). The table otherwise rounds (99 of 112 rows match when rounded, 47 when truncated). Cause not determined; whether a published correction exists was not checked |
| Dunnett (a), one-sided lower limits ("exceeds the standard by at least") | critical value against the printed 2.42 (Table 1a; computed without approximation, the paper says); allowance against 9; lower limits 2, −7, −14 within 0.52 (allowance rounded to whole lb); no upper limit | **All pass.** Critical value 2.4165; allowance 8.600 (printed 9 from 2.42 × 3.56 = 8.6); lower limits 2.40, −6.60, −13.60; upper limits null |
| Dunnett (b), one-sided upper limits ("raises the blood count by at most") | critical value within 0.05 of the printed 2.11 (equal-n table, approximate for 6, 4, 5); allowances 1.60 and 1.50 within 0.05; upper limits 2.25 and 4.13 within 0.06; no lower limit | **All pass.** Critical value 2.1211; allowances 1.609 and 1.509; upper limits 2.259 and 4.137; lower limits null |
| Dunnett Table 1a entry, p = 2, df 12 | the app on three equal groups of 5 (synthetic values; the critical value depends only on sizes and df) against the printed 2.11 | **Pass:** 2.1081 |

- The tie-conditional exact p-value (permuting mid-ranks) has no published reference: Table 6.1 assumes no ties. It is checked against brute-force enumeration in `tests/integration/test_r_kruskal.py`.

**Status:** exact Kruskal–Wallis p-values and one-sided Dunnett limits reproduce the published values, apart from 14 rows of Table 6.1 where the printed table disagrees with exact enumeration. Awaiting scientific review; not Verified.

## M5 slice 4: correlation and linear regression (2026-12-18)

**What was run:** `scripts/validation/real_data_variables.py` (record `variables.json`) imports four local, licence-checked sources into a temporary project, makes a measured-variables design for each, and runs the analyses through the app in R. The concrete and wine tables have no identifier, so the script adds a row number; the sleep and orange-tree tables are long, so it puts the two values of each patient or tree side by side. No value is changed and nothing is downloaded. Tolerances were written in the script before the run.

**References (independent of R):** SciPy `pearsonr`, `spearmanr` and `shapiro`; every ordering of the ranks for the exact p-value; the counted null distribution for AS 89; for regression, NumPy SVD least squares with textbook formulas, the hat matrix from a QR decomposition, and a refit without each unit for studentized residuals and Cook's distance.

| Data | Analysis | Result from the app |
|---|---|---|
| UCI concrete, 1,030 rows | strength on cement | slope 0.07958 (95% CI 0.07110 to 0.08807); R² = 0.2478 |
| UCI concrete, 1,030 rows | strength on all eight ingredient and age variables | R² = 0.6155, adjusted 0.6125; F(8, 1021) = 204.3; residual SE 10.40; VIF up to 7.49 (cement) |
| UCI red wine, 1,599 rows | Pearson, alcohol and density | r = −0.4962 (95% CI −0.5323 to −0.4583) |
| UCI red wine, 1,599 rows | Spearman, alcohol and quality score (heavily tied) | ρ = 0.4785, p < 0.001 (t approximation) |
| UCI red wine, 1,599 rows | Pearson, alcohol and quality score | r = 0.4762 (95% CI 0.4374 to 0.5132) |
| Student's sleep data, 10 patients | Pearson, the two drugs | r = 0.7952 (95% CI 0.3315 to 0.9494), p = 0.0060 |
| Student's sleep data, 10 patients | Spearman, the two drugs | ρ = 0.7818, p = 0.0117 (AS 89) |
| Orange trees, 5 trees | Pearson, girth at 118 and 1,582 days | r = 0.8392 (95% CI −0.1659 to 0.9891), p = 0.0755 |
| Orange trees, 5 trees | Spearman, the same, with ties | ρ = 0.7826, exact p = 0.2 (24 of 120 orderings) |

**Outcome:** all 145 checks agree.

**Limitations:**
- Agreement is with independent implementations. No published analysis of these exact models was available. Certified values for linear regression are in the NIST section below; correlation has none.
- The concrete and wine rows are **not known to be independent**: the concrete table holds mixtures tested at several ages, and both hold repeated rows. Independence was confirmed in the script only so that the method could run; the p-values and intervals are not scientific findings.
- The wine quality score is ordinal, so Pearson's r on it only exercises the method.
- A straight-line model of concrete strength ignores known curvature with age; the fit is a numerical check, not a recommended model.

### Certified reference: NIST StRD linear regression (2026-12-18)

**What was run:** `scripts/validation/nist_linear_regression.py` (record `nist_linear_regression.json`, with the SHA-256 of every file). The 11 files were downloaded on 2026-12-18 from NIST's public site with the owner's approval, after the terms were checked: NIST Standard Reference Database 140, copyrighted under the Standard Reference Data Act and published to evaluate statistical software. They are used locally in the git-ignored `validation_data/` and are not bundled; no certified table is copied here.

**Rules written before the run:** LRE (log relative error, about the number of agreeing digits) of at least 6 for every certified quantity: estimates, their standard deviations, the residual standard deviation, R² and F. The two no-intercept sets do not apply, because the app always fits an intercept. The two exact-fit sets must be refused. Any other refusal counts as a failure.

| Set | NIST difficulty | Outcome | Smallest LRE |
|---|---|---|---|
| Norris | Lower | Meets the criterion | 12.1 |
| Pontius | Lower | Meets the criterion | 12.4 |
| NoInt1, NoInt2 | Average | Not applicable (no intercept) | – |
| Longley | Higher | Meets the criterion | 12.8 |
| Wampler1, Wampler2 | Higher | Refused as exact fits, as required | – |
| Wampler3 | Higher | Meets the criterion | 9.5 |
| Wampler4 | Higher | Meets the criterion | 8.4 |
| Wampler5 | Higher | Meets the criterion, narrowly | 6.4 |
| **Filip** | Higher | **Fails: the app refuses to fit it** | – |

**Filip** is a polynomial of degree 10 whose powers are very nearly, but not exactly, linearly dependent. R's `lm` treats them as dependent at its tolerance of 1e-7, so the app stops and names the predictor. It gives no wrong coefficients, but it cannot analyse data this close to collinear, and its message calls the predictor calculable from the others when it is so only to that tolerance. Nothing was changed in response; loosening the tolerance would let through fits with few correct digits.

**Status:** agreement with independent implementations on real data, and with certified values for linear regression except Filip; awaiting scientific review; not Verified.

## M5 slice 5: descriptive statistics (2026-12-18)

**What was run:** `scripts/validation/real_data_descriptives.py` (record `descriptives.json`) describes local, licence-checked sources through the app in R, in a temporary project. Row numbers are added where a table has no identifier. No value is changed and nothing is downloaded. Tolerances were written in the script before the run.

**References (independent of R):** NumPy (mean, SD with n − 1, linear quantiles) and SciPy (t interval) on the source files read separately; for the sleep data, also the figures printed in Student (1908).

| Data | Described by | n (missing) | Mean (SD) |
|---|---|---|---|
| palmerpenguins, body mass (g) | Adelie | 151 (1) | 3700.7 (458.6) |
| | Gentoo | 123 (1) | 5076.0 (504.1) |
| | Chinstrap | 68 (0) | 3733.1 (384.3) |
| PlantGrowth, weight | ctrl | 10 (0) | 5.032 (0.583) |
| | trt1 | 10 (0) | 4.661 (0.794) |
| | trt2 | 10 (0) | 5.526 (0.443) |
| Student's sleep data, extra hours | drug 1 | 10 (0) | 0.75 (1.789) |
| | drug 2 | 10 (0) | 2.33 (2.002) |
| | difference, 2 − 1 | 10 (0) | 1.58 (1.230) |

The four penguin body measurements were also described as measured variables: 342 values each, 2 missing.

**Outcome:** all 149 checks agree. The mean difference in the sleep data equals the printed 1.58, and its SD, converted to Student's divisor n, the printed 1.17.

**Limitations:**
- The penguin rows are not known to be 344 different birds, so their intervals only exercise the method.
- The published comparison covers one mean and one SD. The next section adds a certified reference for the mean and SD; nothing certified covers the quantiles or the interval.
- The guided rules give advice, not numbers, so this check does not cover them. They are tested against their documented table, and whether the advice is scientifically right is for the review.

**Status:** agreement with independent implementations on real data and with two published figures; awaiting scientific review; not Verified.

### Certified reference: NIST univariate summary statistics (2026-12-18)

**Source:** NIST Standard Reference Database 140, all nine univariate sets, downloaded with the owner's approval and held only in the git-ignored `validation_data/`. Script: `scripts/validation/nist_univariate.py`. Record, with file checksums and agreement only: `nist_univariate.json`.

**Rule, fixed before the run:** log relative error (LRE, about the number of correct digits, capped at 15) of at least 6 for the certified mean and SD. The *ceiling* is the LRE of the exact mean and SD of the 64-bit values the project stores.

| Set | NIST difficulty | Values | LRE mean | LRE SD | Ceiling SD |
|---|---|---|---|---|---|
| PiDigits | lower | 5000 | 15.0 | 14.9 | 15.0 |
| Lottery | lower | 218 | 15.0 | 15.0 | 15.0 |
| Lew | lower | 200 | 15.0 | 15.0 | 15.0 |
| Mavro | lower | 50 | 15.0 | 13.1 | 13.1 |
| Michelso | not stated | 100 | 15.0 | 13.9 | 13.8 |
| NumAcc1 | lower | 3 | 15.0 | 15.0 | 15.0 |
| NumAcc2 | average | 1001 | 15.0 | 14.2 | 15.0 |
| NumAcc3 | average | 1001 | 15.0 | 9.5 | 9.5 |
| NumAcc4 | higher | 1001 | 15.0 | 8.3 | 8.3 |

**Outcome:** all nine sets meet the rule. On NumAcc3 and NumAcc4 the loss comes from storing the values in 64 bits, not from the calculation.

**Limitations:** the certified lag-1 autocorrelation is not checked, because the app does not calculate it. Lottery, Lew, Mavro and Michelso are observed data; the other five are constructed. Some sets are ordered series, so independence was confirmed only to let the method run, and the confidence interval was not assessed.

## Update 2026-12-18: scatter and line graphs (M6 slice 1, ADR-025)

Run with `scripts/validation/real_data_xy_graphs.py`; results in `xy_graphs.json`. Nothing was downloaded. The numbers handed to the renderer were compared with the source files, read again separately. Points had to be exactly equal; the tolerance for the line and band, a relative difference of 1e-8, was fixed before the run.

| Data | Graph | Result |
|---|---|---|
| Penguins, bill length and depth | Scatter by species | All 342 complete rows drawn in their own species; the 2 incomplete rows reported |
| Orange trees, circumference by age | Line for each of 5 trees | All 35 values in order of age; refused without the tree column |
| sleepstudy, reaction time by day | Line for each of 18 subjects | All 180 values in order of day; refused without the subject column |
| Concrete, strength on cement | Scatter with stored line and band | All 1,030 rows drawn; line and band equal the textbook formula to 4e-16 |
| Student's sleep data, two drugs | Scatter with stored correlation | Printed r, interval and p equal SciPy's, rounded |

**Outcome:** all 22 checks agree, including the PDF, PNG, SVG and TIFF exports of each graph.

**Limitations:** no published figure was reproduced. The concrete rows are not known to be independent, so its band only exercises the method. The five graphs were also checked by eye. The fitted line is drawn under the points so that it hides none, and among the 1,030 concrete points it is therefore partly covered.

## Update 2026-12-18: bars, two factors, pairs and rank tests (M6 slice 2, ADR-025)

Run with `scripts/validation/real_data_group_graphs.py`; results in `group_graphs.json`. Nothing was downloaded. The values handed to the renderer had to equal the source files exactly. The tolerance for means, intervals and quartiles, a relative difference of 1e-9, was fixed before the run. The text printed on each graph had to equal an independent result, rounded in the same way.

| Data | Graph | Result |
|---|---|---|
| PlantGrowth, three groups | Bars with intervals | 30 values; means, intervals, F and the Tukey p-values equal SciPy's |
| pbc, albumin by treatment and sex (312 patients) | Interaction graph, and grouped bars with the factors swapped | The same four cells both ways; means and intervals equal SciPy's; the three F tests equal the independent two-way implementation |
| Student's sleep data | 10 pairs joined | Pairs unchanged; difference, interval, t and p equal SciPy's |
| ChickWeight, day 0 and day 21 | 45 pairs joined | Pairs unchanged; the 5 chicks without both weights reported |
| InsectSprays, six groups | Box plot with the H test | Quartiles equal NumPy's; H and p equal SciPy's; bars of means refused |

**Outcome:** all 26 checks agree, including the PDF, PNG, SVG and TIFF exports of each graph.

**Limitations:** no published figure was reproduced. pbc and ChickWeight exercise the method and are not analysis plans. The graphs were also checked by eye. In pbc, with up to 139 values in a group, the points cover most of the error bars.

## Update 2026-12-18: histograms and heatmaps (M6 slice 3, ADR-025)

Run with `scripts/validation/real_data_histogram_heatmap.py`; results in `histogram_heatmap.json`. Nothing was downloaded. Counts and cells had to equal the source files exactly. They were counted again from the printed decimal numbers. The rule for the automatic bin width was also fixed before the first run, and changed with the method (see below).

| Data | Graph | Result |
|---|---|---|
| Penguins: flipper length, bill length, body mass | Histograms with automatic bins | Every bar equals the exact count; all 342 values in one bar each; the 2 birds without measurements reported |
| Penguins, bill length | Histogram, bins of 2.5 mm from 30 mm | The same |
| sleepstudy, 18 subjects by 10 days | Heatmap, also with a centre at 300 ms and printed values | All 180 cells equal their rows |
| ChickWeight, 50 chicks by 12 days | Heatmap | All 578 cells equal their rows; the 22 cells of chicks without a weight that day marked |
| Penguins, body mass by island and species | Heatmap | Refused, because each cell would hold many birds |

**Outcome:** all 37 checks agree, including the PDF, PNG, SVG and TIFF exports of each graph drawn.

**Limitations:** no published figure was reproduced. Repeated measurements of one subject are not independent, so these graphs exercise the drawing and are not analysis plans.

**Changed later the same day:** the automatic width was first always rounded up, which gave 5 mm for bill length where the rule gives 2.65 mm. The owner chose the nearest convenient width. The check was rewritten to match (the candidate with the smallest ratio to NumPy's width), and the run was repeated: 37 of 37 checks agree. The widths are now 5 mm (flipper), 2.5 mm (bill) and 250 g (body mass).

## Status of the statistical tool (CLAUDE.md §4.12)

- **One-way ANOVA (F test, sums of squares, mean squares).** Validated on legally accessible observed real data (NIST SiRstv and AtmWtAg) against a trusted certified reference, together with 6 generated reference sets. The higher-difficulty limitation is documented. **Awaiting scientific review sign-off** before it is marked Verified.
- **Tukey HSD.** Agrees with an independent implementation on real data (PlantGrowth). No certified or published Tukey reference has been accessed, so it is **not yet scientifically verified**.
- **Welch's F and Games–Howell.** Welch's F reproduces the worked example in Welch (1951). On PlantGrowth, both agree with independent calculations. No certified or published Games–Howell reference has been accessed, so they are **not yet scientifically verified**.
- **Welch's t, Student's t, Mann–Whitney, paired t, Wilcoxon signed-rank (M5).** Each agrees with SciPy and exact or textbook references on deterministic fixtures and on real data (PlantGrowth, ChickWeight). The paired t-test also reproduces Student's (1908) published sleep example at its printed precision; the others have no published or certified reference yet. **Not yet scientifically verified** (review pending).
- **Two-way ANOVA, Type II and III, with partial η² (M5).** Agrees with an independent implementation on deterministic fixtures and on real data (pbc). No published or certified reference has been accessed, so it is **not yet scientifically verified**.
- **Dunnett's comparisons with a control; Kruskal–Wallis with Dunn's comparisons and Holm (M5).** Agree with independent implementations on deterministic fixtures and on real data (PlantGrowth, InsectSprays); every Dunnett run is also cross-checked against mvtnorm. Dunnett's two-sided and one-sided comparisons and the Kruskal–Wallis H test, with its exact p-value, also reproduce the worked examples in Dunnett (1955) and Kruskal and Wallis (1952) at their printed precision, apart from one apparent misprint and one rounding difference in the papers and 14 rows of Kruskal and Wallis's Table 6.1 that disagree with exact enumeration; Dunn's comparisons and ε² have no published reference. Review pending, so they are **not yet scientifically verified**.
- **Pearson and Spearman correlation; linear regression (M5).** Agree with independent implementations on deterministic fixtures and on real data (concrete, wine, sleep, orange trees). Linear regression also meets the criterion on 6 of the 7 NIST certified sets it can be asked to fit (Filip is refused as too nearly collinear). Correlation has no certified or published reference. Review pending, so they are **not yet scientifically verified**.
- **Descriptive statistics (M5).** Agree with NumPy and SciPy on deterministic fixtures and on real data (penguins, PlantGrowth, sleep), with the values specified in PRD v1.1 §12.3, and with the mean difference and SD printed in Student (1908); the mean and SD also meet the criterion on all nine NIST certified univariate sets. Review pending, so they are **not yet scientifically verified**.
- **Guided rules (M5).** Tested against their documented table; their scientific soundness has **not been reviewed**.
- **Diagnostics.** Cross-checked with SciPy only; review information, never a gate.

## Open items

1. Scientific review of this report: the provisional LRE criterion, the NIST outcomes, the PlantGrowth comparison, the penguin identifier question, the M4 design checks, the M5 two-group comparisons, the M5 two-way ANOVA (including the Type II preselection) and M5 slice 3 (Dunnett's computation and cross-check, including one-sided limits; the exact Kruskal–Wallis rule and its limit; Dunn with Holm as the Kruskal–Wallis follow-up).
2. Precision beyond 64-bit input (decimal or extended-precision import) for data with many constant leading digits — a design decision.
3. A published Tukey reference (for example Dobson 1983 for PlantGrowth, or another lawful source), also for Games–Howell and for Dunn's comparisons. Dunnett and Kruskal–Wallis have published references since 2026-12-13. The two printed ANOVA F values in Kruskal and Wallis (1952) that our F does not reproduce (p agrees) remain unexplained; Snedecor's book would settle the pig example. Whether Kruskal and Wallis published a correction to Table 6.1 (14 rows disagree with exact enumeration) has not been checked.
4. Pending tools to cover the remaining datasets: GLMs for counts, mixed models, survival, nonlinear and categorical-predictor regression, multivariate methods, time series, RNA-seq and complex surveys.
5. Datasets not read (electricity, airway, QIIME 2, NHANES): fetch only when their tools are planned, after a terms review and owner approval.
6. Linear regression on nearly collinear data: NIST's Filip set is refused (see its section). Whether that limit is acceptable is for the review. A published correlation example is still wanted.
7. Scientific review of the guided rules (ADR-024), above all those without a catalogued source: the choice between Pearson and Spearman, and refusing to recommend the signed-rank test for paired scores.

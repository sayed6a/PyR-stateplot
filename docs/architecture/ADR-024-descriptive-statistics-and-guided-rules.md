# ADR-024 — Descriptive statistics and the guided choice of a method

- **Status:** Accepted for M5 slice 5 (implemented on macOS 2026-12-18; Windows not run; not scientifically reviewed).
- **Date:** 2026-12-18
- **Owners:** Engineering. Release 1 scope approved by the product owner on 2026-12-11. The bounds and rules below are engineering choices recorded for owner review.
- **Related requirements:** PRD v1.0 §9.1 (guided and manual workflows create the same analysis object), §9.2 (recommendations), §9.3 (module 1), §9.5 (p-values are not mandatory); PRD v1.1 §12.3; `docs/product/MVP_RELEASE_SCOPE_PROPOSAL.md` M5 ("documented, testable rules … never from a normality-test p-value alone"; no AI-assisted explanations); builds on ADR-008, ADR-012 and ADR-019 to ADR-023.

## Decision 1: descriptive statistics (family `descriptives`)
- **Scope:** the outcome of any of the four designs, described as the design says:

  | Design | One row for each |
  |---|---|
  | Independent groups | group |
  | Paired | condition, and the within-pair differences (second − first) of complete pairs |
  | Two crossed factors | combination of levels |
  | Measured variables | variable |

  Groups are never pooled into a total: a total would mix the groups.
- **Statistics:** units with a value (n), units without one, mean, sample SD (n − 1), a t-based 1 − α confidence interval for the mean, median, quartiles (R type 7), minimum and maximum. With one unit, the SD and interval are not given; with none, nothing is.
- **n counts independent units**, or pairs in a matched design, never rows.
- **The standard error is not shown.** It describes precision, not spread, and is often misread as spread (`lang-altman-2015-sampl`). The interval is labelled as the precision of the mean. It assumes independent units.
- **Missing values do not stop a description, and are always stated.** Each row shows how many units lack a value, the plan warns, and the draft text repeats it. This differs from the tests, which refuse missing values, because a description makes no claim that depends on completeness; the count is the honest report.
- **What the draft text reports** is chosen before the run: mean (SD), or median with quartiles. Everything is stored either way. A warning appears if mean (SD) is chosen for an outcome declared ordinal. An outcome declared nominal is refused: its numbers are labels.
- **No p-value, no test and no normality check.** There are no diagnostics, and nothing is flagged as an outlier or removed.
- **Consistency checks:** every statistic is recomputed in Python from the values sent (exactly rounded sums, type 7 quantiles) and must agree, or the run fails as `SCHEMA_INVALID`. The interval must be centred on the mean.
- **Graphs:** a description cannot be linked to a graph, since the linked graphs annotate tests. The same data can be drawn from the dataset.

## Decision 2: guided rules (`domain/guidance.py`)
- **Deterministic rules, no model and no data-driven choice.** The inputs are the stored design and the user's answers. The rule set has a version (`RULES_VERSION`) and every rule an identifier, listed below. A test keeps this table and the code in step.
- **Questions asked:**
  1. the aim: describe, compare, compare each group with the control, association, or predict a response;
  2. what the outcome is: a measured quantity, an ordered score, counts or categories, or a time to an event (possibly censored). It is filled in only from a declared measurement level; otherwise the user must answer, and no method is recommended until then;
  3. features the design cannot hold: several measurements per unit or units in clusters, more than two repeated conditions, or blocks.
- **The answer:** at most one recommended method, with its reasons, limits and sources; the alternatives, each with when it would be the better choice; and, when nothing fits, a plain statement of that and what to do instead. Any listed method can be opened; the recommendation is never applied by itself.
- **Same analysis object:** a choice opens the ordinary dialog with that method selected. Planning, checks, running and storage are exactly those of the manual route, and the dialog can still be changed.
- **Never from the data's values:** the rules never see an outcome value, a normality or variance test or a p-value. Testing assumptions on the same data and then choosing distorts error rates (`rasch-2011`, `zimmerman-2004`).
- **Cautions from counts only:** missing values, groups with fewer than two units, an invalid design, and, for the rank tests of two conditions, the smallest two-sided p-value the group sizes allow without ties (2 / C(n₁ + n₂, n₁), or 2 / 2ⁿ for pairs). If that is above 0.05, the test could never fall below 0.05, whatever the data.

### The rules (version 3)
Checked in this order; the first that applies decides. Version 3 (M11, ADR-030) adds `G00`.

| Rule | When | Recommended | Alternatives |
|---|---|---|---|
| `G00` | a repeated-measures design, any aim but describing (which `G01` answers: each time is described) | none: reduce to a summary measure per unit first | descriptive statistics, by time |
| `G01` | describe, any design | Descriptive statistics | none |
| `G02` | several measurements per unit, clusters, more than two repeated conditions, or blocks | none: not available | descriptives |
| `G03` | the outcome is not stated | none: needs an answer | descriptives |
| `G04` | time to an event | none: not available | none |
| `G05` | counts or categories | none: not available | descriptives |
| `G06` | association or prediction on a design with groups | none: would pool the groups | descriptives |
| `G07` | comparison on measured variables | none: no groups | descriptives |
| `G08` | association or prediction on measured variables with one variable (added in version 2, M10) | none: nothing to relate | descriptives |
| `G10` | compare, 2 independent groups, quantity | Welch's t | Student's t; Mann–Whitney |
| `G11` | compare, 2 independent groups, ordered score | Mann–Whitney | Welch's t |
| `G12` | compare, 3 or more groups, quantity | Welch's F with Games–Howell | classical F with Tukey; Kruskal–Wallis with Dunn |
| `G13` | compare, 3 or more groups, ordered score | Kruskal–Wallis with Dunn | Welch's F with Games–Howell |
| `G14` | against the control, 3 or more groups, quantity | Dunnett (control must be declared) | Welch's F with Games–Howell |
| `G15` | against the control, 3 or more groups, ordered score | none: no rank test against a control | Kruskal–Wallis with Dunn (all pairs) |
| `G20` | compare, paired, quantity | Paired t | Wilcoxon signed-rank |
| `G21` | compare, paired, ordered score | none: the signed-rank test also needs ordered differences | Wilcoxon signed-rank |
| `G30` | compare, two factors, quantity | Two-way ANOVA (Type II) | none |
| `G31` | compare, two factors, ordered score | none: no rank-based two-way method | descriptives |
| `G32` | against the control, two factors | none: no such comparisons | two-way ANOVA (quantity only) |
| `G40` | association, quantity | Pearson | Spearman |
| `G41` | association, ordered score | Spearman | none |
| `G42` | predict, quantity | Linear regression | Spearman |
| `G43` | predict, ordered score | none: no ordinal regression | Spearman |

With two groups or conditions, "against the control" is the same question as "compare" and uses the same rule.

## What this slice does not do
- The guidance answers are not stored with the analysis. The method, its settings and its sources are, as for every run. Recording why a method was chosen is left for the reporting milestone.
- The rules cover the Release 1 methods only. They do not judge sample size, power or whether a causal reading is justified.
- Skewness, kurtosis, trimmed means, geometric means and frequency tables are not included.

## Validation plan
- Descriptives: the values of PRD v1.1 §12.3; NumPy and SciPy as independent references on deterministic data, with tolerances fixed first; real data already held locally.
- Rules: every combination of design, group count, aim, outcome and extra feature is checked to give one rule, at most one recommendation and no method the design's own planner would refuse; each rule of the table has a test.
- Planted faults in copies of the tree.

## Citation status and gaps
- Used: `lang-altman-2015-sampl`, `weissgerber-2015`, `lazic-2010`, `delacre-2017-welch-default`, `delacre-2019-welch-anova` (partly reviewed), `rasch-2011`, `zimmerman-2004`, `mann-whitney-1947`, `kruskal-wallis-1952`, `dunnett-1955`.
- **Gaps:** type 7 quantiles (Hyndman and Fan 1996), measurement levels, the signed-rank test's need for ordered differences, and the choice between Pearson and Spearman have no catalogued source. The rules that rest on these say so.

## Consequences
- Evidence is in `docs/testing/README.md` (2026-12-18) and `docs/research/real_data_validation/REPORT.md`: the values of PRD v1.1 §12.3, NumPy and SciPy on deterministic and real data, two figures printed in Student (1908), and the certified mean and SD of NIST's nine univariate sets.
- M5 covers every method in the approved Release 1 list. None is marked Verified until scientific review.
- A project with a stored description cannot show it in earlier builds, which refuse an unknown family.

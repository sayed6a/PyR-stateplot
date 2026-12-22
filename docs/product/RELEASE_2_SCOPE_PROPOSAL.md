# Release 2 scope — proposal for the product owner

- **Date:** 2026-12-22
- **Status:** **Approved by the product owner on 2026-12-22** ("yes approve the plan, start with M10"): the scope in §3 and the milestone order in §5. Not answered, so the proposal's defaults apply until the owner says otherwise: the six table types as listed (§6.2); repeated-measures ANOVA later (§6.3). Still open: the R packages for M12 (§6.4) and the use of the owner's growth-curve data (§6.5). Release 1 (0.1.0) is finished in parallel. **Changed by the owner on 2026-12-22:** survival analysis for animal studies is added, before mixed models ("survival next before mixed model"). The milestones become M12 survival analysis (ADR-032, proposed) and M13 linear mixed models; the open question on the R packages now concerns M13. The owner also described their growth-curve layout (time as rows, three wells of one culture per group as columns), handled by M11 slice 5 (ADR-030); their data are still not used.
- **Owner's request (2026-12-22):** after M9, plan mixed-model analysis and an easy experimental design that works like a good spreadsheet program, with replicates; GraphPad Prism was named as the kind of ease wanted.
- **Basis:** PRD v1.0 §3 (design-aware statistics), §7 (replicate levels; 24 cultures at five times are not 120 units), §8.1 (spreadsheet), §9 (repeated measures and mixed effects), §9.4 (growth kinetics, later), §10.7 (graph templates); ADR-019 (designs, the open decision on technical replicates); `docs/research/real_data_validation/REPORT.md` (ChickWeight, sleepstudy and Orange, approved and stored, waiting for mixed models).

## 1. What researchers run into today

Found on 2026-12-21 with the owner's own files (Iris, a diabetes outcome, a bacterial growth curve), with the app's own services:

| Problem | Why it happens | Effect |
|---|---|---|
| The analysis commands stay grey | An experiment design must be made first, in a separate dialog | Users think the data "cannot be analysed" |
| A second analysis of the same table is refused | A dataset can belong to one design only (migration 003) | The same file must be imported again for each outcome |
| One column of numbers cannot be described | The measured-variables design needs two variables | No mean, SD or histogram from the design route |
| No sheet of one's own | Data can only be imported; pasting beyond the table is refused | Small experiments must be typed in another program first |
| Replicates side by side (Rep 1, Rep 2, Rep 3) do not fit | The app wants one row per unit; technical replicates are refused, not modelled (ADR-019) | Users reshape by hand, or count technical repeats as n |
| Time courses cannot be analysed | No repeated-measures design, no mixed model, no mean ± SD over time | The growth-curve experiment cannot be done in the app |

## 2. Principles that do not change

- The scientific integrity rules of `CLAUDE.md` §4 hold. In particular: replicates are **never averaged silently**; a summary of technical repeats is an explicit, recorded step, named in the methods text.
- n is the number of independent units (cultures, animals, patients), never the number of readings.
- A typed-in table is preserved like an imported file: a stored original with a checksum, and every change a new version.
- Means and error bars on graphs come from a stored analysis, as now.
- Ease comes from asking the right question first (what is the table for?), not from hiding the design. Prism's workflow is a model of how simple it should feel; the design, words and look are our own.

## 3. Proposed scope

**In** means part of Release 2. **Later** means Release 3 or after.

| Area | In Release 2 | Later |
|---|---|---|
| **New data tables** | File › New Data Table, by purpose: **Groups** (one column per group), **Two factors**, **Paired / before–after**, **X–Y and time course with replicate columns**, **Measured variables**, **Blank**. Typed in a grid with labelled columns. Saved as an original with a checksum; the long one-row-per-measurement form the analyses use is made from it by a recorded step | Survival tables, contingency tables, formulas typed into cells |
| **Replicates** | Each replicate column is declared as **an independent unit** (its own culture or animal) or **a technical repeat** of one unit. Technical repeats are summarised per unit (mean or median, chosen and recorded) before any test; the summary is shown, can be inspected and appears in the methods text. This settles the open ADR-019 decision | Instrument-level uncertainty models (PRD §7) |
| **Easier design** | A typed table proposes its own design, so analyses open at once. For imported tables, an assistant asks in words (what is one unit? which column says the group? are there several readings per unit?). **Several designs per dataset**, through a migration that keeps every existing project valid. A single column can be described without a design. Grey commands say why they are grey | Blocked and nested designs |
| **Time courses and repeated measures** | A **repeated-measures design**: units measured at several times or conditions, with or without a between-unit factor (treatment). Pseudoreplication checks for it, as for the Release 1 designs | Crossed random effects, several levels of nesting |
| **Summary measures** | Per unit, as a recorded derived dataset: value at a chosen time, maximum, time of maximum, area under the curve (trapezoid rule) and slope over a chosen range. They then go through the Release 1 tests, which are already validated | Lag time and growth rate from fitted curves |
| **Linear mixed models** | Outcome by group, time (as levels or as a number) and their interaction, with a random intercept for each unit and, optionally, a random slope. REML estimates; tests with Satterthwaite degrees of freedom; comparisons of group means at each time with a stated adjustment; diagnostics (residuals, singular fits, convergence) shown and recorded. Fitted in R with `lme4` and `lmerTest` | Generalised mixed models (counts, yes/no), Bayesian models, Kenward–Roger as an option (needs `pbkrtest`) |
| **Graphs** | Individual curves, one line per unit, coloured by group (beyond the present limit of four told-apart lines); mean ± SD, SEM or 95% CI over time, from a stored descriptive analysis; model-estimated means with intervals from a stored mixed-model result | Fitted nonlinear curves |
| **Guided choice** | The method rules (ADR-024) extended to repeated-measures designs and technical replicates, with explanations and alternatives | — |
| **Growth kinetics** | — | Logistic and Gompertz curves, replicate-level checks (PRD §9.4); Orange is the approved test case |

**Repeated-measures ANOVA** (with the Greenhouse–Geisser correction) is left as a decision (§6, item 3). Mixed models handle missing time points and unequal spacing, which repeated-measures ANOVA does not, and Prism itself switches to a mixed model when values are missing.

## 4. Dependencies and validation

**R packages** (installed on the development Mac, **not** in `r-runtime/renv.lock`, so not yet approved):

| Package | Version on the Mac | Licence (from its DESCRIPTION) | Needed for |
|---|---|---|---|
| `lme4` | 2.0.6 | GPL (≥ 2) | Fitting linear mixed models |
| `lmerTest` | 3.2.1 | GPL (≥ 2) | Satterthwaite tests and comparisons of means |
| `pbkrtest` | 0.5.5 | GPL (≥ 2) | Kenward–Roger (later, optional) |
| `nlme` | 3.1.168 | GPL (≥ 2), shipped with R | Independent cross-check of the fits; nonlinear models later |

Their own dependencies (for example `Matrix`, `minqa`, `nloptr`, `Rcpp`, `RcppEigen`, `numDeriv`) must be listed with licences and locked before approval; the automatic tests on Windows must install them. **No new Python package** is needed.

**Validation**, before anything is marked Verified (`CLAUDE.md` §4.12):

| Case | Status | Reference |
|---|---|---|
| sleepstudy (18 subjects × 10 days) | Approved, stored | The published lme4 article (Bates, Mächler, Bolker and Walker, 2015, *Journal of Statistical Software* 67(1)); numbers to be read from the article at validation time |
| ChickWeight (50 chicks, 4 diets, 578 weights) | Approved, stored | Two independent implementations (`lme4` and `nlme`) on the same model; a published analysis still to be found |
| Synthetic fixtures with known answers | To be made | Balanced designs where the mixed model equals the classical calculation |
| Summary measures | To be made | Hand-calculable trapezoids and maxima; R's own functions |
| Owner's growth-curve data | Only with the owner's permission | Shows the workflow end to end; not a statistical reference |

## 5. Proposed milestones

Each gets its own task, ADR, tests on macOS and Windows, and exit report, as in M0–M9.

| Milestone | Content | Exit gate |
|---|---|---|
| **M10** Data tables and replicates | New data tables of every type; replicate columns declared; the recorded summary of technical repeats; typed tables propose their design; several designs per dataset (migration 010) | A Groups table and an X–Y table with technical repeats, typed in, saved, reopened and analysed with the Release 1 methods; nothing averaged without a record |
| **M11** Repeated measures, summary measures and graphs | The repeated-measures design and its checks; the five summary measures; individual curves by group; mean ± SD/SEM/CI over time; the design assistant for imported tables | The owner's growth-curve layout analysed through AUC and a Release 1 test; graphs drawn only from stored results |
| **M12** Linear mixed models | `lme4`/`lmerTest` in the R process; results, diagnostics, comparisons and draft methods text; graphs of estimated means; guided rules | sleepstudy against the published values and ChickWeight against `nlme`, or the gap recorded |

**Release 1 first:** version 0.1.0 should be released when the owner's signing, identifier and icon are ready; M10 can start meanwhile, because it does not change what 0.1.0 contains.

## 6. Decisions for the owner

1. Approve, change or cut the scope in §3 and the milestone order in §5.
2. The six table types: is anything missing or not needed for your fields?
3. Repeated-measures ANOVA: in Release 2 as an alternative to the mixed model, or later?
4. Approve listing `lme4` and `lmerTest` (and their dependencies) for the lock file, after the licence list in §4 is done.
5. Whether your growth-curve data may be used as a worked example in tests (never published without your permission).

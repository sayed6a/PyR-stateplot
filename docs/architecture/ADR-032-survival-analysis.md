# ADR-032 — Survival analysis for animal studies (M12)

- **Status:** Proposed (2026-12-22). Not started; waiting for the owner's answers in "Questions for the owner".
- **Date:** 2026-12-22
- **Related:** PRD v1.0 §6.4 (censored observations), the method catalogue item 11 (survival analysis) and the specialist note on animal-survival workflows (censoring, litter and cohort clustering); `docs/product/RELEASE_2_SCOPE_PROPOSAL.md` (survival was outside the approved scope); ADR-008 and ADR-019 (designs and units), ADR-024 (guided rules, which already ask about a time-to-event outcome), ADR-025 (linked graphs), ADR-030 (time courses)

## Context

On 2026-12-22 the owner asked for survival curves for animal studies, and decided that survival analysis comes **before mixed models**. The Release 2 order therefore becomes M10, M11, **M12 survival analysis**, M13 linear mixed models.

What the owner described:
- the animals' survival is recorded **daily or hourly**;
- a group holds **from one to a thousand or more** animals, depending on the study;
- a study has **three or more groups**: several treated groups, with control and vehicle groups.

An animal that is still alive at the end of the study, or that leaves it for another reason, has not had the event. Its time is **censored**: it is known only to be longer than the last time it was seen. Rule 3 of CLAUDE.md and PRD §6.4 require such values to stay censored. They are never treated as missing, deleted, or counted as deaths.

## Proposed plan

| Slice | Content |
|---|---|
| 1 | **A survival design and the data it needs.** A new design type, `survival`: one row per animal, with its group, a time and an event status. The time is the time of the event, or the last time the animal was seen. The user states which value of the status column means the event; the program never guesses. The time unit (hours, days) is recorded and shown. The checks cover a negative or missing time, a status that is neither event nor censored, and an animal on two rows. **Data › Time to Event…** is a recorded step for checks recorded over time (one row per animal and check, or one column per day). It makes one row per animal: the event at the first check that records it, or censored at the last check. A check that records the animal alive after its death stops the step, and missing checks are counted and listed. |
| 2 | **Kaplan–Meier and the log-rank test**, in the R process with the `survival` package, which comes with R (version 3.8-6 here; licence LGPL 2 or later, compatible with GPL-3.0). For each group: the Kaplan–Meier estimate with its confidence interval, the median survival with its interval, and the number at risk over time. Between groups: the log-rank test of all groups, and pairwise log-rank tests against a reference chosen in advance (control or vehicle), adjusted by Holm's method; all pairs can be chosen instead. Results, draft methods text and report wording follow the earlier analyses. |
| 3 | **The Kaplan–Meier graph**, drawn only from the stored result: the steps of each group, censoring marks, optional interval bands and the numbers at risk below. Several treated groups are told apart by colour, line pattern and symbol. |
| 4 | **The exit gate**: from a table of daily checks to the design, the analysis, the graph and a report, with real R. Hazard ratios from a Cox model are proposed for this slice only if the owner wants them in M12 (see the questions). |

## Proposed decisions

1. **The unit is the animal**, and n is the number of animals. Animals in one cage or litter are not independent when the treatment was given by cage or litter. A cage or litter column can be recorded. The first version does not model clustering: it says so in the results, and refuses to call the animals independent units without the user's statement (as in the other designs).
2. **The event is defined by the user**, for example death only, or death and the humane endpoint. The definition is stored with the design and named in the methods.
3. **Censoring is kept.** It is entered as a status, and its reason (end of study, lost, withdrawn) can be stored. An animal censored before the end is never removed.
4. **Checks made at intervals.** With daily checks, a death between two checks is recorded at the first check that finds it. This is the usual practice. It is stated as a limitation; interval-censored methods are not offered.
5. **The comparisons are chosen before the analysis.** These are the reference group and the family of comparisons. The program does not choose them after seeing the curves.
6. **Large and small groups.** Groups of one to thousands of animals are accepted. A group with very few animals, or with no event, is analysed, and the result says what cannot be estimated (for example, no median when fewer than half have died).
7. **No test at each time.** Separate tests at each day are not offered (PRD, animal-survival note).

## Validation plan

- **Deterministic fixtures:** a small Python reference written for the tests (Kaplan–Meier product limit, Greenwood variance, log-rank statistic), independent of R. No new runtime dependency.
- **Published references**, to be catalogued before slice 2 is accepted: Kaplan and Meier (1958) for the estimator; Mantel (1966) and Peto and Peto (1972) for the log-rank test; Greenwood (1926) for the variance; Brookmeyer and Crowley (1982) for the median interval.
- **Real data:** only with the owner's approval. Candidates are the classic leukaemia remission data of Freireich et al. (1963), in the `MASS` package as `gehan`, and the data shipped with the `survival` package. Their terms are checked first, as for the earlier real-data cases.

## Questions for the owner

1. Is a death at the humane endpoint counted as the event, or recorded separately?
2. Are animals housed together, in cages or litters, and is the treatment given per animal or per cage?
3. Should M12 include hazard ratios from a Cox model, or only Kaplan–Meier and log-rank tests?
4. May the Freireich leukaemia data and the `survival` package's data be used for real-data validation?

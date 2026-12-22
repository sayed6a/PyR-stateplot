# ADR-030 — Repeated measures, summary measures and their graphs (M11)

- **Status:** Slices 1 to 5 accepted and implemented (2026-12-22). Slices 1 to 4 also passed the automatic tests on Windows and macOS; slice 5 is on macOS only until its run passes. Not reviewed by the owner. The M11 exit gate passes on synthetic data in the owner's layout.
- **Date:** 2026-12-22
- **Related:** `docs/product/RELEASE_2_SCOPE_PROPOSAL.md` §3 and §5 (approved 2026-12-22); ADR-008 (design mapping), ADR-019 (designs and pseudoreplication), ADR-024 (guided rules), ADR-025 (Graph Studio), ADR-029 (typed tables, technical repeats); PRD v1.0 §7.3, §8.1, §9.4

## Context

A time course or growth curve measures each unit several times. In Release 1 such a table can only be refused: every design expects one row per unit, or two rows per unit in a same-unit paired design, and extra rows are reported as errors so that they are never counted as extra units. M11 adds a design that represents the repeated measurements. It then offers the analysis that is valid with the Release 1 methods: a summary measure per unit (such as the area under the curve), followed by a Release 1 test between groups (Matthews et al., 1990, summary measures; the citation is to be catalogued before the slice is accepted). Mixed models follow in M12.

## Plan

| Slice | Content |
|---|---|
| 1 | **The repeated-measures design.** A new design type, `repeated_measures`: one within-unit factor (time or condition, two or more levels, in a stated order), with or without one between-unit factor (treatment). Checks: one row per unit at each level (more rows are errors, never extra units); the between-unit level is the same on every row of a unit; missing time points are warnings, counted and listed, never filled in. New Design offers it, proposed from a unit column, a time or condition column and an optional group column. The analysis commands of Release 1 refuse the design and say why, pointing to summary measures. |
| 2 | **Summary measures**, as a recorded transformation that makes a new dataset with one row per unit: the value at a chosen time, the maximum, the time of the maximum, the area under the curve by the trapezoid rule, and the least-squares slope over a chosen range. The treatment of missing time points is chosen, never preset, and recorded. The output has unit, group and outcome roles, so a Release 1 design and test follow. A migration adds the transformation kind. |
| 3 | **Graphs.** Individual curves, one line per unit, coloured by group, drawn from the dataset and the design (no statistics). Mean ± SD, SEM or 95% CI over time, drawn only from a stored descriptive analysis of the repeated-measures design. |
| 4 | **The design assistant for imported tables**: questions in words (what is one unit? which column says the group? are there several readings per unit, and at what?) that lead to one of the designs, or to the steps of ADR-029 first. The M11 exit gate. |
| 5 | **Added on 2026-12-22 at the owner's request: one unit per column.** The owner's growth curves are exported with one row per time and three columns per culture, the wells of that culture (technical repeats). One Row per Unit gains a second choice: each column is one unit, measured on every row. |

**Exit gate** (from the approved proposal): the owner's growth-curve layout analysed through the area under the curve and a Release 1 test, with graphs drawn only from stored results. Until the owner allows the use of their data (proposal §6, item 5), the gate runs on synthetic data in the same layout and says so.

## Decisions — slice 1: the repeated-measures design

1. **A new design type, `repeated_measures`**, with one within-unit factor (time or condition) and an optional between-unit factor (treatment): one or two factors, in that order, of those kinds. The independent units are the units, never the rows.
2. **The times are taken from the data, in order.** New Design proposes the design from a unit column, a time or condition column and an optional treatment column. The levels are ordered as numbers when every value is a number, otherwise in the order they first appear. They are shown but not typed.
3. **Checks of the data** (`design_data`). Two rows of one unit at one time are an error ("never counted as extra units or times"). A unit with two treatments is an error, as in the other designs. A unit missing a time is a warning that lists the units and their missing times, says that nothing is filled in, and says that a summary or analysis must state how they are handled. The summary counts the rows per time, the units per treatment, and, per outcome, the units with every time, with some times and with no value.
4. **The Release 1 analyses refuse the design** (code `design_repeated_measures`). They say that the rows are repeated measurements of the same units and point to Data › Summary Measures. Descriptive statistics also refuse it for now; slice 3 adds them by time and treatment.
5. **Guidance** (rules version 3): a new first rule, G00, gives no recommendation for a repeated-measures design. It names the summary-measure route and the mixed models of M12.
6. **One unit only** gives a warning, as in the paired design.

## Decisions — slice 2: summary measures

1. **A new transformation, `summary_measures`** (Data › Summary Measures…). It makes a new dataset with one row per unit: the unit column (experimental-unit role), the treatment column when one is named (group role), the summary (decimal, outcome role) and "<name> (times used)", the number of times with a value that the summary used. Migration 013 adds the kind to the list of known kinds (a trigger replaced; no row changes).
2. **Five measures:**
   - the value at a chosen time (that time must have been measured);
   - the maximum;
   - the time of the maximum (the earliest time when the maximum is reached more than once);
   - the area under the curve by the trapezoid rule;
   - the least-squares slope of value on time.
   The area and the slope need times stored as numbers; with text times (conditions), only the value at a time and the maximum are allowed. The area, the slope, the maximum and its time can be limited to a range of times.
3. **The times used** are the distinct times measured anywhere in the column within the range, so every unit is judged against the same times.
4. **Missing times are chosen, never preset**, and the dialog does not run until the choice is made. There are two choices:
   - leave the summary missing when any time is missing;
   - use the times that have a value, with their number kept beside the summary.
   The area is never extrapolated: with either choice, a unit with no value at the first or last time of the range has no area. The slope needs two times with a value. A unit with no value at a chosen time has no value at that time. The units with missing times and their times (the first 1,000 units) are recorded, shown in the inspector and counted in the report.
5. **Nothing is averaged or filled in.** The step stops and names the rows when:
   - a row has no unit or no time;
   - a unit has two rows at one time;
   - a unit has two treatments, or none.
6. **Arithmetic** with `math.fsum`, so the result does not depend on row order. The values are checked against NumPy (`trapezoid`, `polyfit`) and by hand.
7. **Where it is shown:**
   - The summary column's description names the measure, the range, the missing-time rule, the value column and the time column.
   - The inspector shows the summary, the units with a time missing, the units without a summary and the missing times.
   - The report's provenance table says "Summary measure per unit from … ; the area under the curve (trapezoid rule) of each unit …; k unit(s) without a summary". The methods can therefore name the measure.
   - The new dataset proposes a Release 1 design (unit, group, outcome), so a Welch or Kruskal–Wallis comparison follows.
8. **The measure should be chosen before the results are seen.** The dialog says so. The reason field records why it was chosen.

## Decisions — slice 3, part 1: descriptive statistics at each time

1. **Describe the Data now accepts a repeated-measures design.** It makes one series per time, or per treatment and time (treatment first, then the times in order). Without a treatment, the labels are the times ("0", "7"); with one, they are "A × 0", "A × 7" and so on, made as for two crossed factors. The series have a new kind, `time`.
2. **Each unit counts once at each time.** A unit with no row or no value at a time is missing there: it is counted in the table and never filled in. The independent units are the units (six chicks, not 23 rows).
3. **Rows that do not fit are refused:** two rows of a unit at one time; a time or a treatment outside the design; a unit with two treatments; a row without a unit. Design validation refuses them first, and the descriptive step checks them again.
4. **The same R script** describes the series. It already required one value per unit within a series, not across series, so it needed no change. Only the result schema accepts the new kind.
5. **The draft methods add** that the same units were measured at every time, so the summaries at different times are not independent of one another. The table's first column is headed by the factors ("diet × day").
6. **Guidance.** G00 no longer answers when the aim is to describe: G01 recommends descriptive statistics. For other aims, G00 offers them as an alternative ("to describe each time without a test").

These stored summaries are what slice 3, part 2 draws as mean ± SD, SEM or CI over time.

## Decisions — slice 3, part 2: values over time

1. **A new graph type, `time_course` ("Values over time").** It is linked only to a stored descriptive result of a repeated-measures design. The time is along the horizontal axis, the outcome up the vertical axis, and the treatments are in the key (at most four, told apart by colour, symbol and line pattern).
2. **Each unit's curve** is drawn from the dataset as a thin line joining its own values in the order of the times. A missing value breaks the line and is never bridged, averaged or filled in. Two values of a unit at one time, or a unit with two treatments, stop the drawing.
3. **The means and their error bars** are drawn as larger symbols joined by a thicker line:
   - the mean and the 95% confidence interval are the numbers stored with the result;
   - SD is the stored SD;
   - SEM is the stored SD divided by √n, as for the other graphs of means.

   The means of different treatments at one time are moved apart by 1.2% of the span of the times, so that their bars do not hide each other.
4. **The graph must show what was described.** It uses the design's unit, time, treatment and outcome columns, and every time and treatment in the order of the result. The number of units drawn at each time must equal the stored n, or nothing is drawn. A newer revision of the description is reported as for other linked graphs.
5. **The horizontal axis.** When every time is a number, the times are placed by their values (0, 2, 4, 10). Otherwise they are placed one step apart, in their order, and the legend says so. The horizontal axis has no other scale, limits or ticks.
6. **The legend** says:
   - what the thin lines are, and that gaps are not filled in;
   - what the means and bars are, with n at each time;
   - that the means at different times are not independent, and that no test is shown.
7. **Other graph types are refused** for a repeated-measures description; the message says to choose Values over time. Descriptions of other designs are still not linked to graphs.

## Decisions — slice 4: the design assistant and the exit gate

1. **Experiment › Design Assistant…** asks in words, for the selected dataset:
   - which column names each unit;
   - when a unit has several rows, what differs between them (a time or condition, nothing because they are repeated readings, or different measurements);
   - which column holds the time or condition;
   - which column holds each unit's group or treatment;
   - with one row per unit, whether a second factor is crossed with it, or whether the units were matched in pairs.

   Only the questions that apply are shown.
2. **The data are read, never changed.** A worker thread reads the dataset and counts, for the unit column:
   - the rows, the units and the rows without a unit name;
   - the most rows of one unit;
   - for every other column, the units in which it changes and the units with two rows holding the same value.
3. **The rules** (`domain/design_assistant.py`, standard library only) are:
   - one row per unit: no group gives measured variables; a group gives independent groups; a group and a second factor give two crossed factors; a group and a pair column give matched pairs;
   - several rows that differ by time: two times and no treatment give the paired design (the same unit under both conditions); otherwise repeated measures, with the time first and the treatment second, as New Design wants them;
   - repeated readings lead first to Reshape and then to Summarise Technical Repeats (ADR-029);
   - different measurements, one per row, lead to Reshape (long to wide);
   - no unit column leads to One Row per Unit for a Groups table, or to Reshape (wide to long) when each column is one unit measured on every row; One Row per Unit would count every reading as a unit there, and the advice says so.
4. **What contradicts the answers is shown, not corrected.** Each of these is listed, and Open New Design stays unavailable:
   - rows without a unit name;
   - a group that changes within a unit;
   - a time that is the same on every row of a unit;
   - two rows of a unit at one time;
   - a column used for two answers, or the unit column used for another answer.
5. **The assistant stores nothing.** Open New Design opens New Design with the type and columns filled in. The user still sees the units and levels, chooses the outcome, reads the independence statement, ticks it and creates the design there.
6. **The exit gate** (`tests/integration/test_m11_exit_gate.py`) was first written on the long layout recommended to the owner on 2026-12-21. After the owner described their layout, it was rewritten for slice 5 (below).

## Decisions — slice 5: one unit per column

1. **The owner's layout** (told on 2026-12-22): growth curves with time as rows (0, 5, 10, 15, 20 … minutes) and three columns per group. The three columns are the wells of one culture, which are technical repeats. Treatment and control groups are columns side by side.
2. **One Row per Unit gains a choice: each column is one unit, measured on every row.**
   - Each ticked value column becomes one unit, named by its column, with the group the user gives it.
   - The first kept column, the time, is repeated beside each value.
   - Each time must name one row. A blank or repeated time stops the step, because a unit would have two readings at one time; such readings are never averaged here.
   - A blank cell is a missing reading of that unit. It makes no row, is counted and listed in the record ("missing readings"), and is never filled in.
   - The choice is stored with the step. Records made before it rebuild as before (each filled cell one unit).
3. **The route for the owner's layout:**
   - Summarise Technical Repeats turns the wells of each culture into one value per time (ADR-029).
   - One Row per Unit, with each column as one unit, then gives one row per culture and time.
   - From there the design assistant, the repeated-measures design, the description, Values over time and Summary Measures follow.

   The dialog and the design assistant say that wells are summarised first, and that treating each cell as a unit would count every reading as a unit.
4. **One culture per group is one unit per group.** Its curve is described and drawn; the description has no SD or interval, and the graph says the bars are missing. The groups cannot be compared: the test is refused because each group has a single experimental unit. Comparing groups needs independently grown cultures, for example from repeated experiments, each culture as one unit.
5. **Several experiments in one file** work the same way: each culture's wells are one set of repeats, and each culture becomes one unit. Joining separate files into one dataset is not offered yet.

### Adaptations and evidence gaps in slices 1 and 2
- **Citation.** The summary-measures approach is catalogued as Matthews, Altman, Campbell and Royston (1990), BMJ 300:230–235, doi:10.1136/bmj.300.6719.230 (`docs/research/open_access_sources.json`, `method_sources_2026_12_22`). Only the abstract and metadata could be read, so the entry is marked abstract only. The rules below are this project's choices and are not confirmed from that source:
  - the trapezoid rule;
  - the other four measures;
  - the missing-time rules;
  - no extrapolation;
  - the earliest maximum;
  - choosing the measure in advance.
  They need a full-text check and scientific review before the feature can be marked Verified.
- **Slice 1 is shown with slice 2.** The refusals of slice 1 point to Summary Measures, so the two slices are committed together.
- **Numeric times.** The design does not store whether times are numbers. The summary step reads the column type, so a time column stored as text must be changed to a number (Data › Change Column Type) before an area or slope.
- **One summary per step.** Several measures, or several outcome columns, need one step each.

## Open points

- **Joining files.** Cultures from separate experiments, exported to separate files, cannot yet be joined into one dataset.
- **The assistant does not ask for the outcome.** New Design asks for it.
- The full text of Matthews et al. (1990), or another source on summary measures with a readable licence, is needed to confirm the adaptations above.

## Tests

- Slice 1: `tests/integration/test_repeated_measures_design.py` covers:
  - a proposal with and without a treatment, with times ordered as numbers;
  - missing times as a warning with the counts per time and per outcome;
  - two rows at one time as an error;
  - a unit with two treatments;
  - the structure (factor kinds and count, one unit, independence);
  - the refusal of seven analyses, each naming summary measures except regression;
  - the facts given to the guided rules.

  `tests/ui/test_repeated_measures_ui.py` covers New Design:
  - pointing a growth table to the design;
  - proposing it with and without a treatment;
  - the reference treatment;
  - the panel title, the unit tree and the experiment list. `tests/unit/test_guidance_rules.py` covers G00 and every combination of answers with a repeated-measures design. Fifteen planted faults in the domain checks, the proposal, the analysis gates, the guidance and the design panel were each caught.
- Slice 2: `tests/integration/test_summary_measures.py` (18 tests) covers:
  - the area with the times present: 720, 642, none (no value at the first time), 575;
  - the area requiring every time;
  - the maximum, the earliest time of the maximum and the value at a time;
  - the slope against `np.polyfit` and 340/56;
  - a range;
  - refusals of choices that do not summarise and of rows that do not fit, each storing nothing;
  - text times;
  - the record and reproduction;
  - going on to a Welch plan.

  The tolerance is relative 1e-12, fixed before comparing. Other files:
  - `tests/integration/test_migration_013.py`: a schema 12 project refuses the kind, upgrades with a backup and keeps every row.
  - `tests/integration/test_reports.py`: the provenance names the measure, the units without a summary and the reason.
  - `tests/unit/test_operations_domain.py`: the parameters rebuild the step.
  - `tests/ui/test_measures_dialog.py`: columns preselected by role, refusals until a measure and a missing-time rule are chosen, the dataset made, the inspector rows, and New Design preselecting unit, group and outcome.

  Sixteen planted faults in the calculations, the checks, the plan and the dialog were each caught. All tests use synthetic data; this is not real-data validation.
- Slice 3, part 1:
  - `tests/integration/test_descriptives_service.py` (real R): each treatment and time described. The means and SDs agree with NumPy (relative 1e-12). The missing time is counted. The draft text and the table heading are checked. A time course without a treatment is described by time.
  - `tests/unit/test_descriptives_domain.py`: units counted once at each time; five refusals.
  - `tests/integration/test_repeated_measures_design.py`: the guided rules count units at each time.
  - `tests/unit/test_guidance_rules.py`: describing is recommended, and other aims are sent to a summary measure.
- Slice 3, part 2:
  - `tests/integration/test_graph_time_course.py` (real R) covers:
    - the starting graph;
    - each unit's line, with its raw values and the gap at the missing day;
    - the means and the CI ends equal to the stored numbers and to NumPy on the raw values (relative 1e-12), and their positions;
    - SD and SEM bars;
    - the curves alone, or the means alone;
    - seven settings refused and four mismatches with the result;
    - a stored n that differs from the data, and a duplicated row, stopping the drawing;
    - other graph types refused;
    - saving, the SVG export and the stale warning after a new revision;
    - a time course without a treatment, and conditions named in words.
  - `tests/ui/test_repeated_measures_ui.py` (real R): through the window, Describe the Data at each treatment and time, the refusal of another graph type, Values over time with only its options, SEM bars, saving and the inspector rows.
- Slice 4:
  - `tests/unit/test_design_assistant.py` (12 tests) covers:
    - the counts of the profile, including rows without a unit, which are counted and never dropped;
    - each design reached from one row per unit;
    - the question asked before any design when units have several rows;
    - repeated measures with and without a treatment, and the paired design for two times;
    - every contradiction listed above;
    - the steps that come first for repeated readings, for measurements stored one per row and for a missing unit column.
  - `tests/ui/test_design_assistant_ui.py` (3 tests) covers:
    - a growth table taken through the window to New Design, and the design created there;
    - groups, factors and matched pairs, with the pairs found by New Design;
    - repeated readings leading to a step and no design;
    - a late read of an earlier unit column being ignored.
  - `tests/integration/test_m11_exit_gate.py` (real R) runs import, the project opened again, the assistant, the design, the description at each time, Values over time, the area per culture, a design from the areas, Welch's t test, a graph linked to it, lineage, reproduction and the project opened again. The checks:
    - means and SDs agree with NumPy (relative 1e-12);
    - areas agree with `np.trapezoid` (relative 1e-12);
    - t and its degrees of freedom agree with SciPy `ttest_ind(equal_var=False)` (relative 1e-10), and p to 1e-9;
    - the drawn means and intervals are the stored numbers;
    - the missing reading is a gap.

  Twenty-four planted faults in the rules, the profile, the window, the preset and the menu were each caught. Two of them were caught only after a test was added (a late profile, and the unit column used for another answer, which is now refused). All data are synthetic; this is no real-data validation.
- Slice 5:
  - `tests/integration/test_units_from_columns.py` (5 new tests) covers:
    - each column of a time course becoming one unit at every time, with the time's type kept, the missing reading recorded and the step reproduced;
    - a record from before the choice rebuilding as cell units;
    - wells summarised first, then one unit per culture;
    - a blank or repeated time refused, storing nothing;
    - the time column required.
  - `tests/ui/test_units_dialog.py`: the choice in the window, its texts, the refusal without a time column, and the inspector rows.
  - `tests/integration/test_reports.py`: the sources say that each column was one unit and how many readings were missing.
  - The exit gate was rewritten for the owner's layout: time in minutes as rows and three wells per culture. It runs two cases in real R:
    - three cultures per group, with one well and one whole reading missing, reach Welch's t test (NumPy and SciPy references and tolerances as in slice 4);
    - one culture per group (the owner's current experiment) is described and drawn, and the test is refused for a single unit per group.

  Fifteen planted faults in the step, its record, the dialog, the report, the inspector and the assistant were each caught. Two (the report wording, and the assistant's advice, whose tests were not in the script's list) were caught only after a test was added or listed. All data are synthetic.

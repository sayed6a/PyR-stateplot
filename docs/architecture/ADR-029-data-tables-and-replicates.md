# ADR-029 — Data tables, replicates and an easier start (M10)

- **Status:** Slices 1 to 4 accepted and implemented (2026-12-22; slices 1 to 3 on macOS and by the automatic tests on Windows; slice 4 on macOS only so far; not reviewed by the owner). M10 is complete when the Windows tests of slice 4 pass.
- **Date:** 2026-12-22
- **Related:** `docs/product/RELEASE_2_SCOPE_PROPOSAL.md` (approved 2026-12-22); ADR-008 (design mapping), ADR-019 (designs; the open decision on technical replicates), ADR-023 (measured variables), ADR-024 (guided rules); PRD v1.0 §7, §8.1

## Context

Researchers trying the app with their own files (2026-12-21) found that:

- the analysis commands were grey until a design existed, and nothing said why;
- a second design of the same table was refused, so the file had to be imported again for each outcome or each view of it (migration 003: one experiment per dataset);
- one column of numbers could not be described, because the measured-variables design needed two variables.

M10 also adds new data tables typed into the app and replicate columns (later slices). This record starts with the three changes they depend on.

## Decisions — slice 1

1. **Several designs per dataset.** Migration 010 drops only the trigger `design_mappings_one_experiment_per_dataset`. Each design keeps its own mapping, validations and analyses, which already name their experiment, so nothing else had to change. No row of any table changes. `datasets.experiment_id` keeps the first experiment that used the dataset; nothing reads it as the only one. One dataset version is still mapped only once to the same design (`UNIQUE (experiment_id, dataset_version_id)`). The schema check of a project (M9 slice 2) derives the expected rules from the migrations, so it follows without a change.
2. **A measured-variables design may have one variable.** It can then be described (descriptive statistics, histogram). Correlation and linear regression refuse it with `too_few_variables` and say what to do; their own checks against a variable with itself and against a regression without a predictor stay. ADR-023 described this design as "two or more" variables; that is now "one or more".
3. **Guided rule G08** (rules version 2): association or prediction on a measured-variables design with one variable recommends nothing, offers descriptive statistics and says to make a design with two or more variables. The rules learn the number of mapped variables, a count, never a value.
4. **Analysis commands are available whenever a project is open.** Without a selected design they say that an analysis needs to know what one independent unit is and which column holds the groups or variables, and offer **New Design…** when a dataset is selected. Run Again and Validate Design still need a design or a run.

## Decisions — slice 2: tables typed into the app

1. **A typed table is an imported file that the app wrote.** `domain/data_tables.py` holds the table as typed: its kind, its columns (label, value, X, or free) and every cell as text. On **Create Table** the cells are written once as a UTF-8 CSV file (comma, quotes only where needed, `\n` line ends, no byte-order mark), so the same table always gives the same bytes. That file goes through the ordinary import: it is copied into `data/raw/` with its SHA-256, compared with the checksum of the bytes written, read back and stored as Parquet. Reproduction, the project check, archives and reports therefore treat it like any import. No migration was needed.
2. **What is recorded.** `raw_files.source_path` and `source_modified_at` are empty, because there is no outside file; the import record and the `dataset.imported` event carry `typed_table`: layout version, kind, column names and kinds, and the number of rows. Later slices read the kind to propose a design.
3. **Nothing typed is changed.** A blank cell is a missing value and nothing else is: no missing-value tokens, no trimming. A value cell must be a decimal number with a point (no thousands separators, no NaN or infinity). A cell with surrounding spaces, a line break or a tab, an empty row inside the table, or a row with values but no unit, group or level is refused with its row and column. Spare empty rows after the last filled one are not part of the table. Limits: 10,000 rows, 200 columns, 500 characters a cell.
4. **Column types follow the kind.** Labels are stored as text and values as decimal numbers. In a Blank table a column is stored as numbers when every filled cell is a number, otherwise as text; an empty column is text. Roles (unit, group, outcome) are left empty: the design states them, which the user confirms.
5. **The kinds and their columns.** Groups (one column per group; groups can be added), Two factors (Factor A, Factor B, Value; fixed), Paired (Unit, Before, After; fixed), X–Y (X and Y columns; Y columns can be added), Measured variables (Unit and variables; variables can be added), Blank (free columns). The last column of the kind that can be added stays.
6. **The dialog** (Data › New Data Table…) lists every problem under the grid and keeps Create Table off until there is none. Paste takes tab-separated cells as they are and adds rows, and columns where the kind allows; a paste that does not fit is refused whole. Choosing another kind asks before typed cells are dropped. Tab leaves the grid; arrows move between cells (ADR-028).

### Adaptations of the approved scope in slice 2

- The command is in the **Data** menu, next to Import Data, not in the File menu as the proposal said, because the Data menu is where datasets are made.
- Two factors is a long table (one row per unit), not a grid of one factor by the other; replicate sub-columns, as in other programs' grouped tables, belong to slice 3.
- A Groups table is stored wide, as typed. The long form that analyses read is still made with Data › Reshape; slice 4 makes it the recorded step that the proposed design starts from.
- In a Blank table, the type of each column is decided from its cells and shown only as "numbers or text" before the table is created; the stored type is shown afterwards in the tooltip of each column heading in the data grid.

## Decisions — slice 3, part 1: the recorded summary of technical repeats

This settles the open decision of ADR-019 as the approved Release 2 scope says: technical repeats are summarised per unit by an explicit, recorded step before any test.

1. **A new transformation, `summarise_repeats`** (Data › Summarise Technical Repeats…). It takes sets of columns, each the technical repeats of one measurement on the same unit, and makes a new version of the same dataset. Each set is replaced, where its first column stood, by a decimal summary column and an integer column "<name> (repeats used)". Other columns are unchanged. The repeats stay in the earlier version and in the original file. Migration 011 adds the kind to the list of known kinds (a trigger replaced; no row changes).
2. **Nothing is preset.** The statistic (mean or median) and what happens when a repeat is missing are chosen in the dialog, which refuses to run until both are chosen. The choices are: use the repeats that have a value (the count shows how many), or leave the summary missing when any repeat is missing. A unit with no repeat at all always gets a missing summary.
3. **Arithmetic that gives the same result everywhere:** the mean is `math.fsum` divided by the count; the median is the middle value, or the mean of the two middle values computed the same way.
4. **Checks:** every set has 2 to 100 number columns with the same unit; no column is in two sets or chosen twice; the summary and count names are new; at most 200 sets.
5. **Where it is shown:** the summary column's description names the statistic and the repeats; the inspector shows "Summary", the units with a repeat missing and the number of sets; the report's provenance table says "Technical repeats summarised from … ; the median of each unit's technical repeats (n set(s) of k repeats); …", so the methods can name it. Data › Reproduce This Version runs it again.
6. **Deciding which replicates are technical is the user's job.** The dialog says that replicates that are separate units are the n and must not be summarised. Part 2 lets a typed table declare this, so that the sets are known.

## Decisions — slice 3, part 2: replicate columns declared in typed tables

1. **Replicate sets.** A column of a typed table may belong to a replicate set: the columns of one set are replicates of one measurement. In a Groups table, **Replicates per group** (1 to 20) gives each group that many columns ("Group A 1", "Group A 2", …), which are added, renamed and removed together; changing the number keeps every cell that still has a column and asks before cells are dropped. The Y columns of an X–Y table are one set.
2. **What the replicates are is declared, never assumed.** When a set has two or more columns, the table cannot be created until **Replicate columns are** says either *separate units* (each column its own culture, animal or plant) or *technical repeats of one unit* (wells, repeated readings). Choosing another kind of table clears the answer.
3. **Recorded with the dataset.** The layout of the typed table holds each column's set, the sets (`replicate_sets`) and the declaration (`replicates`: `units`, `technical` or none).
4. **Technical repeats lead to the summary.** After a table with technical repeats is created, the status bar says that its repeats are not yet one value per unit. Data › Summarise Technical Repeats… starts with the declared sets filled in, while the statistic and the treatment of missing repeats are still chosen there. Separate units are never offered as repeats.

### Adaptations in slice 3
- An X–Y table holds one data set: all its Y columns are replicates of one another. Several curves (for example one per treatment) need one table each, or a long table, until slice 4 or M11 provides more.
- Declaring separate units does not yet change the table: slice 4 reshapes it to one row per unit for the design.

### Adaptation in slice 3, part 1
- The summary makes a new version of the same dataset, like Calculate New Column, rather than a new dataset; the earlier version keeps the repeats.

## Decisions — slice 4: one row per unit, so the design is proposed

1. **A new transformation, `units_from_columns`** (Data › One Row per Unit…). It makes a new dataset from chosen value columns of a table that has no unit column, such as a Groups or an X–Y table. Each filled cell of a value column becomes one row with a unit label, the group of its column (when a group column is named), the columns chosen to keep (such as X) and the value. Migration 012 adds the kind to the list of known kinds (a trigger replaced; no row changes).
2. **Unit labels are made, not typed.** The label is "<column> · row <n>", so each unit is named by where its value was typed and can be found in the original table.
3. **A blank cell is not a unit.** In a wide table, groups have different sizes, so blank cells are expected. They make no row. How many there were, and their column and row (the first 1,000), are recorded with the step, shown in the inspector and named in the report's provenance table ("each filled cell made one unit; k blank cell(s) were not units").
4. **Roles are set, so New Design proposes the design.** The unit column has the experimental-unit role, the group column the group role (its levels in column order) and the value column the outcome role. New Design already preselects columns by role, so the design is a confirmation.
5. **Checks:** at least one value column; one non-empty group per value column; a group column whenever there are several groups; value columns hold numbers of the same type, unit, level and limits; a column is not both kept and a value; every new name is given and used once (letter case ignored); the dataset name is new.
6. **The dialog starts from the typed table.** It follows the dataset's steps back to the typed table (through steps with one input). A Groups table ticks each group's column, or each replicate set's columns when they are separate units. An X–Y table keeps X and has no group column. Technical repeats are offered only once summarised: before that, the dialog says to summarise them first and ticks none of the repeat columns. A Paired or Measured-variables table already has one row per unit, so the dialog points to Data › Reshape instead. Every choice can be changed.

### Adaptations in slice 4
- The proposal says that a typed table "proposes its design". Here the table first becomes one row per unit by a recorded step, and New Design then proposes the design from the roles. A design made directly from a wide table would hide this step.
- The "(repeats used)" counts made by a summary are per cell, not per row, so they are not carried into the units dataset; they stay in the summarised version.
- A Paired table becomes long with the existing Data › Reshape (wide to long); no new step was needed.

## M10 exit gate

`tests/integration/test_m10_exit_gate.py` (real R): a Groups table and an X–Y table, each with technical repeats, are typed in, saved, and the project is closed and opened again. The repeats are summarised, each unit becomes a row and a design is made from the roles. Then a one-way ANOVA (classical F) and a linear regression run. The units analysed are 11 samples (from 21 wells) and 6 doses (from 18 readings). F, its p value, the slope and the intercept agree with SciPy `f_oneway` and NumPy `polyfit` on unit means computed independently with `statistics.fmean`, within relative 1e-9 (fixed before comparing). The lineage from the analysed version leads back through `units_from_columns` and `summarise_repeats`, with the statistic recorded, to the typed table. Synthetic data only; this is not real-data validation.

## Adaptation of the approved scope

The proposal says that "a single column can be described without a design". This slice keeps the design step, with one variable allowed, because n must still be the number of independent units, which only a design states. The typed tables of later M10 slices will propose their own design, so the step becomes a confirmation, not a separate task. The owner may ask for a description without any design.

## Consequences

- Old projects must be upgraded to schema 10 before use; a backup is made first, as for every migration.
- A project of schema 10 cannot be opened by an older version of the application, which refuses newer schemas.
- Users can keep several designs of one table; the experiment list names each, and every analysis records its design.

## Tests

- `tests/integration/test_migration_010.py`: a schema 9 project upgrades, keeps every row of the design and dataset tables, loses only the one trigger, and then takes a second design of the same dataset.
- `tests/integration/test_experiments.py`: a second design of the same dataset is stored; the same version mapped twice to one design is refused.
- `tests/unit/test_guidance_rules.py`: G08, and every combination of answers with a one-variable design.
- `tests/ui/test_design_first.py`: the eight analysis commands without a design, with and without a dataset; the explanation's buttons; one dataset with a design by group and a one-variable design, described, with correlation refused.
- `tests/unit/test_data_tables.py`: every kind's starting columns; which cells are numbers; no trimming, no dropped rows; labels needed beside values; column names; columns that fit the kind; the bytes of the original; types; the layout.
- `tests/integration/test_typed_tables.py`: the stored original equals the bytes written and its checksum; values read back with blank cells missing; layout and event recorded; no outside path; reproduction and the project check pass; every kind with its column types; a refused table and a duplicate name leave nothing behind.
- `tests/ui/test_data_table_dialog.py`: typing, refusing a decimal comma, creating and showing the table; adding, renaming and removing columns where the kind allows; paste adding rows and columns, and refused whole when it does not fit; the question before another kind drops cells; a failed store keeps the dialog. `tests/ui/test_keyboard.py` includes the dialog.
- `tests/integration/test_repeat_summary.py`: mean of the repeats present against `statistics.fmean` (relative 1e-15), counts, unchanged columns, the record, reproduction; median with any repeat missing; median of an even number of repeats against `statistics.median` (exact); seven refusals that store nothing. `tests/integration/test_migration_011.py`: a schema 10 project refuses the kind, upgrades with a backup and keeps every row. `tests/integration/test_reports.py`: the report's provenance names the summary. `tests/ui/test_repeats_dialog.py`: the dialog offers number columns, suggests a name, refuses to run until both choices are made, stores the version and shows it in the inspector.
- Slice 3, part 2: `tests/unit/test_data_tables.py` (replicates per group, the declaration, resizing that keeps cells, groups added and renamed together, one Y column needing no declaration, the layout); `tests/ui/test_data_table_dialog.py` (a Groups table with technical repeats created and then summarised with the declared sets filled in; groups renamed, removed and resized together, with the question before cells go; the Y columns of an X–Y table declared as separate units and not offered as repeats; another kind asks again).
- Slice 4: `tests/integration/test_units_from_columns.py` (a Groups table to one row per filled cell with labels, groups, values exact, roles, the blank cells recorded, reproduction; an X–Y table keeping X; the list of blank cells capped; eight refusals that store nothing); `tests/integration/test_migration_012.py` (a schema 11 project refuses the kind, upgrades with a backup and keeps every row); `tests/integration/test_reports.py` (the provenance says how units were made); `tests/unit/test_operations_domain.py` (parameters rebuild the summary and both forms of the step); `tests/ui/test_units_dialog.py` (technical repeats not offered until summarised, then the summaries ticked, the dataset made, the inspector rows, and New Design preselecting unit, group and outcome; an X–Y table keeping X; a Paired table pointed to Reshape; an imported dataset starting with nothing chosen). Fourteen planted faults in the step, its plan, the dialog, the report, the inspector and the migration were each caught.

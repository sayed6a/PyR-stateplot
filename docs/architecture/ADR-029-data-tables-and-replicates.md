# ADR-029 — Data tables, replicates and an easier start (M10)

- **Status:** Slice 1 accepted and implemented (2026-12-22; macOS; Windows by the automatic tests; not reviewed by the owner). Later slices are added here as they are decided.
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

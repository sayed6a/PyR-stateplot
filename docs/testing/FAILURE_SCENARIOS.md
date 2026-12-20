# Required failure scenarios (PRD v1.0 §19.3)

Reviewed for M9 on 2026-12-19. Each row names tests that run in the ordinary suite. `tests/unit/test_failure_scenarios.py` checks that every test named here exists.

| Scenario | What the application does | Tests |
|---|---|---|
| Invalid data types | A value that does not fit its column type stops the import, and the row is named. An outcome that is not numeric is refused before R runs. | `test_type_mismatches_stop_the_import`, `test_inputs_the_method_cannot_analyse_are_refused` |
| Missing identifiers | A row without a unit identifier makes the design invalid. | `test_variants_against_the_declared_reference_design` |
| Duplicate or conflicting records | A repeated unit in a design with one row for each unit is refused, and so are conflicting pairs. | `test_invalid_designs_and_missing_outcomes_are_refused`, `test_matched_proposal_and_pair_conflicts` |
| Pseudoreplication | Repeated measurements are counted as units, never as rows, and the design dialog refuses them as independent units. | `test_repeated_measures_are_six_units_not_eighteen`, `test_independent_units_count_units_or_pairs_never_rows`, `test_design_dialog_refuses_repeated_measures_as_independent_units` |
| Sparse categorical cells | Release 1 has no test of categorical outcomes. In a two-factor design, a combination with fewer than two units is refused. | `test_a_combination_with_one_unit_is_refused_before_r` |
| Rank-deficient model | Linearly dependent predictors stop the regression and are named; none is dropped. | `test_dependent_predictors_stop_the_run_and_are_named` |
| Separation in logistic regression | Not applicable: logistic regression is not in Release 1. | — |
| Model non-convergence | Not applicable: no method in Release 1 fits a model by iteration. The numerical integral of Dunnett's test is checked against a second method, and a disagreement stops the run. | — |
| Missing package | A missing R package stops the analysis before R runs it, and is named. | `test_runtime_problems_stop_before_any_analysis` |
| R process termination | A crash, a timeout, a stop by the user or a kill by the system is recorded as such, never as a result. A run that was open when the application stopped is reported and closed. | `test_failures_are_never_reported_as_results`, `test_timeout_stops_the_process`, `test_cancellation_stops_the_process`, `test_r_stopped_by_the_system_gives_no_result`, `test_interrupted_run_is_reported_and_recovered` |
| Interrupted import or export | Nothing is left behind, also when the application is killed. The project still opens. | `test_killed_import_is_reported_and_cleaned_up`, `test_failure_at_any_stage_leaves_nothing_behind`, `test_being_killed_half_way_damages_nothing`, `test_a_failed_export_leaves_nothing_behind`, `test_disk_error_during_export_is_reported_and_tidied` |
| Corrupt or missing asset | Checksums find it. It is never drawn or analysed, and the file can be put back from a copy. | `test_damaged_dataset_is_never_drawn`, `test_missing_or_changed_image_is_reported`, `test_missing_and_changed_files_are_reported_and_put_back` |
| Database migration failure | The earlier version stays, and a backup is made first. | `test_failing_migration_leaves_previous_version`, `test_a_rebuild_that_breaks_a_reference_rolls_back_and_restores_enforcement`, `test_backup_and_restore_round_trip` |
| Incompatible plugin | Not applicable: Release 1 has no plugins. A project from a newer version is refused with an explanation. | `test_newer_projects_are_reported_as_incompatible` |
| Insufficient memory | Said in plain words, in the application and for R. Nothing is stored as a result, and a stopped import leaves nothing behind. | `test_running_out_of_memory_is_shown_with_words`, `test_running_out_of_memory_leaves_nothing_behind`, `test_running_out_of_memory_is_recorded_as_a_failure`, `test_r_running_out_of_memory_is_said_in_plain_words` |

## Added in M9

- **Insufficient memory** had no test, and the window would have shown an empty error: Python's own memory error has no text.
- R stopped by the operating system was reported only as "status -9".

## Limits

- The memory failures are simulated. The application was not run until the computer had no memory left, because that could harm other work on it. The system may also stop the whole application; the project then opens again as after any crash.
- All of these were run on macOS only.

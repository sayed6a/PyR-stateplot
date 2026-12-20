# Prompt P4 — Isolated R execution and validated ANOVA workflow

<role>Implement prototype milestone P4 as a statistician-aware software engineer.</role>

<read_first>
Read PRD v1.1 sections 13, 17, 19–21, both PRDs, prior migrations, analysis/result schemas and audit findings. Inspect the actual R installation and package environment.
</read_first>

<goal>
Execute one-way ANOVA and Tukey HSD using a separate `Rscript` process. Persist structured request/configuration, execution status, numerical results, diagnostics/logs and runtime provenance. Keep the GUI responsive.
</goal>

<scope>
1. Define a versioned analysis request schema and standardized response schema with Pydantic or the approved schema mechanism.
2. Implement R runtime discovery and compatibility checking. Never assume `Rscript` is installed or use a guessed path.
3. Use safe subprocess argument lists, explicit working directories, bounded environment variables and no `shell=True`.
4. Implement timeouts, cancellation, stdout/stderr capture, exit-code handling and temporary-file cleanup.
5. Transfer data using a project file reference/Parquet or the exact contract from PRD v1.1; do not serialize large data arrays into JSON.
6. Implement the PRD v1.1 one-way ANOVA via `stats::aov` and Tukey HSD via `stats::TukeyHSD` in R. Use `jsonlite` only for structured exchange if still required after environment verification.
7. Return actual sample/group counts, experimental-unit counts, statistic, degrees of freedom, p-value, group summaries, post-hoc contrasts and warnings supported by the method.
8. Store an immutable analysis revision referencing the exact dataset version and configuration.
9. Store a separate execution record with runtime and package versions, timestamps and log references.
10. Ensure failures, warnings and successful execution are distinct statuses. A successful process exit is not the same as scientific review.
11. Provide a minimal analysis action and result view in the current desktop shell.
12. Do not implement unplanned statistical methods in this milestone.
</scope>

<scientific_validation>
- Use the deterministic synthetic fixture and independently verified reference values.
- Specify tolerances before comparing results.
- Test group counts and degrees of freedom, not only p-values.
- Test missing R, missing package, invalid response, missing group, empty group, insufficient observations, process timeout, nonzero R exit and malformed output JSON.
- Never hardcode expected numerical results into the runtime calculation path. Expected values may exist only in test fixtures/assertions.
- Document the exact statistical model and Tukey comparison family.
</scientific_validation>

<verification>
Run unit tests for request/result validation, subprocess tests with a test executable where useful, real R integration tests when R is available, scientific reference tests, failure-path tests and a GUI responsiveness test. Mark real-R tests not run when R is unavailable; do not label them passed.
</verification>

<exit_gate>
P4 passes only when the real R subprocess calculates the reference ANOVA and Tukey results within predefined tolerances, persists a traceable analysis revision, reports errors safely and does not freeze the GUI.
</exit_gate>

<final_report>
Report actual R/Rscript versions, packages, statistical outputs, tolerances, commands, tests and any environment limitations. Update provenance/project state. Stop after P4.
</final_report>

# Prompt P3 — Experimental design slice and dataset mapping

<role>Implement prototype milestone P3 as a scientific data-model engineer.</role>

<read_first>
Read both PRDs, `CLAUDE.md`, prior milestone code, schema migrations, fixtures and current project state. Confirm the prototype reference dataset definition in PRD v1.1 section 12 before coding.
</read_first>

<goal>
Represent one controlled experiment with three groups and 18 independent experimental units, map the imported dataset to the design and validate valid and intentionally malformed variants.
</goal>

<scope>
1. Implement experiment metadata and design configuration as versioned/validated domain structures.
2. Create three groups/conditions and 18 independently identified experimental units using the exact fixture design.
3. Represent unit IDs separately from measurement rows.
4. Link each unit to its declared condition or group using explicit assignment records.
5. Map dataset columns to experimental-unit ID, condition/group and outcome using stable column identifiers where feasible.
6. Validate unknown group levels, missing unit identifiers, duplicate unit assignments, unknown units and inconsistent experiment links.
7. Distinguish data/design validation errors from warnings such as an unbalanced design.
8. Store design configuration and validation results through application services.
9. Provide a minimal Qt view to inspect the design and mapping status.
10. Ensure the model can be extended to paired/repeated, blocked, nested and crossed designs without assuming they are part of this prototype.
</scope>

<scientific_rules>
- 18 independent units are not inferred merely because the dataset contains 18 rows; use explicit unit identifiers and assignments.
- If multiple measurements belong to one unit, preserve that dependency.
- Do not label technical replicates as independent biological replicates unless the design metadata explicitly says so.
- A non-balanced design is not automatically invalid.
- Preserve experimental-unit and condition identifiers through dataset transformations.
</scientific_rules>

<verification>
Test the valid reference design plus cases with duplicated IDs, unknown group levels, missing units, units assigned to conflicting conditions, missing outcome values and unbalanced groups. Assert structured validation messages and verify persisted design relationships after reopen.
</verification>

<exit_gate>
P3 passes when the reference design validates, malformed variants produce the expected errors/warnings, experimental units are persisted separately from measurement rows and design mappings survive project reopen.
</exit_gate>

<final_report>
Report the exact unit/group counts derived from the fixture, tests run and limitations. Update the project state. Stop after P3.
</final_report>

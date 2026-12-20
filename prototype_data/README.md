# Prototype fixture data

`reference_groups.csv` is the canonical 18-row synthetic fixture specified in PRD v1.1 section 12.2. It contains three groups with six independent experimental units each. It is for software tests and integration only; it is not empirical scientific evidence and must not be used to claim that ANOVA assumptions are satisfied for real studies.

`reference_groups_expected.json` stores the published specification values and the R 4.5.2 reproduction recorded in [the environment audit](../docs/audit/ENVIRONMENT_AUDIT.md). Runtime code must calculate results from the data; it must not load this file as an analysis result. Tests may use it as an expected-value fixture with documented tolerances.

Import test variants (TSV, XLSX, semicolon/decimal comma and the PRD v1.1 §12.6 variants) are generated from this file by `tests/fixtures/data_files.py`, which first checks the checksum below; the canonical file itself is never modified.

No external research dataset or paper PDF is bundled here. The CSV is project-authored synthetic test data; the reference literature index is link-only and records full-text access status separately.

SHA-256:

- `reference_groups.csv`: `b2548c917fae5ade395c0765695b265255172093b178db2e81eb37f61a07dadb`
- `reference_groups_expected.json`: `878a8b2cd2c79a6d8895dff36c7bab9baa3d8aeeb82787dd8b947a742c4f7d05`

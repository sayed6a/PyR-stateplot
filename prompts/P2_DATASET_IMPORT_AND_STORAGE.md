# Prompt P2 — Dataset import, Parquet storage and basic data grid

<role>Implement prototype milestone P2 as a scientific data and desktop UI engineer.</role>

<read_first>
Read root instructions, PRDs, P0/P1 code and tests, `docs/PROJECT_STATE.md` and relevant ADRs. Do not refactor unrelated project services.
</read_first>

<goal>
Import the deterministic reference CSV and XLSX fixture, preserve originals, store normalized analytical data as Parquet, register dataset/version/column metadata and display a useful preview in the Qt data grid.
</goal>

<scope>
1. Implement CSV/TSV import with explicit delimiter, encoding, decimal separator and header options.
2. Implement XLSX import with explicit sheet selection and header configuration.
3. Provide an import preview and column type review before committing the dataset.
4. Treat inferred types as suggestions. Preserve identifiers such as `001` as text when selected/declared as identifiers.
5. Preserve the original source in `data/raw` or the approved import directory and record source metadata/checksum.
6. Persist an analytical Parquet representation in the project with stable dataset identity and immutable dataset-version records.
7. Register column name, type, position and scientific metadata through application services.
8. Implement a Qt `QAbstractTableModel`/`QTableView` or a documented equivalent using virtualized view behavior. Do not instantiate one widget per cell.
9. Support read-only preview, selection, column resizing, row/column counts and clear loading/error states. Editing can be limited unless already specified as part of the active milestone.
10. Add a dataset service API that can later support pandas and Polars adapters without leaking their concrete types into the domain layer.
11. Record import provenance and checksums.
12. Add deterministic fixtures and a generator script; keep generated fixtures small enough for tests.
</scope>

<scientific_data_rules>
- Do not silently coerce unknown strings to missing or zero.
- Distinguish blank cells from configured missing-value tokens in import metadata.
- Do not calculate or infer experimental independence from row count.
- Preserve original file and import settings.
- Parquet file writes must use a safe temporary-write/validation/finalize sequence.
- Avoid full dataset conversions/copies when a limited preview or column projection is sufficient.
</scientific_data_rules>

<verification>
Test CSV and XLSX import, malformed files, encoding, delimiters, decimal separators, header options, duplicate column names, identifier preservation, type mismatch, missing-value tokens, empty datasets, checksum verification, Parquet round-trip, version registration, GUI preview and memory behavior. Compare row/column counts and data values against expected fixtures.
</verification>

<exit_gate>
P2 passes when the reference data import exactly, originals remain preserved, Parquet reload produces expected data, metadata/checksums are stored and the Qt table preview displays the data without full per-cell widget construction.
</exit_gate>

<final_report>
Update project state, schemas and tests. Record data-engine decisions and actual performance measurements. Stop after P2.
</final_report>

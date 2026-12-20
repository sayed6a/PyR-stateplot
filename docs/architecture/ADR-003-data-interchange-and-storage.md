# ADR-003 — Data interchange and storage

- **Status:** Accepted for the prototype; reviewed in P8 (2026-12-11) and proposed for the MVP. The dependency changes below were approved and made on 2026-12-11.
- **Date:** 2026-11-15; P8 review 2026-12-11
- **Owners:** Engineering (to be reviewed by the product owner)
- **Related requirements:** PRD v1.0 §6.3, §6.4, §8.4, §15.2, §16.2; PRD v1.1 §9.3, §15, §18; `prompts/P2`; audit A-18, A-21, A-25; CLAUDE.md §4

## Context
P2 imports CSV/TSV and XLSX files, stores an analytical copy and shows it in a grid. The data engine chosen here decides how values are parsed, how much memory large files need and which library types could leak into the core. All candidate libraries are already in the locked baseline (PRD v1.1 §5); P2 adds no dependency.

## Decision
**Engine.** pyarrow 26.0.1 for delimited text, typed conversion, Parquet writing and row-window reads; openpyxl 3.1.5 (read-only mode) for `.xlsx`/`.xlsm`. pandas and Polars stay installed as locked but are not imported by P2. Data-engine imports are confined to `infrastructure`. The domain, application and shared layers may not import pyarrow, pandas, Polars, openpyxl or NumPy; the architecture test enforces this. Callers see only domain value objects and the `DatasetTableReader` port (plain Python values, `None` for missing). Later pandas or Polars adapters can implement that port without changing callers.

**Two-step import.** Every source is first read into text columns (Arrow strings, no nulls, blank cells as empty strings). Columns are converted only to the types the user confirms. Type inference over the preview rows is advisory: it suggests text for values with leading zeros (`007`) and never sets a scientific role or measurement level.

**Strict conversion** (CLAUDE.md §4.3, §4.4; PRD v1.0 §8.4):
- Integers match `^[+-]?[0-9]+$`. Decimals match an explicit pattern for the chosen separator (`.` or `,`).
- `nan`, `inf`, thousands separators and surrounding spaces are rejected unless whitespace trimming is turned on or the value is declared a missing-value token.
- Values outside the float64 range (including underflow to 0) are rejected.
- Any mismatch stops the import and lists the values and data rows affected. Nothing is coerced to zero, NaN or missing.

**Missing values.** Blank cells and each configured missing-value token are counted separately per column and stored in the column metadata. Both become nulls in Parquet. Values that look censored (`<0.1`) are kept as text and are never suggested as missing tokens (PRD v1.0 §6.4).

**Delimited text.**
- Every option is explicit and recorded: delimiter, encoding, decimal separator, quote character, header row, rows to skip, missing tokens and whitespace trimming.
- A UTF-8 byte-order mark is accepted, and a UTF-16 byte-order mark read as UTF-8 is reported as an encoding error.
- Quoted line breaks are supported. Empty lines are skipped, as in the CSV convention.
- TSV is the same reader with a tab delimiter (audit A-25).

**XLSX.**
- The sheet is chosen explicitly; the preview offers the workbook's sheet names.
- Numbers become text by Python's shortest round-trip representation, so no precision is lost.
- Booleans become TRUE/FALSE.
- Dates become ISO 8601 text, because date types are not implemented yet.
- The workbook is read twice in parallel: once for cached values, once for formulas. Without the second pass, a formula whose result was never calculated would read as a blank cell, so such formulas stop the import.
- The importer warns about columns that mix numbers and text, Excel error cells, and numbers displayed with leading zeros through a cell format.

**Analytical copy.**
- Parquet with zstd compression, statistics, and row groups of 65,536 rows. The schema metadata records the dataset version ID.
- Storage types in P2 are `string`, `int64`, `float64` and `boolean`.
- The file is written under a staged name, flushed, read back and compared with the in-memory table, then checksummed before it is moved into place (ADR-007).

**Grid.**
- `QTableView` with a custom `QAbstractTableModel`; cells are produced on demand, never one widget per cell.
- The model reads through `RowWindowCache` (blocks of 256 rows, at most 64 blocks) over `ParquetTableReader` (row groups, at most 4 cached). At most 16,384 rows are held as Python objects, whatever the dataset size.
- The grid is read-only (audit A-18). Missing values show as italic grey `NA` with a tooltip. Floats display in their shortest exact form, so the view hides no rounding.

## Measured evidence
`scripts/benchmark_p2_import.py` on macOS 26.6.2, Apple M4 (10 cores), 16 GiB RAM, Python 3.13.15. Single runs on 2026-11-15, each workload in a fresh process. The full record is in `docs/testing/benchmarks/P2_dataset_benchmark_2026-11-15.md`.

| | CSV 100,000 rows | CSV 1,000,000 rows | XLSX 100,000 rows |
|---|---:|---:|---:|
| Source size | 4.2 MB | 41.8 MB | 3.2 MB |
| Import (copy, read, convert, write, verify, commit) | 0.11 s | 0.62 s | 7.4 s |
| Peak process memory after import (74 MiB before) | 179 MiB | 432 MiB | 191 MiB |
| Parquet size | 1.3 MB | 12.7 MB | 1.3 MB |
| Reopen project including checksum verification | 6 ms | 42 ms | 5 ms |
| Fill a 40-row viewport at a random position, 95th percentile | 0.18 ms | 2.5 ms | 0.16 ms |
| Real `QTableView` jump to a random row and repaint (offscreen raster), 95th percentile | 9.1 ms | 11.1 ms | 8.9 ms |
| Rows held as Python objects (maximum) | 16,288 | 16,384 | 16,288 |

PRD v1.1 §18.1 targets checked by these measurements:
- Ordinary UI actions under 100 ms at the 95th percentile: met for grid jumps.
- 100,000-row grid virtualised: met.
- 1,000,000-row operations measured with peak memory: done.

## Consequences and limitations
- **Import memory.** Import holds the whole table in memory: about 360 MiB above baseline for 1,000,000 rows × 4 columns. Streaming conversion by record batch would cut this; profile before changing (PRD v1.1 §18.1).
- **XLSX speed.** XLSX import is roughly 70 times slower than CSV for the same rows, because openpyxl parses the XML twice. Reading only cached values would hide uncalculated formulas, so the double read stays until a measured alternative exists.
- **Not supported yet.**
  - Date, time, duration, ordinal and categorical storage types. Dates are kept as text.
  - Censoring limits, per-cell missing-value reasons (PRD v1.0 §6.4), per-column missing tokens, and thousands separators.
- **Spreadsheet edge cases.**
  - Merged XLSX cells read as a value in the top-left cell and blanks elsewhere. No warning is given yet.
  - `.xls` and encrypted workbooks are rejected with an instruction to save as `.xlsx` or CSV.
- **XML safety.** openpyxl parses through Python's expat 2.8.2, which limits billion-laughs entity expansion. `defusedxml` is not installed; adding it is a dependency change for the owner to approve. *(Amended 2026-12-19, M9: not proposed any more. Tests show that expat refuses multiplying entities and that other files are not read; see `docs/testing/SECURITY_REVIEW.md`.)*
- **Workbook size (2026-12-19, M9).** A workbook that unpacks to more than 1 GB, or has a part over 50 MB packed more than 200 times, is refused before it is read.
- **Polars (audit A-21).** It is unused through P2, but it stays in the base install unchanged, because removing it is a dependency change. It is a candidate for removal or an optional extra at P8.

## Alternatives considered
- pandas or Polars as the import engine: not needed. pyarrow reads, converts, writes and windows the data directly, and both stay unused.
- SQLite for analytical data: rejected (PRD v1.0 §15.2); SQLite keeps metadata and relationships only.
- Arrow IPC between processes: not needed so far (see P8 review).

## P8 review (2026-12-11)
**Interchange measured in P7.** The Tauri spike moved data across a process boundary as JSON windows of 256 rows: 1–2 ms (100k rows) and 3–4 ms (1M rows) per window, p95. Graph pictures went as files referenced by name. R receives an exact staged CSV (ADR-009). No large array was sent as JSON. **Arrow IPC is not needed for any measured workload** and stays a candidate if a bulk transfer between processes appears (PRD v1.0 §16.6).

**Storage stays:** SQLite for metadata, Parquet for analytical data, preserved originals with checksums. The project format is v1 at schema 5. None of this depends on the shell.

**Runtime libraries the application does not import** (checked in `src/`, 2026-12-11). These are measured facts that matter for packaging:

| Package | Used by | Installed size | Proposal (approved and done 2026-12-11, ADR-004) |
|---|---|---|---|
| Polars 2.1.0 (+ runtime) | nothing | about 155 MB | removed (audit A-21) |
| pandas 3.1.1 | not the application; only `scripts/validation/real_data_survey.py` | 53 MB | moved to the development group |
| SciPy 1.18.1 | tests only (independent cross-checks) | 82 MB | move to the development group |

Together they were about 290 MB that a packaged app would have carried for nothing. The owner approved the change on 2026-12-11; it is recorded in ADR-004, and the outdated comment in `pyproject.toml` was corrected with it.

**Still open:** streaming import for very large files (import memory about 360 MiB above baseline at 1M × 4 columns); date and categorical types; censoring limits.

## Revisit triggers
- P4: the R input is staged from Parquet (audit A-13).
- Any dataset whose import memory approaches available RAM.
- Adding date or categorical types.
- P8 shell decision.

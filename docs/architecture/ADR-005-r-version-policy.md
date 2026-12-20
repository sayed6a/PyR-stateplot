# ADR-005 — R version policy

- **Status:** Accepted
- **Date:** 2026-11-15
- **Owners:** Product owner (OD-3); engineering
- **Related requirements:** PRD v1.1 §4.4, §5.3, §13; audit OD-3; CLAUDE.md §4.5

## Context
PRD v1.1 pins R 4.6.2 (now available on CRAN for macOS arm64, checked 2026-11-15). The reference Mac has R 4.5.2 with jsonlite 2.0.0; renv is not installed. The environment audit recorded that R 4.5.2 reproduces every PRD reference value for the synthetic fixture.

## Decision
Keep R 4.5.2 for the prototype (owner decision, 2026-11-15). Supported range: **R ≥ 4.5**. `bootstrap/dependency_check.py` reports R older than 4.5 or without jsonlite as a setup warning and never blocks the window from opening. Every statistical result must record the actual R and package versions (P4). renv adoption is deferred to P4.

## Evidence
`python -m pyr_stateplot --check-environment` on the reference Mac: `R 4.5.2 with jsonlite 2.0.0` (2026-11-15). Integration test `tests/integration/test_r_runtime.py` passes against `/usr/local/bin/Rscript`.

## Consequences
Results may differ in the last digits from an R 4.6.2 run; the fixture tolerances in P4 must be documented.

## Risks and mitigations
Upgrading to 4.6.2 later requires re-running the P4 scientific validation suite and recording any differences.

## Revisit triggers
Owner request for exact conformance; a P4 numerical difference traced to the R version; R 4.5 losing support.

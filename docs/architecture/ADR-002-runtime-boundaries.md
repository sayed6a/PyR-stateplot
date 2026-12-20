# ADR-002 — Runtime boundaries and layer rules

- **Status:** Accepted for the prototype; reviewed in P8 (2026-12-11) and proposed unchanged for the MVP, whichever shell the owner approves
- **Date:** 2026-11-15; P8 review 2026-12-11
- **Owners:** Engineering
- **Related requirements:** CLAUDE.md §5, §8; PRD v1.1 §3.1, §7, §7.1, §13.1

## Context
The scientific core must be reusable by either desktop shell and testable without a GUI or R. External programs must be run safely.

## Decision drivers
Shell independence; testability; scientific traceability; process isolation for R; no `shell=True`.

## Decision
- `src/` layout, package `pyr_stateplot`, with layers `domain`, `application`, `infrastructure`, `presentation`, plus cross-cutting `shared` and `bootstrap`.
- `domain`: standard library only; no imports of UI toolkits, R bridges, rendering libraries, `sqlite3`, `subprocess` or other layers except `shared`.
- `application`: no `presentation`, `infrastructure`, `sqlite3` or UI/R/rendering imports; it depends on ports in `application/ports.py`, and concrete adapters are wired in by `bootstrap/services.py` (enforced from P1, 2026-11-15).
- `infrastructure`: no `presentation` or UI toolkit imports.
- Only `presentation` may import PySide6.
- `interfaces` (from P7, ADR-014) serves the application to a process in another language. It may import `application`, `bootstrap`, `domain`, `shared` and pydantic, but not `presentation`, `infrastructure`, `sqlite3`, `subprocess`, UI toolkits or data engines. This is enforced by the same test.
- Data engines (pyarrow, pandas, Polars, openpyxl, NumPy) belong in `infrastructure`. The test forbids them in `domain`, `application` and `shared` (from P2, ADR-003); `presentation` does not use them, though that is not test-enforced.
- R runs as a separate `Rscript` process with an argument list, `--vanilla`, captured output and a timeout; never `shell=True`.
- Modules are added by the milestone that first needs them; no speculative empty modules.
- The command-line entry point `pyr-stateplot` is `pyr_stateplot.__main__:main` (not the Qt module directly, as in PRD v1.1 §8) so that `--version` and `--check-environment` work without the GUI toolkit installed; launching without options starts the Qt window.

## Alternatives considered
- One package without layer rules: rejected, because the shell decision would then require rewriting scientific code.
- Separate services over a network: rejected (PRD v1.0 §16.1: modular monolith with isolated execution processes).
- Running R inside the Python process (an embedded R bridge): not adopted. PRD v1.1 §13.1 specifies a separate `Rscript` process, which keeps an R crash or a changed R environment out of the application process (ADR-009). No embedded bridge was prototyped.

## Evidence
- `tests/unit/test_architecture_boundaries.py` checks these rules statically, including an AST check that no call passes `shell=True`; all pass with Python 3.13.15 (2026-11-15, and again in every run through P7, 2026-12-11).
- **P7 put the boundaries to a real test.** A second shell in other languages (Rust and TypeScript) used the same core through `interfaces/jsonl` without any change to `domain`, `application` or `infrastructure`. Only display helpers were moved to shared modules so that both shells show the same digits (ADR-014). Both shells produced the same ANOVA result.

## P8 review (2026-12-11)
- **Unchanged rules:** the layer rules above carry into the MVP. Only `presentation/<shell>` may import a UI toolkit. If ADR-001's recommendation (PySide6) is approved, that layer is `presentation/qt`.
- **Process model:** one application process for the shell and core, one `Rscript` process per analysis, and (only for the Tauri spike) a Python sidecar. Plugins (PRD v1.0 §14) will need their own processes; that is designed in a later milestone.
- **`interfaces`:** stays, with its tests, as a headless way into the core. It is not extended unless a need appears.
- **Not enforced yet:** `presentation` importing data engines. Adding that rule to the test is a small follow-up.

## Consequences
Long-running work (R probe already) runs off the GUI thread. From P1 the test also stops `application` importing `infrastructure` or `sqlite3`; further rules are added as P2–P4 introduce real modules.

## Risks and mitigations
Static import checks miss dynamic imports: avoid `importlib` tricks in core layers; review in code review.

## Revisit triggers
- The owner's decision on ADR-001.
- The plugin process model (PRD v1.0 §14).
- Any feature that seems to need a UI toolkit outside `presentation`.

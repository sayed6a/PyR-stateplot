# Prompt P8 — Architecture evaluation and decision record

<role>Act as the principal architect preparing a decision for the product owner.</role>

<read_first>
Read PRD v1.0, PRD v1.1, all ADRs, P0–P7 completion reports, test records, benchmark data, dependency/licence review and current project state.
</read_first>

<goal>
Prepare a fact-based architecture decision comparing PySide6 and Tauri for the production desktop shell. Confirm which parts of the shared scientific core, data model, storage, R execution, graph and figure architecture should remain independent of the selected shell.
</goal>

<evaluation>
Evaluate each candidate against the weights in PRD v1.1 section 3 and its benchmark matrix:
- Scientific integration.
- Spreadsheet usability and performance.
- Figure-composition capability.
- Startup and memory.
- R process management.
- Graph rendering/export fidelity.
- Packaging and installation on macOS and Windows.
- Maintainability and development complexity.
- Security and permission boundaries.
- Licence and third-party dependency obligations.

Use actual benchmark values. Where no measurement exists, mark it unknown and do not invent a score. Explain any change to the weighting scheme.
</evaluation>

<deliverables>
Create/update:
- `docs/architecture/ADR-001-desktop-shell.md`
- `docs/architecture/ADR-002-runtime-boundaries.md`
- `docs/architecture/ADR-003-data-interchange-and-storage.md`
- `docs/architecture/ARCHITECTURE_OVERVIEW.md`
- `docs/testing/PROTOTYPE_BENCHMARK_REPORT.md`
- `docs/PROJECT_STATE.md`

Each ADR must include context, decision, alternatives, evidence, consequences, risks and revisit triggers.
</deliverables>

<decision_rules>
- Do not choose a framework solely because it is already partially implemented.
- Do not choose a framework solely on perceived visual quality.
- Do not count unmeasured claims as benchmark results.
- Explicitly account for Qt licensing and all redistributed dependencies.
- Keep domain models and scientific services independent of the chosen UI framework.
- State whether more prototype work is needed before the decision is defensible.
</decision_rules>

<exit_gate>
P8 is complete when the product owner receives a clear recommendation, measured evidence, unresolved uncertainties, licence/deployment risks and an ADR ready for approval. Do not proceed automatically into MVP M0–M9 implementation. Wait for explicit approval of the selected architecture and next release scope.
</exit_gate>

<final_report>
Present the recommendation, evidence table, uncertainty register, selected architecture boundaries and exact decision still requiring product-owner approval. Stop after P8.
</final_report>

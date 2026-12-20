# PyR stateplot — Project Instructions

## 1. Product mission
Build a cross-platform, GUI-first scientific data analysis and publication-figure application for researchers across scientific disciplines. The product must support traceable data handling, experimental design, validated statistics, reusable graphs, multi-panel figures, reports and reproducibility. It is not a biology-only application and must not require users to write code for ordinary workflows. Aim for the best available context-appropriate analysis and publication graphics through accumulated, cited scientific knowledge—not coding or AI skills alone. Explain limitations, adaptations and alternatives; provide advanced, editable, evidence-informed templates without claiming a universal “best.”

## 2. Authoritative specifications
Read these before implementing product features:
- `docs/product/PRD_v1.0_Scientific_Analysis_Studio.md` — product requirements and architecture.
- `docs/product/PRD_v1.1_Prototype_Implementation_Specification.md` — first technical prototype, reference workflow, proposed schema and P0–P8 gates.

PRD v1.1 supplements v1.0. If they conflict, identify the exact conflict, explain its consequence and propose an Architecture Decision Record (ADR). Do not silently choose. The PRDs are specifications, not proof that a feature has been implemented.

## 3. Current architecture status
- The selected desktop shell is PySide6/Qt Widgets with a Python scientific core and a separate R process (ADR-001, approved by the product owner on 2026-12-11). The decision is frozen for release only after three conditions pass: a Windows run, a packaging prototype and the Qt licence checklist. If one fails, revisit ADR-001 rather than working around it.
- The Tauri + React + TypeScript spike (`apps/desktop_tauri_spike`, ADR-014) is kept as P7 evidence only. Do not extend it. UI toolkit code belongs only in `presentation/`.
- The project is open source under GPL-3.0-or-later (ADR-015). Check every new dependency for GPL-3.0 compatibility before proposing it.
- The product is a modular monolith with isolated execution processes, not a distributed microservices system.
- Project format: folder-based, with optional portable ZIP snapshots.
- Project metadata/relationships: SQLite. Analytical datasets: Parquet. Data interchange: Arrow where justified. Original scientific files must be preserved.
- Statistical calculations must be performed by real validated methods. Do not replace them with hardcoded or illustrative outputs.

## 4. Non-negotiable scientific integrity rules
1. Preserve original imported files and record checksums for managed files.
2. Distinguish experimental units, sampling units, observational units, subjects, biological replicates and technical replicates. Do not assume all rows or readings are independent.
3. Represent missing, censored, excluded and not-applicable values distinctly when the method requires it.
4. Never silently delete observations, impute values, transform measurements, change units or alter model assumptions.
5. A statistical result must identify its method, input dataset version, configuration, engine/runtime and relevant diagnostics.
6. Do not infer scientific validity from a successful process exit. Execution status and scientific review status are separate.
7. Graph renderers must not independently recalculate statistical tests. Statistical annotations must reference stored analysis results and revisions.
8. Preserve source lineage from imported data through transformations, analysis, graph, figure and report.
9. Test numerical methods against deterministic fixtures and trusted reference outputs with documented tolerances.
10. Never fabricate benchmark results, test passes, citations, package compatibility or completed functionality.
11. Ground statistical guidance and graphics templates in traceable sources and review. Record applicability, limitations, alternatives, adaptation choices and validation status; do not treat code generation or a visually attractive example as scientific evidence.
12. Keep deterministic synthetic tests and real-data scientific validation as complementary layers. Before scientific analysis or graphics functionality is marked Verified, test it on an applicable legally accessible real-data case, compare with a published analysis or trusted independent reference where possible, and record a source-linked report, limitations and review. If no suitable lawful case or adequate reference exists, record the gap rather than overstate validation. Never download, retain or bundle external data until its terms and provenance are checked and required approval is obtained.

## 5. Engineering boundaries
- Keep domain models independent of PySide6, Tauri, R and rendering libraries.
- Keep presentation code separate from application services and infrastructure.
- Application services coordinate use cases; repositories/adapters own persistence and external integrations.
- Use typed models and versioned request/result schemas at process boundaries.
- Use JSON for small configuration/result envelopes; do not send large datasets as JSON arrays.
- Run long operations outside the GUI thread. Support progress where measurable, cancellation and structured errors.
- Use explicit migrations. Never alter an existing project schema destructively.
- Prefer small, cohesive modules. Avoid giant modules, premature microservices and abstractions with no demonstrated use.

## 6. Dependency and environment rules
- Treat all version numbers in PRD v1.1 as a candidate baseline that must be verified on the actual OS/interpreter before locking.
- Generate real lockfiles using the selected package manager. Never hand-write or fake a lockfile.
- Record direct and transitive dependencies and review licences before distribution.
- Do not upgrade major dependencies opportunistically during feature work. Propose a dependency change with compatibility evidence and tests.
- Keep optional specialist libraries out of the base install until a milestone requires them.
- Record Python, R, package, renderer and plugin versions relevant to reproducibility.

## 7. Development workflow
For each task:
1. Read the relevant PRD section, existing code, tests and ADRs.
2. Summarize scope, dependencies, assumptions and files likely to change.
3. Implement only the requested milestone or ticket. Do not build future modules early.
4. Add or update tests with the implementation.
5. Run formatting, linting, typing checks where configured, unit tests and relevant integration/scientific tests.
6. Inspect the diff for unrelated changes, accidental data loss, hardcoded results and security issues.
7. Update documentation, status and ADRs if the architecture changed.
8. Report what changed, commands run, actual results, failures, limitations and the next dependency.

Use subagents only for genuinely independent parallel tasks. Keep sequential changes that share code or state in the primary session.

## 8. Safety and repository hygiene
- Inspect the repository before editing. Preserve unfamiliar or uncommitted user work.
- Do not delete, overwrite, reset, rebase, force-push, publish, deploy or modify shared infrastructure without explicit approval.
- Do not use destructive cleanup as a workaround for a failed test.
- Do not bypass test or security checks to make a task appear complete.
- Do not read, print or commit secrets. Keep `.env`, credentials and local settings out of version control.
- Do not run shell commands with `shell=True` for R or other external programs.
- Restrict subprocess arguments, working directories and file paths. Avoid unrestricted plugin access.
- Do not automatically commit or push changes unless asked.

## 9. Definition of done
A feature is not complete because a screen or class exists. It is complete only when its behavior works, inputs are validated, persistence and relationships are correct, failure states are handled, relevant tests pass, provenance is preserved and documentation is updated. Mark it `Verified` only after the acceptance criteria have actually passed.

## 10. Project tracking
Maintain:
- `docs/PROJECT_STATE.md` — current milestone, implemented/verified features, blockers and next work.
- `docs/architecture/` — ADRs and current architecture diagrams.
- `docs/testing/` — test procedures, reference outputs and benchmark records.
- `CHANGELOG.md` — user-visible changes.

If these files do not exist, create them during the appropriate bootstrap task. Do not claim an item is implemented based only on PRD text.

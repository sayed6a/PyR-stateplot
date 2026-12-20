# Prompt 00 — Repository audit and readiness

<role>Act as the lead engineer performing a read-only technical audit before implementation.</role>

<context>
The repository should contain `CLAUDE.md`, `MASTER_PROMPT.md`, `docs/product/PRD_v1.0_Scientific_Analysis_Studio.md` and `docs/product/PRD_v1.1_Prototype_Implementation_Specification.md`. PRD v1.1 is the first executable prototype specification.
</context>

<task>
Audit the repository and development environment. Do not implement application features in this task.

1. Inspect Git status, branches, tracked and untracked files, existing source code and documentation. Preserve all existing work.
2. Read both PRDs and identify conflicts, ambiguities, missing specifications and requirements that need an ADR.
3. Inspect OS, CPU architecture, RAM where available, disk space, Python versions, `uv`, Git, Qt/PySide6 availability, R/Rscript availability and build tooling. Do not install or upgrade anything during this audit.
4. Verify the actual versions of available tools by running safe version/help commands. Distinguish installed from missing tools.
5. Inspect whether a `pyproject.toml`, lockfile, CI workflow, tests, migrations, project state or architecture records already exist.
6. Evaluate the prototype dependency baseline in PRD v1.1. Do not assume every stated package version is installable on every target platform. Identify what must be confirmed by an actual resolver/install test in P0.
7. Confirm the intended prototype workflow and P0–P8 order in PRD v1.1.
8. Identify security, licensing and cross-platform risks that could block P0/P1.
</task>

<deliverables>
Create or update only audit documentation, without overwriting existing project content:
- `docs/audit/REPOSITORY_AUDIT.md`
- `docs/audit/ENVIRONMENT_AUDIT.md`
- `docs/audit/PRD_CONFLICTS_AND_OPEN_DECISIONS.md`

If any target file already exists, inspect it and append/update carefully rather than replacing user content.
</deliverables>

<report_format>
Report:
1. Repository state.
2. Environment/tool availability table.
3. PRD conflicts or ambiguities with section references.
4. Dependency risks requiring verification.
5. Proposed P0 readiness checklist.
6. Exact files created/modified.
7. Commands run and their actual exit status.
8. Blockers and recommended next action.
</report_format>

<guardrails>
- Do not install packages, alter global configuration, delete files, rewrite Git history, commit or push.
- Do not mark any requirement implemented merely because it is described in a PRD.
- If the repository is empty, report that fact; do not generate the whole project skeleton yet.
- Do not ask questions unless a genuine blocker prevents even the audit.
</guardrails>

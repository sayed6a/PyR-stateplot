# Prompt P7 — Tauri comparison spike using the shared scientific core

<role>Act as a cross-platform desktop architect building the alternative Tauri shell for an evidence-based architecture comparison.</role>

<read_first>
Read both PRDs, root instructions, P0–P6 ADRs, benchmark records and `docs/PROJECT_STATE.md`. Do not begin if the shared core and PySide6 vertical slice are not stable. If a P0–P6 exit gate is unresolved, report the blocker and stop.
</read_first>

<goal>
Build a deliberately thin Tauri 2 + React + TypeScript shell that reuses the existing Python scientific core and the same request/result contracts, fixtures and acceptance scenarios. Do not duplicate scientific logic in Rust or TypeScript.
</goal>

<scope>
1. Create `apps/desktop_tauri_spike` using the version-compatible Tauri 2 and frontend tooling verified at implementation time.
2. Build a minimal shell with project open, dataset metadata/preview, execute-reference-analysis action and graph preview.
3. Launch the Python backend as a managed sidecar process in development and document the intended packaged mode.
4. Implement a narrow, versioned JSON Lines protocol or another explicitly justified IPC transport with request ID, operation, protocol version, structured response and typed error.
5. Keep large datasets in project files and pass dataset references/paths through a validated API; do not stream entire datasets as JSON arrays.
6. Validate message size, schema, allowed operations, project path containment and backend process state.
7. Configure Tauri capabilities with least privilege. Do not give the frontend unrestricted shell or filesystem access.
8. Use the same Python services, R process manager, graph specification and scientific tests as the PySide6 shell.
9. Add process startup, crash, restart, cancellation, malformed message and permission tests.
10. Record startup time, memory, dataset preview latency, R request round trip, graph preview and packaging friction using the benchmark plan in PRD v1.1.
</scope>

<comparison_rules>
- Do not compare a polished shell against an intentionally incomplete shell. Implement equivalent scope.
- Keep functionality and test fixtures constant.
- Separate measured facts from subjective assessments.
- Do not select the final framework in this milestone; prepare evidence for P8.
- If a platform cannot be tested, mark its result not tested.
</comparison_rules>

<verification>
Run shared scientific-core tests unchanged. Run Tauri IPC tests, sidecar lifecycle tests, path/permission tests and the same benchmark cases measured for PySide6. Record actual OS, CPU, RAM, runtime and build configurations.
</verification>

<exit_gate>
P7 passes when the alternative shell demonstrates the same agreed prototype workflow over the same Python core, has bounded capabilities, and produces a comparable benchmark report. It does not itself authorize a framework decision.
</exit_gate>

<final_report>
Provide side-by-side measured results, developer complexity, packaging observations, UX limitations and evidence gaps. Stop after P7.
</final_report>

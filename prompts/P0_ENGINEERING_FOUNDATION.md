# Prompt P0 — Engineering foundation and shared-core skeleton

<role>Act as the senior Python desktop architect implementing prototype milestone P0.</role>

<authoritative_context>
Read root `CLAUDE.md`, PRD v1.0 and PRD v1.1, especially sections 3–8, 19–21 and the P0 exit gate. Read `docs/audit/` if present. Respect the approved audit findings and preserve existing work.
</authoritative_context>

<goal>
Create a minimal, maintainable monorepo foundation and a launchable PySide6 main window. Establish the Python domain/application/infrastructure boundaries and an initial Tauri spike directory, but do not build the Tauri implementation yet. This milestone must not attempt the full scientific workflow.
</goal>

<implementation_scope>
1. Create or refine the repository structure from PRD v1.1 section 7, adapting only when justified by ADR.
2. Establish `pyproject.toml`, `.python-version`, `.gitignore`, `.editorconfig`, README and third-party notices placeholder.
3. Verify the proposed dependency versions against the chosen Python and each target OS. Resolve a real lockfile using `uv`; do not fabricate `uv.lock`.
4. If a declared version cannot be installed, identify the incompatibility, test a compatible alternative and document the change in an ADR. Do not silently drift versions.
5. Create package entry point `pyr-stateplot` and a minimal PySide6 application window with clear product name, basic menu, status bar and application shutdown handling.
6. Keep domain package imports free of PySide6, R, Matplotlib and UI frameworks.
7. Add typed shared error types, ID utility, logging configuration and app configuration.
8. Add pytest, coverage and Ruff configuration.
9. Add CI workflows for macOS and Windows where repository CI is available. Ensure workflows use a real lockfile and do not claim unsupported platform coverage.
10. Add a small smoke test verifying the application can instantiate in an appropriate headless/offscreen environment where supported; separate pure unit tests from GUI-dependent tests.
11. Create initial ADR templates and `docs/PROJECT_STATE.md`.
12. Add an explicit Tauri spike placeholder README only; no functional Tauri shell in P0.
</implementation_scope>

<architecture_rules>
- Use a `src/` layout.
- Domain models must not import presentation or infrastructure implementations.
- Application services depend on abstractions/interfaces rather than concrete GUI objects.
- Do not create empty speculative modules for every future PRD feature. Add only the minimum useful structure.
- Do not introduce an ORM unless a documented need outweighs direct SQLite usage in the prototype.
- Avoid unnecessary runtime dependencies.
</architecture_rules>

<verification>
- Resolve and install the dependency environment on the current platform.
- Run `ruff check .`, `ruff format --check .` and `pytest` (or document exact equivalents if tool configuration differs).
- Run a CLI import/version smoke test.
- Launch the Qt app and verify clean shutdown.
- Record OS, architecture, interpreter, resolved direct/transitive package versions and install warnings.
- Do not state Windows tests passed unless run on Windows CI or a Windows host.
</verification>

<exit_gate>
P0 passes only when the minimal Qt application launches on the available reference platform, the package imports, the real lockfile is generated, lint/tests pass, and the repository structure/architecture are documented. Cross-platform CI status must be explicit.
</exit_gate>

<final_report>
Update `docs/PROJECT_STATE.md`. Report files changed, dependency decisions, exact commands/results, tests not run, current platform coverage, known limitations and whether P0 is Verified. Stop after P0.
</final_report>

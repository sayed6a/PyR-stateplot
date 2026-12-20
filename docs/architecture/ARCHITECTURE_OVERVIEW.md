# Architecture overview

- **Date:** 2026-12-11 (end of the prototype, P8)
- **State:** what exists in the repository now. The desktop shell recommendation (PySide6) awaits the owner's approval (ADR-001). Everything below the presentation layer is the same whichever shell is approved.

## 1. Style
A modular monolith with isolated execution processes (PRD v1.0 §16.1). There is one Python package, `pyr_stateplot`, with enforced layers (ADR-002). R runs as a separate process for each analysis. Projects are folders on the local disk.

## 2. Processes

```mermaid
flowchart LR
    subgraph App["Application process (Python 3.13)"]
        Qt["presentation/qt<br/>(PySide6 widgets, worker threads)"]
        Core["application services<br/>domain · infrastructure"]
        Qt --> Core
    end
    Core -- "argument list, staged CSV,<br/>JSON result, timeout" --> R["Rscript --vanilla<br/>(one per analysis)"]
    Core --> Folder[("Project folder<br/>SQLite · Parquet · originals<br/>analyses · graphs · exports")]

    subgraph Spike["P7 Tauri spike (evidence only)"]
        Web["WebKit window<br/>React + TypeScript"] -- "16 allowed commands" --> Host["Rust host"]
        Host -- "JSON Lines v1.0<br/>stdin/stdout" --> Side["Python sidecar<br/>interfaces/jsonl"]
    end
    Side --> Core2["same application services"]
```

## 3. Layers

| Layer | Contents (modules) | May import |
|---|---|---|
| `domain` | project, dataset, experiment, analysis, graph, graphics, figure, report, archive, reporting, errors | standard library, `shared` |
| `application` | services for projects, datasets, experiments, analyses, graphs, figures, reports, archives; `ports.py`; `table_window.py` | `domain`, `shared` (no infrastructure, `sqlite3`, UI, R or data engines) |
| `infrastructure` | `database` (connection, migrations 001–009, schema check, repositories, backup); `storage` (project, dataset/Parquet, analyses, graphics, reports, archives, checksums, recovery, paths); `importers` (CSV, XLSX, conversion); `statistics` (R engine, process, schemas; R scripts `one_way_anova.R`, `two_group.R`, `two_way_anova.R`); `rendering` (Matplotlib renderer, report pages, export checks) | `domain`, `application` ports, `shared`, data engines |
| `bootstrap` | configuration, environment checks, composition root (`services.py`) | all core layers |
| `presentation/qt` | main window, import, design, analysis, graph, figure, report, export, archive and project-check views; data grid; background tasks; `plain_text.py` (text from a project or file is never read as HTML); `help_view.py` (user guide and third-party notices, read from files in the package); `keyboard.py` (Tab order, focus ring, tables and panes without a mouse; ADR-028) | everything above; the only place PySide6 is allowed |
| `presentation` | `texts.py` and `locale/` (the window's texts as a gettext catalogue; ADR-028) | standard library |
| `interfaces/jsonl` | protocol, views, backend, server (ADR-014) | `application`, `bootstrap`, `domain`, `shared`, pydantic |
| `shared` | clock, errors, IDs, logging | standard library |

`tests/unit/test_architecture_boundaries.py` enforces these rules and forbids `shell=True` everywhere.

## 4. Shell-independent parts (confirmed in P7)

| Concern | Where | Record |
|---|---|---|
| Project format, migrations, integrity | `infrastructure/database`, `infrastructure/storage` | ADR-006, ADR-007 |
| Data import and storage (pyarrow, openpyxl, Parquet) | `infrastructure/importers`, `storage/parquet_store.py` | ADR-003 |
| Experimental design and validation | `domain/experiment.py` (model, design and mapping rules), `domain/design_data.py` (data checks), `domain/design_proposals.py`, `application/experiment_service.py` | ADR-008, ADR-019 |
| Statistics in R, analysis records | `infrastructure/statistics`, `application/analysis_service.py`, `domain/analysis_records.py` (method families: one-way ANOVA with Tukey, Games–Howell or Dunnett, two-group comparisons, two-way ANOVA, Kruskal–Wallis, correlation, linear regression, descriptive statistics; `domain/result_tables.py` picks the display tables) | ADR-009, ADR-012, ADR-020, ADR-021, ADR-022, ADR-023, ADR-024 |
| Guided choice of a method | `domain/guidance.py` (fixed rules over the design, the user's answers and counts of units), `AnalysisService.design_facts`, `presentation/qt/guidance_view.py`; opens the ordinary analysis dialogs | ADR-024 |
| Graph specifications, rendering, exports, lineage | `domain/graph_model.py` (specification), `graph_sources.py` (suitable types, link checks, result text), `graph.py` (groups, two factors), `graph_paired.py`, `graph_xy.py` (scatter, line), `graph_histogram.py`, `graph_heatmap.py`, `graph_options.py` (bins, colour scale, own colours), `infrastructure/rendering` (`matplotlib_renderer.py`, marks for each kind of graph, `palettes.py`) | ADR-010, ADR-025 |
| Figure model (positions in mm), shapes, arranging | `domain/figure.py`, `domain/figure_layout.py` (align, distribute, order, group, lock), `application/figure_service.py`, `rendering/shape_marks.py`; editor in `presentation/qt/figure_view.py`, `figure_items.py`, `figure_controls.py` (undo) | ADR-010, ADR-026 |
| Reports: linked blocks, drafts, pages | `domain/report.py`, `application/report_service.py` (reads the linked objects, warnings, export), `rendering/report_layout.py` (places the parts on pages), `report_renderer.py` (pictures and PDF), `storage/report_store.py`; editor in `presentation/qt/report_view.py` | ADR-027 |
| Protection against files and projects from others | `infrastructure/database/schema_check.py`, size limits in `importers/xlsx_importer.py` and `rendering/matplotlib_renderer.py`, `storage/paths.py`, `storage/archive_store.py`; reviewed in `docs/testing/SECURITY_REVIEW.md` |
| Packaged application | `packaging/pyinstaller`: one recipe (`recipe.py`) for the application and for its smoke test; compares a built package with the repository | `docs/testing/PACKAGING_PROTOTYPE_MACOS.md` |
| Archives and recovery | `infrastructure/storage/archive_store.py`, `recovery.py` | ADR-013 |
| Number display shared by shells | `domain/reporting.py`, `application/table_window.py` | ADR-014 |

The P7 spike ran the same workflow over these modules from Rust and TypeScript without changing them. Only `presentation/qt` would be replaced if the shell changed. That includes the interactive figure canvas (`QGraphicsScene`), but not the figure model or its exports.

## 5. Data flow of the reference workflow
1. **Import:** the original file is copied and checksummed. A text-first read and a strict typed conversion follow, then a Parquet copy that is verified and recorded as an immutable dataset version.
2. **Design:** units come from the unit-ID column, with levels and assignments. The mapping to dataset columns is by stable column ID, and a validation result is stored.
3. **Analysis:** the dataset is staged as an exact CSV of hexadecimal doubles and passed to `Rscript`. The JSON result is checked against its schema and stored as an immutable revision with an execution record, R version and checksums. Its review status is kept separately.
4. **Graph:** the specification refers to the dataset version and, for annotations, the exact stored result revision. Matplotlib draws the previews and the PDF, PNG, SVG and TIFF exports, with a lineage file.
5. **Figure:** objects refer to graphs and images by key, with positions in mm. Exports are drawn by the same renderer.
6. **Report:** blocks refer to the stored result revision, graphs and figures. Text, tables and pictures are read from them at each preview and export; the PDF has a description file beside it.
7. **Archive:** a checked ZIP. Import verifies everything before the project becomes available.

## 6. Cross-cutting rules
- Long work runs off the GUI thread, with progress where measurable, cancellation and structured errors.
- External programs get argument lists, a bounded environment, timeouts and never `shell=True`.
- Large data never travel as JSON arrays: Parquet files, row windows and file references are used instead (ADR-003).
- Execution status and scientific review status are separate (CLAUDE.md §4.6).

## 7. Known gaps (architecture level)
Windows has not been run; the macOS package is a prototype without a Developer ID signature; the licence checklist has one open point, publishing the source with a build (`docs/release/LICENCE_CHECKLIST.md`); plugins and their process model are not designed; the lock between two copies of the application (ADR-016) is untested on Windows; import memory is not streamed. See `docs/PROJECT_STATE.md` and ADR-001.

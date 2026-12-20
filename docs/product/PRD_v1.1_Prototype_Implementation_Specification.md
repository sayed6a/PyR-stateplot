# PRD v1.1 — Prototype Implementation Specification

## PyR stateplot

**Document status:** Prototype execution specification  
**Version:** 1.1  
**Date:** 13 November 2026  
**Parent document:** PRD v1.0 — PyR stateplot  
**Purpose:** Define the first executable engineering prototype, its repository, development environment, baseline dependencies, project/database bootstrap, first GUI, synthetic reference dataset, R execution contract, architecture comparison and acceptance gates.

> **Relationship to PRD v1.0:** This document supplements PRD v1.0; it does not replace it. PRD v1.0 remains the product-level specification. PRD v1.1 translates the first vertical slice into concrete implementation instructions. Technology selections below are prototype baselines, not a final production architecture approval.

---

# 1. Objective

Build a small but real desktop prototype that proves the most important technical integrations before the full application is developed.

The prototype must demonstrate this complete workflow:

1. Launch the desktop application.
2. Create a folder-based project.
3. Initialize a project manifest and SQLite database.
4. Import a deterministic synthetic scientific dataset.
5. Store the original file and a normalized analytical copy.
6. Register dataset columns and basic experimental-design metadata.
7. Validate the data and design.
8. Execute a one-way ANOVA and Tukey post-hoc comparisons using a separate R process.
9. Validate the returned result structure and numerical output.
10. Render a Matplotlib graph.
11. Save graph and analysis objects in the project.
12. Create a minimal two-panel figure using reusable graph/image objects.
13. Export a PDF and a raster image.
14. Close and reopen the project.
15. Verify the database, checksums, graph references, figure references and analysis results.
16. Export, extract and reopen a portable project archive.

The prototype is not the MVP. It is an architecture and integration proof. It should be deliberately small enough that both leading desktop-shell candidates can be compared without building two versions of the entire product.

# 2. Prototype goals and non-goals

## 2.1 Goals

- Validate the Python-first scientific core.
- Compare PySide6 against a thin Tauri desktop shell.
- Validate project-folder and SQLite initialization.
- Validate CSV/XLSX import and Parquet persistence.
- Prove one versioned experimental-design representation.
- Prove isolated R execution and structured result handling.
- Prove graph rendering and graph-object persistence.
- Prove basic figure composition and export.
- Test crash and missing-file handling.
- Measure startup, memory, import, analysis, rendering, archive and reopen behaviour.
- Produce architecture decision records (ADRs) based on evidence.

## 2.2 Non-goals

Do not implement the following in the prototype:

- Full application navigation or every planned screen.
- All 239 graph types.
- Full Statistics Studio wizard.
- Advanced mixed models, Bayesian methods or survival analysis.
- Public plugin marketplace.
- Cloud services or multi-user collaboration.
- Full microscopy processing.
- Advanced GIS or 3D visualization.
- Complete report editor.
- Commercial installer or automatic updater.
- Production-grade plugin sandbox.

The prototype must not introduce placeholders that look like completed capabilities. Unimplemented controls must be visibly disabled, marked as planned, or omitted.

# 3. Architecture decision to test

## 3.1 Shared-core principle

The two desktop candidates must use the same Python scientific core, database schema, synthetic dataset, R analysis script, graph specification, figure data model and acceptance tests.

Only the desktop shell and its communication adapter may differ.

This prevents the comparison from becoming a comparison between two unrelated applications.

## 3.2 Candidate A — PySide6

- Desktop shell: PySide6 / Qt 6.
- Presentation: Qt Widgets initially.
- Application services: Python modules called through in-process interfaces.
- Data grid: `QTableView` with a custom `QAbstractTableModel`.
- Background work: `QThreadPool`/`QRunnable` or carefully managed `QThread` workers.
- Static rendering: Matplotlib QtAgg backend.
- Figure proof: `QGraphicsScene` and `QGraphicsView`.
- Statistical execution: separate `Rscript` process.

Use Qt Widgets for the first proof. Do not combine Qt Widgets and QML without a documented reason. The prototype is testing desktop workflow and integration, not designing the final visual brand.

## 3.3 Candidate B — Tauri

- Desktop shell: Tauri 2.
- Frontend: React + TypeScript for the prototype unless a separate ADR justifies Svelte.
- Host: Rust commands and Tauri capabilities.
- Python backend: packaged or development sidecar process.
- Python scientific core: exactly the same package used by Candidate A.
- R execution: same isolated R process manager.
- Data transfer: small command payloads over a controlled JSON Lines protocol; large data remain in project files and are referenced by paths/IDs.

The frontend must not receive unrestricted filesystem, shell or backend execution access. Define narrow Tauri commands and capabilities for the prototype.

## 3.4 Architecture decision rule

Do not select a production framework based on visual preference alone. Compare:

- Scientific-core integration.
- Responsiveness of the data grid.
- Graph preview and export quality.
- Figure object manipulation.
- Python/R process management.
- Memory use and startup time.
- Cross-platform behaviour.
- Installer size and packaging complexity.
- Licensing obligations.
- Code complexity and expected maintenance burden.

If Candidate B does not demonstrate a measurable user-experience or maintainability advantage, prefer the simpler Python-first architecture. If Candidate A cannot deliver the required interface quality or figure editing without extensive workarounds, retain Tauri as a serious alternative.

---

# 4. Supported prototype environments

## 4.1 Primary reference environment

- Operating system: macOS on Apple Silicon.
- Reference hardware: Apple M4, 16 GB RAM, 256 GB storage.
- Python: 3.14.10 for the primary prototype environment.
- Architecture: native ARM64; do not run the main development environment under Rosetta unless testing Intel compatibility.

## 4.2 Windows comparison environment

- Windows 11 x86-64 on a representative modern computer.
- Python 3.14.x.
- R 4.6.2.
- Same dependency lock and synthetic fixtures where platform compatibility permits.

## 4.3 Python compatibility policy

- Primary prototype interpreter: Python 3.14.10.
- Secondary compatibility target: Python 3.13.18.
- Project metadata should initially declare `>=3.13,<3.15`.
- Do not target Python 3.15 for the initial prototype. Add it only after Qt, scientific-package wheels and the complete test suite have been verified together.
- Commit the exact cross-platform lockfile generated by the selected package manager. Do not hand-edit the lockfile.

Python 3.14.10 was released on 25 October 2026. Python 3.13.18 is also available as a maintenance release. The final supported interpreter range must be rechecked during the architecture freeze, not assumed from this document alone.

## 4.4 R runtime

- Prototype R version: 4.6.2.
- R entry point: `Rscript` discovered through a validated runtime configuration.
- Required package: `jsonlite` 2.0.0.
- Recommended environment management: `renv` 1.3.1.
- Statistical method for this prototype: base R `stats::aov` and `stats::TukeyHSD`.

R 4.6.2 was published by CRAN on 29 October 2026. `renv` 1.3.1 is available as a project-environment and lockfile manager. The base `stats` package is part of R; `jsonlite` is used only for the structured result interchange in this prototype.

---

# 5. Initial dependency baseline

The following versions are the proposed direct dependency baseline as checked on 13 November 2026. They must be resolved, installed, tested on both platforms and committed to `uv.lock`. If a package cannot be installed or validated on both target environments, document the conflict and select a compatible version through an ADR. Do not silently change versions.

## 5.1 Runtime dependencies

| Component | Prototype version | Responsibility | Status |
|---|---:|---|---|
| Python | 3.14.10 | Runtime | Primary |
| PySide6 | 6.12.0 | Desktop UI candidate A | Primary |
| NumPy | 2.5.4 | Numerical arrays | Primary |
| SciPy | 1.18.1 | Numerical reference utilities | Primary |
| pandas | 3.1.1 | Interoperability and tabular import | Primary |
| Polars | 2.1.0 | Columnar/lazy data prototype | Primary, adapter only |
| PyArrow | 26.0.1 | Arrow and Parquet | Primary |
| Matplotlib | 3.11.2 | Static graphs and QtAgg | Primary |
| Pydantic | 2.14.3 | Typed settings and request/result validation | Primary |
| openpyxl | 3.1.5 | `.xlsx` import/export engine | Primary |
| SQLite | Python standard library | Project metadata database | No extra package |
| pathlib, uuid, hashlib, logging, subprocess | Python standard library | Paths, IDs, checksums, logs and R process | No extra package |

Do not add Plotly, GeoPandas, Cartopy, PyVista, NetworkX, image-analysis libraries or a full document-generation stack to this initial baseline. Add optional dependencies only when the relevant milestone is authorized and the need is demonstrated.

## 5.2 Development dependencies

| Tool | Prototype version | Responsibility |
|---|---:|---|
| uv | Pin the selected installed release in developer documentation/CI | Environment and lockfile management |
| pytest | 9.2.0 | Automated tests |
| pytest-cov | 7.1.0 | Test coverage |
| Ruff | 0.16.8 | Linting and formatting |
| Git | Supported current version | Source control |

The lockfile must include all transitive dependencies and platform markers. `pyproject.toml` should state compatible version ranges or exact direct pins for the prototype; `uv.lock` captures the fully resolved dependency graph.

## 5.3 R dependencies

| Package | Version | Responsibility |
|---|---:|---|
| R | 4.6.2 | Runtime |
| stats | Bundled with R | ANOVA and Tukey HSD |
| jsonlite | 2.0.0 | JSON result output |
| renv | 1.3.1 | Project environment recording/restoration |

## 5.4 Qt licensing gate

PySide6/Qt for Python is distributed under LGPLv3/GPLv3 and commercial licensing options. Before choosing a commercial distribution model, conduct a licence review covering the intended Qt modules, linking/distribution approach, modifications, notices and any commercial licensing needs. A technical prototype does not settle the legal distribution model.

---

# 6. Development environment setup

## 6.1 Repository prerequisites

Install:

- Git.
- Python 3.14.10 (and optionally 3.13.18 for compatibility checks).
- `uv`.
- R 4.6.2.
- A C/C++ build toolchain only when required by the selected package or packaging process.
- VS Code or another Python/TypeScript-capable IDE.

Do not install Qt separately for the normal PySide6 wheel-based development environment unless a specific build-from-source or deployment need requires it. PySide6 wheels provide the Qt binaries used by the Python package.

## 6.2 Environment commands

The following commands are the intended developer workflow. Exact installer commands for `uv`, Python and R should be taken from their official distribution pages for the developer's operating system.

```bash
# Verify tools
python3.14 --version
Rscript --version
git --version
uv --version

# Clone repository
git clone <repository-url>
cd pyr-stateplot

# Select the reference Python version
uv python install 3.14.10

# Resolve and install the locked environment
uv sync --all-groups

# Verify dependency consistency
uv lock --check

# Run checks
uv run ruff check .
uv run ruff format --check .
uv run pytest

# Launch the Qt prototype
uv run pyr-stateplot
```

For an existing machine that only has Python 3.13, use the documented compatibility environment rather than changing the global Python installation. Keep application dependencies inside the project's managed virtual environment.

## 6.3 R package bootstrap

The first-time developer setup should:

1. Detect `Rscript`.
2. Verify R version.
3. Create or initialize the project-local R environment.
4. Install the pinned `jsonlite` package if permitted and available.
5. Record `renv.lock`.
6. Run an R smoke test.
7. Store runtime diagnostics without storing credentials.

Do not make the application install R packages silently on every launch. Package installation should occur through an explicit runtime setup workflow with visible progress and errors. For offline execution, required packages must already exist in the managed environment.

---

# 7. Repository structure

Use a small monorepo so that the scientific core is shared between candidate desktop shells.

```text
pyr-stateplot/
│
├── README.md
├── LICENSE
├── THIRD_PARTY_NOTICES.md
├── pyproject.toml
├── uv.lock
├── .python-version
├── .gitignore
├── .editorconfig
│
├── apps/
│   └── desktop_tauri_spike/
│       ├── README.md
│       ├── src-tauri/
│       └── ui/
│
├── src/
│   └── pyr_stateplot/
│       ├── __init__.py
│       ├── __main__.py
│       ├── bootstrap/
│       │   ├── app_config.py
│       │   └── dependency_check.py
│       ├── domain/
│       │   ├── project.py
│       │   ├── dataset.py
│       │   ├── experiment.py
│       │   ├── analysis.py
│       │   ├── graph.py
│       │   └── figure.py
│       ├── application/
│       │   ├── project_service.py
│       │   ├── dataset_service.py
│       │   ├── experiment_service.py
│       │   ├── analysis_service.py
│       │   ├── graph_service.py
│       │   └── archive_service.py
│       ├── infrastructure/
│       │   ├── database/
│       │   │   ├── connection.py
│       │   │   ├── migrations/
│       │   │   │   └── 001_initial.sql
│       │   │   └── repository.py
│       │   ├── storage/
│       │   │   ├── parquet_store.py
│       │   │   ├── file_store.py
│       │   │   └── checksums.py
│       │   ├── importers/
│       │   │   ├── csv_importer.py
│       │   │   └── xlsx_importer.py
│       │   ├── statistics/
│       │   │   ├── r_process.py
│       │   │   ├── schemas.py
│       │   │   └── scripts/
│       │   │       └── one_way_anova.R
│       │   └── rendering/
│       │       ├── matplotlib_renderer.py
│       │       └── figure_export.py
│       ├── interfaces/
│       │   ├── schemas/
│       │   └── jsonl_protocol/
│       ├── presentation/
│       │   └── qt/
│       │       ├── __init__.py
│       │       ├── main.py
│       │       ├── main_window.py
│       │       ├── navigation.py
│       │       ├── dashboard.py
│       │       └── data_table/
│       │           ├── table_model.py
│       │           └── table_view.py
│       └── shared/
│           ├── errors.py
│           ├── ids.py
│           └── logging_config.py
│
├── prototype_data/
│   ├── reference_groups.csv
│   └── generate_reference_data.py
│
├── r-runtime/
│   ├── README.md
│   ├── renv.lock
│   └── .Rprofile
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── scientific_validation/
│   ├── ui/
│   ├── end_to_end/
│   └── fixtures/
│
├── scripts/
│   ├── bootstrap_dev.py
│   ├── run_reference_workflow.py
│   └── verify_project.py
│
├── docs/
│   ├── architecture/
│   │   ├── ADR-001-desktop-shell.md
│   │   └── ADR-002-runtime-boundaries.md
│   ├── development/
│   └── testing/
│
└── .github/
    └── workflows/
        ├── python-tests.yml
        └── cross-platform-smoke.yml
```

## 7.1 Repository rules

- `src/pyr_stateplot/domain` must not import PySide6, React, Tauri, R or renderer libraries.
- `application` coordinates use cases and domain objects.
- `infrastructure` contains concrete database, filesystem, R and rendering adapters.
- `src/pyr_stateplot/presentation/qt` contains Qt-specific code only.
- `apps/desktop_tauri_spike` contains the thin alternative shell only.
- Shared schemas must be versioned and validated.
- No application logic should be duplicated between the two desktop candidates.
- Keep the user project folder separate from the source-code repository.

---

# 8. Initial `pyproject.toml` baseline

The following is a starting configuration. `uv lock` must resolve it on the actual development system, and the resulting `uv.lock` must be checked into Git. Review all package licences and transitive dependencies before distribution.

```toml
[project]
name = "pyr-stateplot"
version = "0.1.0"
description = "Cross-platform scientific data analysis and figure composition desktop application"
requires-python = ">=3.13,<3.15"

# Prototype reference versions, checked 2026-11-13.
dependencies = [
  "PySide6==6.12.0",
  "numpy==2.5.4",
  "scipy==1.18.1",
  "pandas==3.1.1",
  "polars==2.1.0",
  "pyarrow==26.0.1",
  "matplotlib==3.11.2",
  "pydantic==2.14.3",
  "openpyxl==3.1.5",
]

[project.scripts]
pyr-stateplot = "pyr_stateplot.presentation.qt.main:main"

[dependency-groups]
dev = [
  "pytest==9.2.0",
  "pytest-cov==7.1.0",
  "ruff==0.16.8",
]

[build-system]
requires = ["hatchling>=1.26,<2"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/pyr_stateplot"]

[tool.ruff]
line-length = 100
target-version = "py313"
src = ["src", "apps"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers"

[tool.coverage.run]
branch = true
source = ["pyr_stateplot"]
```

`.python-version`:

```text
3.14.10
```

Do not manually create a fake `uv.lock`. Generate it after resolving the environment. The lockfile must contain the exact resolved transitive packages and supported platform markers.

---

# 9. First application GUI

## 9.1 First screen

The initial Qt application must show:

- Application title: `PyR stateplot`.
- Main menu: File, Project, Data, View, Help.
- Navigation sidebar: Dashboard, Data, Experiment, Analysis, Graphs, Figures.
- Workspace area with a welcome/dashboard panel.
- Status bar showing project state and runtime readiness.

Do not build every module screen in M0. Only create functional navigation for completed prototype modules. Future modules may be listed as disabled/coming later, or omitted until implemented.

## 9.2 Required project interactions

- Create project.
- Open project.
- Close project.
- Display project metadata.
- Import the reference CSV.
- Open dataset preview.
- Run the reference analysis.
- Display analysis status and result summary.
- Open the generated graph.
- Create and export the two-panel figure.

## 9.3 Data grid requirements

Use Qt's model/view architecture:

- `QTableView` for display.
- A custom `QAbstractTableModel` for data access.
- The model must serve cells on demand rather than creating one widget per cell.
- Use proxy models or a dataset query layer for sorting/filtering; do not copy the entire dataset for every table action.
- Keep GUI-thread operations short.
- Avoid loading the million-row benchmark into a Python list of GUI cell objects.

## 9.4 Background task behaviour

Import, R execution, graph rendering, archive creation and other potentially long operations must execute outside the GUI thread.

The UI must receive structured progress/state events and support cancellation where the underlying operation can be safely cancelled.

A completed GUI command is not equivalent to a successful scientific calculation. Each job must finish with a defined success, warning, failure or cancellation state.

## 9.5 Minimal Qt shell starter

The first Qt screen may begin with a simple `QMainWindow`, sidebar and central workspace. Keep this code in `pyr_stateplot.presentation.qt`, while calling project and dataset services from the application layer.

```python
import sys

from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QSplitter, QListWidget, QWidget, QVBoxLayout
from PySide6.QtCore import Qt


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PyR stateplot — Prototype")
        self.resize(1280, 820)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.navigation = QListWidget()
        self.navigation.addItems(["Dashboard", "Data", "Experiment", "Analysis", "Graphs", "Figures"])
        self.navigation.setFixedWidth(210)

        workspace = QWidget()
        layout = QVBoxLayout(workspace)
        layout.addWidget(QLabel("Welcome to PyR stateplot"))
        layout.addWidget(QLabel("Create or open a project to begin."))

        splitter.addWidget(self.navigation)
        splitter.addWidget(workspace)
        splitter.setStretchFactor(1, 1)
        self.setCentralWidget(splitter)
        self.statusBar().showMessage("No project open")


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
```

This is only the shell proof. It is not the final navigation or dashboard implementation.

---

# 10. First project-folder layout

Creating a project named `ReferenceStudy` should produce a minimal folder such as:

```text
ReferenceStudy/
├── project.json
├── project.sqlite
├── manifest.json
├── data/
│   ├── raw/
│   ├── imported/
│   └── processed/
├── analyses/
│   ├── configurations/
│   └── results/
├── graphs/
│   ├── configurations/
│   └── exports/
├── figures/
│   ├── documents/
│   └── exports/
├── reports/
├── provenance/
│   └── events/
├── environments/
│   └── R/
├── cache/
└── logs/
```

Directories that are not needed may be created lazily. The project must use relative paths for files inside the project. Cache data must be regenerable and must never be the only copy of a scientific result or source asset.

## 10.1 `project.json`

Minimum fields:

```json
{
  "project_id": "UUID",
  "name": "ReferenceStudy",
  "description": "Synthetic prototype study",
  "project_format_version": 1,
  "database_schema_version": 1,
  "created_at": "ISO-8601 timestamp",
  "updated_at": "ISO-8601 timestamp"
}
```

## 10.2 Manifest

The manifest should identify managed project files and their hashes. For the prototype, it may be rebuilt from the database and filesystem after a successful save/export. It must not claim that an external reference is embedded in the project.

---

# 11. Initial SQLite database schema

This schema is intentionally limited to the first vertical slice. It is not the final universal scientific database schema. Use explicit numbered SQL migrations. Enable foreign keys on every SQLite connection.

## 11.1 Initial migration

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE projects (
    project_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE experiments (
    experiment_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    design_type TEXT NOT NULL,
    configuration_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

-- Stable dataset identity. Immutable file states belong in dataset_versions.
CREATE TABLE datasets (
    dataset_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    experiment_id TEXT,
    name TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id)
);

CREATE TABLE dataset_versions (
    dataset_version_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    storage_format TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count >= 0),
    column_count INTEGER NOT NULL CHECK (column_count >= 0),
    sha256 TEXT NOT NULL,
    source_dataset_version_id TEXT,
    transformation_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (dataset_id) REFERENCES datasets(dataset_id),
    FOREIGN KEY (source_dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    UNIQUE (dataset_id, version_number)
);

CREATE TABLE dataset_columns (
    column_id TEXT PRIMARY KEY,
    dataset_version_id TEXT NOT NULL,
    column_name TEXT NOT NULL,
    data_type TEXT NOT NULL,
    measurement_level TEXT,
    scientific_role TEXT,
    unit_symbol TEXT,
    column_position INTEGER NOT NULL CHECK (column_position >= 0),
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    UNIQUE (dataset_version_id, column_name),
    UNIQUE (dataset_version_id, column_position)
);

CREATE TABLE experimental_units (
    unit_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    external_unit_label TEXT NOT NULL,
    unit_type TEXT NOT NULL,
    parent_unit_id TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    FOREIGN KEY (parent_unit_id) REFERENCES experimental_units(unit_id),
    UNIQUE (experiment_id, external_unit_label)
);

CREATE TABLE conditions (
    condition_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    condition_name TEXT NOT NULL,
    condition_type TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    UNIQUE (experiment_id, condition_name)
);

CREATE TABLE unit_conditions (
    unit_id TEXT NOT NULL,
    condition_id TEXT NOT NULL,
    assignment_role TEXT NOT NULL DEFAULT 'assigned',
    PRIMARY KEY (unit_id, condition_id),
    FOREIGN KEY (unit_id) REFERENCES experimental_units(unit_id),
    FOREIGN KEY (condition_id) REFERENCES conditions(condition_id)
);

-- Stable analysis identity; each configuration/execution is a revision.
CREATE TABLE analyses (
    analysis_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

CREATE TABLE analysis_revisions (
    analysis_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    dataset_version_id TEXT NOT NULL,
    method_id TEXT NOT NULL,
    configuration_json TEXT NOT NULL,
    execution_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (analysis_id, revision),
    FOREIGN KEY (analysis_id) REFERENCES analyses(analysis_id),
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id)
);

CREATE TABLE analysis_results (
    result_id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL,
    analysis_revision INTEGER NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (analysis_id, analysis_revision)
        REFERENCES analysis_revisions(analysis_id, revision)
);

CREATE TABLE graphs (
    graph_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    dataset_version_id TEXT NOT NULL,
    analysis_id TEXT,
    analysis_revision INTEGER,
    configuration_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(dataset_version_id),
    FOREIGN KEY (analysis_id, analysis_revision)
        REFERENCES analysis_revisions(analysis_id, revision)
);

CREATE TABLE figures (
    figure_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    page_configuration_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

CREATE TABLE figure_objects (
    object_id TEXT PRIMARY KEY,
    figure_id TEXT NOT NULL,
    object_type TEXT NOT NULL,
    source_reference TEXT,
    x REAL NOT NULL,
    y REAL NOT NULL,
    width REAL NOT NULL CHECK (width > 0),
    height REAL NOT NULL CHECK (height > 0),
    rotation REAL NOT NULL DEFAULT 0,
    z_index INTEGER NOT NULL DEFAULT 0,
    properties_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (figure_id) REFERENCES figures(figure_id)
);

CREATE TABLE provenance_events (
    event_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    object_type TEXT,
    object_id TEXT,
    event_payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

CREATE INDEX idx_experiments_project ON experiments(project_id);
CREATE INDEX idx_datasets_project ON datasets(project_id);
CREATE INDEX idx_dataset_versions_dataset ON dataset_versions(dataset_id, version_number);
CREATE INDEX idx_units_experiment ON experimental_units(experiment_id);
CREATE INDEX idx_analysis_revisions_dataset ON analysis_revisions(dataset_version_id);
CREATE INDEX idx_graphs_dataset_version ON graphs(dataset_version_id);
CREATE INDEX idx_figures_project ON figures(project_id);
CREATE INDEX idx_provenance_project_time ON provenance_events(project_id, created_at);
```

## 11.2 Migration rules

- Each migration is a numbered SQL file.
- Run migrations in a transaction where SQLite permits.
- Record each applied migration in `schema_migrations`.
- Back up the database before migration.
- Validate foreign keys and integrity after migration.
- Do not modify an already released migration; create a new migration.
- Do not use `ON DELETE CASCADE` for important scientific records by default.
- Prefer archive/soft-delete workflows where deletion could break scientific lineage.
- Keep data files and database commits coordinated using temporary file writes and explicit recovery logic.

## 11.3 SQLite operational rules

- Use `PRAGMA foreign_keys = ON` for every connection.
- Use WAL mode for local project databases only if the backup/checkpoint workflow is implemented correctly.
- Do not place an active WAL-mode project database on a network filesystem. SQLite documents that WAL requires participating processes to share memory on the same host and does not work over network filesystems.
- Use a single-writer coordination strategy within the app.
- Use parameterized SQL; never interpolate user strings into SQL commands.

---

# 12. Synthetic reference dataset

Create one stable synthetic dataset for numerical validation. Do not use unpublished personal research data in routine CI.

## 12.1 Dataset purpose

The data are designed to test a one-way ANOVA with three independent groups and six experimental units per group. These data are a computational fixture, not a claim that ANOVA assumptions have been adequately demonstrated for a real scientific study.

This fixture is required for deterministic prototype tests but does not satisfy real-data scientific validation. Before any analysis or graphics feature is marked **Verified**, use the separate source-linked real-data validation process in PRD v1.0 section 19.2 and the dataset catalog. Keep that evidence gate distinct from this synthetic fixture's computational gate.

## 12.2 `reference_groups.csv`

```csv
unit_id,group,response
U01,Control,10
U02,Control,11
U03,Control,9
U04,Control,10
U05,Control,12
U06,Control,8
U07,Treatment_A,15
U08,Treatment_A,14
U09,Treatment_A,16
U10,Treatment_A,15
U11,Treatment_A,17
U12,Treatment_A,13
U13,Treatment_B,19
U14,Treatment_B,18
U15,Treatment_B,20
U16,Treatment_B,21
U17,Treatment_B,19
U18,Treatment_B,17
```

## 12.3 Expected descriptive values

| Group | n | Mean | Sample SD |
|---|---:|---:|---:|
| Control | 6 | 10.000000 | 1.414214 |
| Treatment_A | 6 | 15.000000 | 1.414214 |
| Treatment_B | 6 | 19.000000 | 1.414214 |

Total independent experimental units: 18.

## 12.4 Expected one-way ANOVA values

| Quantity | Expected value |
|---|---:|
| Between-group df | 2 |
| Within-group df | 15 |
| F statistic | 61.0 |
| P value | approximately 6.2413737382227e-08 |
| Within-group mean square | 2.0 |

Numerical tests should use explicit absolute/relative tolerances. The test must compare the same analysis definition and convention; do not compare rounded display strings.

## 12.5 Expected Tukey HSD comparisons

| Contrast | Mean difference | Adjusted p-value, approximate |
|---|---:|---:|
| Treatment_A − Control | 5 | 0.0000547217 |
| Treatment_B − Control | 9 | 0.0000000393 |
| Treatment_B − Treatment_A | 4 | 0.0005321828 |

The R `TukeyHSD` result order and contrast naming must be normalized by the Python adapter before storage. Test values with tolerances rather than string equality.

## 12.6 Additional fixture variants

Generate separate test fixtures for:

- One missing response value.
- A duplicated unit identifier.
- An unknown group label.
- A non-numeric value in the response column.
- Unequal group sizes.
- An empty dataset.
- A repeated-measures structure with multiple timepoints per unit.

Do not modify the core numerical reference fixture to insert missing values or deliberate errors. Keep the canonical successful fixture immutable.

---

# 13. R execution contract

## 13.1 Process isolation

Run R as an external process using `subprocess` with an argument list. Do not use `shell=True`.

For the prototype, the Python service should:

1. Validate the input dataset and analysis configuration.
2. Write a request JSON file to an analysis-specific temporary work directory.
3. Provide the selected dataset file path to R.
4. Invoke `Rscript` with the approved script and request path.
5. Capture stdout and stderr separately.
6. Apply a configurable timeout.
7. Check exit code and expected result file.
8. Validate the JSON response using a Pydantic model.
9. Store the result and execution log.
10. Remove temporary files only after durable results are stored or a failure record is written.

The R program must not write protocol output to an uncontrolled stdout stream. Its structured result should be written to a designated output file using a temporary file followed by an atomic rename where supported.

## 13.2 Request format

```json
{
  "protocol_version": "1.0",
  "request_id": "REQ-0001",
  "analysis_id": "AN-0001",
  "operation": "one_way_anova",
  "input_data_path": "<absolute-or-resolved-input-path>",
  "output_path": "<temporary-output-path>",
  "columns": {
    "unit_id": "unit_id",
    "group": "group",
    "response": "response"
  },
  "settings": {
    "alpha": 0.05,
    "posthoc": "tukey_hsd",
    "reference_level": "Control"
  }
}
```

The service must resolve project-relative paths itself. Reject paths that escape the allowed temporary/project scope unless the user has explicitly approved the relevant external-file access.

## 13.3 Response format

```json
{
  "protocol_version": "1.0",
  "request_id": "REQ-0001",
  "analysis_id": "AN-0001",
  "status": "completed",
  "method_id": "one_way_anova",
  "sample_information": {
    "n_total": 18,
    "experimental_units": 18,
    "group_count": 3
  },
  "test": {
    "statistic_name": "F",
    "statistic": 61.0,
    "df_numerator": 2,
    "df_denominator": 15,
    "p_value": 6.2413737382227e-08
  },
  "group_summaries": [],
  "comparisons": [],
  "diagnostics": [],
  "warnings": [],
  "environment": {
    "engine": "R",
    "r_version": "4.6.2",
    "packages": {
      "jsonlite": "2.0.0"
    }
  }
}
```

This is a contract example. The implementation must include actual group summaries and comparison records, not leave them empty after a supposedly successful Tukey analysis.

## 13.4 Failure states

The Python adapter must distinguish:

- R executable not found.
- Unsupported R version.
- Required package missing.
- Input file missing.
- Invalid dataset schema.
- Invalid analysis configuration.
- R process timeout.
- R process crash/non-zero exit.
- Output file missing or malformed.
- Result schema validation failure.
- Analysis completed with warnings.
- Analysis completed successfully.

No failure should be translated into a successful result with a null p-value.

## 13.5 R script implementation outline

The prototype's `one_way_anova.R` should follow this pattern. This is a starting implementation, and it must be covered by the reference tests before being treated as verified.

```r
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 1) {
  stop("Expected one request JSON path")
}

request_path <- args[[1]]
request <- jsonlite::fromJSON(request_path, simplifyVector = TRUE)

required <- c("request_id", "analysis_id", "input_data_path", "output_path", "columns")
missing_fields <- setdiff(required, names(request))
if (length(missing_fields) > 0) {
  stop(paste("Missing request fields:", paste(missing_fields, collapse = ", ")))
}

result <- tryCatch({
  dat <- read.csv(request$input_data_path, stringsAsFactors = FALSE)
  col_map <- request$columns
  unit_col <- col_map$unit_id
  group_col <- col_map$group
  response_col <- col_map$response

  needed <- c(unit_col, group_col, response_col)
  if (!all(needed %in% names(dat))) {
    stop("One or more mapped columns are absent from the input data")
  }
  if (anyNA(dat[[unit_col]]) || anyDuplicated(dat[[unit_col]])) {
    stop("Experimental-unit identifiers must be present and unique for this fixture")
  }
  if (!is.numeric(dat[[response_col]]) || anyNA(dat[[response_col]])) {
    stop("Response column must be numeric and complete for this reference analysis")
  }

  dat[[group_col]] <- factor(dat[[group_col]])
  fit <- stats::aov(dat[[response_col]] ~ dat[[group_col]])
  tab <- summary(fit)[[1]]
  tukey <- as.data.frame(stats::TukeyHSD(fit)[[1]])
  tukey$contrast <- rownames(tukey)

  split_values <- split(dat[[response_col]], dat[[group_col]])
  summaries <- lapply(split_values, function(x) {
    list(n = length(x), mean = mean(x), sd = stats::sd(x))
  })

  list(
    protocol_version = request$protocol_version,
    request_id = request$request_id,
    analysis_id = request$analysis_id,
    status = "completed",
    method_id = "one_way_anova",
    sample_information = list(
      n_total = nrow(dat),
      experimental_units = length(unique(dat[[unit_col]])),
      group_count = nlevels(dat[[group_col]])
    ),
    test = list(
      statistic_name = "F",
      statistic = unname(tab[1, "F value"]),
      df_numerator = unname(tab[1, "Df"]),
      df_denominator = unname(tab[2, "Df"]),
      p_value = unname(tab[1, "Pr(>F)"])
    ),
    group_summaries = summaries,
    comparisons = lapply(seq_len(nrow(tukey)), function(i) {
      list(
        contrast = tukey$contrast[[i]],
        estimate = tukey$diff[[i]],
        ci_lower = tukey$lwr[[i]],
        ci_upper = tukey$upr[[i]],
        p_adjusted = tukey$`p adj`[[i]]
      )
    }),
    warnings = list(),
    environment = list(R = R.version.string, packages = list(jsonlite = as.character(utils::packageVersion("jsonlite"))))
  )
}, error = function(e) {
  list(
    protocol_version = request$protocol_version,
    request_id = request$request_id,
    analysis_id = request$analysis_id,
    status = "failed",
    error = list(type = class(e)[[1]], message = conditionMessage(e))
  )
})

output_path <- request$output_path
temporary_path <- paste0(output_path, ".tmp")
jsonlite::write_json(result, temporary_path, auto_unbox = TRUE, pretty = TRUE, na = "null", digits = NA)
if (!file.rename(temporary_path, output_path)) {
  stop("Could not move temporary result file into its final location")
}
if (identical(result$status, "failed")) {
  quit(save = "no", status = 1)
}
```

The Python adapter must still validate the complete response. Never trust that a process produced a valid response merely because it exited with status zero.

---

# 14. Graph and figure prototype

## 14.1 Graph types

Implement only:

- Grouped scatter/strip plot with raw observations.
- Box plot or another compact distribution view.
- Mean-and-confidence-interval comparison plot.

At least one graph must attach the result object from the R analysis. The annotation must reference the analysis ID and result ID.

## 14.2 Graph configuration

A minimal graph configuration must record:

- Graph ID and graph type.
- Source dataset ID and version.
- X/Y/group mappings.
- Aggregation rule.
- Whether raw points are shown.
- Axis labels and scale.
- Series appearance.
- Analysis/result references.
- Renderer name and version.

## 14.3 Figure Composer proof

Build a minimal two-panel figure with:

- Panel A: raw-point distribution graph.
- Panel B: group estimate or comparison graph.
- Panel labels A and B.
- Editable text title.
- Adjustable panel positions and dimensions.
- Saved object coordinates independent of screen pixels.

The two panels must remain linked to their source graph objects. Export at least PDF and PNG; test SVG and TIFF if the selected renderers support them without unacceptable loss of fidelity.

---

# 15. Data and file handling rules

## 15.1 Import transaction

Dataset import should use a staged process:

1. Validate source path and format.
2. Read and inspect a preview.
3. Configure header, delimiter, encoding and column types.
4. Create a staged copy of the original file under `data/raw`.
5. Write normalized analytical data to a temporary processed path.
6. Compute checksums.
7. Validate row/column counts and metadata.
8. Commit database metadata in a transaction.
9. Rename staged data into final project locations.
10. Record provenance.

The exact ordering of filesystem and database operations must be designed so an interrupted operation can be recovered. Filesystem rename and SQLite transaction do not form one atomic transaction together. Include a recovery journal or staged-import record so the app can reconcile incomplete operations.

## 15.2 Storage format

- Original CSV/XLSX is preserved in `data/raw`.
- The first prototype's normalized analytical copy is stored as Parquet.
- SQLite stores metadata and relationships, not all measurement cells.
- JSON is used for compact configuration and structured results, not large raw arrays.
- Large assets use file references and checksums.

## 15.3 Dataset loading

The table model must request values on demand. The first prototype can load the 18-row fixture fully, but the interface abstraction must not assume that all future datasets fit in memory. A separate performance fixture must test 100,000 and 1,000,000 rows using the selected lazy/virtualized approach.

---

# 16. Tauri spike communication contract

For Candidate B, do not expose a local unauthenticated HTTP server simply to connect the UI to Python.

The prototype should launch the Python backend as a sidecar and communicate through a narrow JSON Lines protocol over stdin/stdout, or another documented secure local IPC mechanism.

Requirements:

- One JSON object per line.
- Every request includes `request_id` and `protocol_version`.
- Every response echoes `request_id`.
- stdout is reserved for protocol messages; logs go to stderr.
- Large data are represented by approved file references, not JSON arrays.
- Backend operations are allowlisted.
- The Rust host validates command names and argument shapes.
- The frontend receives only the capabilities needed for the active workflow.
- Plugin code is not part of the prototype.

The PySide6 candidate should invoke the same application services directly, with background work dispatched away from the GUI thread. This keeps the core independent of transport.

---

# 17. Prototype test plan

## 17.1 Unit tests

- Project manifest validation.
- UUID and path utilities.
- Dataset schema validation.
- CSV and XLSX import parsing.
- Checksum calculation.
- Database migration.
- Foreign-key constraints.
- Analysis request validation.
- R response validation.
- Graph configuration validation.
- Figure geometry serialization.

## 17.2 Integration tests

- Create project and initialize database.
- Import fixture and persist Parquet.
- Register column metadata.
- Create experiment and units.
- Execute R script.
- Validate ANOVA and Tukey results.
- Render graph.
- Save graph configuration.
- Create figure objects.
- Export figure.
- Reopen and validate project references.

## 17.3 Failure tests

- Kill R during execution.
- Provide malformed input JSON.
- Remove required R package.
- Interrupt dataset import.
- Simulate disk-full or permission error where practical.
- Remove an image/graph asset.
- Corrupt a Parquet file.
- Modify a source file after checksum creation.
- Interrupt archive creation.
- Attempt to open a project with a newer unsupported schema version.

## 17.4 UI tests

- Main window opens.
- Create/Open Project actions work.
- Import dialog returns a validated dataset.
- Data grid displays and edits the fixture.
- Analysis starts without freezing the GUI.
- Results panel renders structured data.
- Graph view opens and exports.
- Figure page can select, move and resize objects.
- Project save/reopen restores the workspace objects.

Use deterministic tests for core logic. UI screenshot tests may supplement, but must not be the sole evidence of correctness.

---

# 18. Performance benchmark matrix

Benchmark both UI candidates using the same data, machine class and workflow.

| Benchmark | Workload | Measurement |
|---|---|---|
| Startup | Cold launch, no project open | Time to interactive window |
| Project open | Reference project | Time to dashboard ready |
| Spreadsheet | 100,000 rows | Scroll/filter latency and peak memory |
| Large dataset | 1,000,000 rows | Import, query and visible-row rendering |
| R execution | Reference ANOVA | Wall time and GUI responsiveness |
| Graph render | 100,000 points | Render time and memory |
| Figure editing | 20 objects including 4 graphs/images | Drag/resize frame latency |
| Export | Two-panel PDF/PNG | Time, file size and output correctness |
| Save/reopen | Reference project | Time and integrity verification |
| Installer | Clean target machine | Size, installation steps and first-launch success |

## 18.1 Initial targets

These are provisional engineering targets, not existing performance claims:

- Cold startup to interactive window: under 5 seconds on the reference machine.
- Ordinary UI action latency: 95th percentile under 100 ms, excluding explicit compute jobs and large disk operations.
- Basic graph preview on the agreed medium fixture: under 2 seconds.
- Background statistical execution must not freeze the UI.
- The 100,000-row grid must use virtualized rendering.
- One-million-row operations must avoid unnecessary full-data copies and must be measured with peak memory.
- A project must not lose committed metadata or outputs after an interrupted operation.

If a target is missed, profile and document the bottleneck before changing architecture. Do not claim a target has passed without storing the measured result, machine details and benchmark procedure.

---

# 19. Milestone plan for the prototype

## P0 — Repository and environment bootstrap

Deliver:

- Repository skeleton.
- `pyproject.toml` and generated `uv.lock`.
- Python runtime verification.
- R runtime verification.
- Lint/test configuration.
- CI for macOS and Windows.
- Minimal Qt main window.

Exit gate: the app launches on both target OSes, core imports work, R is detected or a clear setup warning is shown, and CI runs the same smoke tests.

## P1 — Project and database bootstrap

Deliver:

- Project creation/open.
- Manifest.
- SQLite connection layer.
- Migration runner.
- Initial migration.
- Integrity checker.
- Project save/reopen test.

Exit gate: project opens after a clean restart, foreign keys are enforced and schema version is recorded.

## P2 — Dataset import and storage

Deliver:

- CSV importer.
- XLSX importer.
- Preview and metadata.
- Raw-file preservation.
- Parquet storage.
- Checksums and import provenance.
- Basic Qt data grid.

Exit gate: import, display, save and reopen the reference fixture with exact row/column counts and matching checksum.

## P3 — Experimental design slice

Deliver:

- One experiment object.
- Three groups/conditions.
- 18 independent units.
- Dataset-to-design mapping.
- Validation of duplicate IDs and unknown group levels.

Exit gate: correct design passes; malformed variants fail with structured errors.

## P4 — R analysis integration

Deliver:

- R runtime detection.
- Request/response schema.
- R subprocess adapter.
- One-way ANOVA.
- Tukey HSD.
- Result persistence and logs.
- Timeout/cancellation/error state.

Exit gate: results match the synthetic fixture's reference values within defined tolerances; an R failure is reported without freezing or crashing the GUI. This is the deterministic computational gate only. Complete the applicable real-data scientific validation in PRD v1.0 section 19.2 before marking the analysis scientifically Verified; if no lawful, sufficiently documented case is available, record the gap and keep that status unverified.

## P5 — Graph and figure slice

Deliver:

- Graph object model.
- Matplotlib renderer.
- Analysis-linked annotation.
- Two-panel figure editor.
- PDF and PNG export.

Exit gate: graphs and figure reopen from saved config; result annotations reference the correct result; exports pass geometry and output checks.

## P6 — Archive and recovery

Deliver:

- Project integrity check.
- Database checkpoint/backup procedure.
- ZIP export/import.
- Archive manifest and checksums.
- Missing asset detection.

Exit gate: archive extracts and opens as a valid project; missing or changed files are detected.

## P7 — Tauri comparison spike

Deliver:

- Minimal Tauri + React shell.
- Python sidecar launching.
- JSONL request/response.
- Project-open and dataset-preview workflow.
- R execution round trip.
- Simple graph preview.
- Same benchmark report as Candidate A where practical.

Exit gate: architecture decision record compares candidate results, complexity, packaging, performance and UX.

## P8 — Architecture decision and prototype report

Deliver:

- ADR for selected desktop stack.
- Dependency and licence review.
- Benchmark results.
- Known limitations.
- Updated PRD/technical specifications.
- Recommendation for MVP implementation.

Exit gate: product owner approves the architecture before the Claude master prompt is frozen.

---

# 20. Definition of Done for prototype features

A prototype feature is complete only when:

- It performs the real function described.
- Its inputs and outputs are validated.
- It handles expected errors.
- It persists required data and relationships.
- It records relevant provenance.
- Unit and integration tests pass.
- Cross-platform status is recorded.
- It has a reproducible test procedure.
- It does not use hardcoded result values in the production code path.
- Documentation explains its current limitations.
- Applicable real-data scientific validation and source-linked review are recorded before analysis or graphics functionality is marked Verified; otherwise, the evidence gap is explicit and the feature remains unverified.

The synthetic expected values may appear in test assertions, but the app's runtime result must come from the R calculation.

---

# 21. Claude coding-agent execution instructions for this prototype

When this specification is used with Claude or another coding agent:

1. Read PRD v1.0 and this PRD v1.1 before editing files.
2. Inspect the current repository and report its state.
3. Do not overwrite existing user work without review.
4. Implement one prototype milestone at a time.
5. Do not begin the Tauri spike until the shared Python core and first Qt vertical slice are sufficiently stable to reuse.
6. Use the dependency versions in this document as the initial candidate and generate a real lockfile.
7. Verify package availability and compatibility on the actual OS/interpreter.
8. Do not invent test results or claim tests passed unless they were run.
9. Do not substitute mock calculations for R execution.
10. Do not let the GUI import database internals directly; use application services.
11. Keep domain logic independent of Qt and Tauri.
12. Make all long-running work asynchronous from the GUI's perspective.
13. Do not use `shell=True` for the R subprocess.
14. Do not pass large scientific datasets as JSON arrays.
15. Preserve source data and use checksums for managed files.
16. Add tests with every feature.
17. Record architecture changes in ADRs.
18. Stop at each exit gate and report verified functionality, test results, unresolved issues and next dependencies.

---

# 22. Open decisions after the prototype

The prototype must produce evidence for these decisions:

- PySide6 or Tauri as the production desktop shell.
- Whether Qt Widgets are sufficient for the complete editor experience.
- Whether Qt Graphics View is adequate for publication figure composition.
- Whether pandas + Polars is useful or creates excess complexity.
- Whether Parquet plus Arrow meets the required project/data workflow.
- Whether CSV staging is adequate for the first R process integration or Arrow/Parquet transfer should be implemented immediately.
- R runtime installation, update and offline package strategy.
- Final packaging tool and installer strategy.
- Supported minimum OS versions and hardware.
- Qt licensing/distribution approach.

Do not treat these questions as resolved simply because the prototype compiles.

---

# 23. Current-source notes and references

The version baseline and tool recommendations were checked against current official or project-maintained sources on 13 November 2026. These sources should be rechecked before locking a production release.

1. Python 3.14.10 release information: https://www.python.org/downloads/release/python-31410/
2. Python release/version index: https://www.python.org/doc/versions/
3. Qt for Python / PySide6 6.12 documentation: https://doc.qt.io/qtforpython-6.12/
4. PySide6 6.12.0 release files: https://pypi.org/project/PySide6/6.12.0/
5. Qt for Python licensing and commercial use: https://doc.qt.io/qtforpython-6/commercial/index.html
6. PySide6 deployment tool: https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html
7. NumPy on PyPI: https://pypi.org/project/numpy/
8. SciPy on PyPI: https://pypi.org/project/scipy/
9. pandas on PyPI: https://pypi.org/project/pandas/
10. Polars on PyPI: https://pypi.org/project/polars/
11. PyArrow installation and compatibility: https://arrow.apache.org/docs/python/install.html
12. Matplotlib on PyPI: https://pypi.org/project/matplotlib/
13. Pydantic on PyPI: https://pypi.org/project/pydantic/
14. pytest on PyPI: https://pypi.org/project/pytest/
15. pytest-cov on PyPI: https://pypi.org/project/pytest-cov/
16. Ruff on PyPI: https://pypi.org/project/ruff/
17. uv project and lockfile documentation: https://docs.astral.sh/uv/guides/projects/
18. CRAN R sources and current releases: https://cran.r-project.org/sources.html
19. renv on CRAN: https://cran.r-project.org/web/packages/renv/index.html
20. jsonlite on CRAN: https://cran.r-project.org/web/packages/jsonlite/index.html
21. SQLite WAL documentation: https://www.sqlite.org/wal.html

---

# 24. Completion decision

PRD v1.1 is complete when the prototype team can create the repository, install the declared environment, run the synthetic reference workflow, execute R, persist and reopen the project, export a two-panel figure and compare the PySide6 and Tauri shells using the same core and tests.

The prototype does not authorize full MVP development automatically. The architecture decision, dependency/licence review and measured acceptance report must be reviewed first.

**Next deliverable after PRD v1.1:** an executable prototype repository or a set of milestone-specific coding prompts, beginning with P0 and P1. Do not generate the full application in one coding-agent request.

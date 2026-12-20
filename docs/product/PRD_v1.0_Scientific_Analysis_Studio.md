# Product Requirements Document (PRD) v1.0

## PyR stateplot

**Document status:** Consolidated product and engineering baseline  
**Version:** 1.0  
**Date:** 13 November 2026  
**Audience:** Product owner, software architects, developers, scientific-method reviewers, QA engineers and future coding agents  
**Purpose:** Authoritative starting specification for prototype development and the eventual Claude development master prompt.

> **Document interpretation:** This PRD defines product intent, functional requirements, data concepts, architectural boundaries, MVP scope and acceptance expectations. It does not claim that the application has been implemented. Technology choices explicitly marked *provisional* must be validated by prototypes before architecture freeze.

---

# 1. Executive summary

PyR stateplot is a cross-platform, GUI-first desktop application for managing scientific data, defining experimental designs, performing statistical analyses, creating scientific visualizations, composing publication figures, generating reports and preserving analytical provenance.

The product is intended for researchers across scientific disciplines. It must not be designed exclusively around biology or biomedical research. Its core data model must support general observations, variables, samples, experimental or observational units, conditions, time, space, measurement uncertainty and provenance. Discipline-specific functionality should be added through extensions rather than hardcoded into the universal core.

The product combines:

- A flexible spreadsheet and scientific data workspace.
- An experimental-design builder.
- Guided statistical recommendations and manual statistical configuration.
- A reusable analysis engine with diagnostics and versioned results.
- An individual scientific graph editor.
- A separate multi-panel publication figure composer.
- Scientific reporting and export.
- Reproducibility, project portability and data lineage.
- An open, permission-controlled plugin architecture.

The first release must prove one end-to-end workflow, from project creation and data import through experimental design, statistical analysis, graphing, figure composition, reporting and portable project recovery. It must not attempt to implement every proposed graph type or statistical method in the MVP.

## 1.1 Product vision

Provide researchers with one reliable desktop environment in which they can organize scientific measurements, understand their experimental design, perform appropriate statistical analyses, create clear visualizations and produce traceable publication outputs—without requiring them to write code for ordinary workflows.

The quality goal is context-appropriate, high-quality statistical analyses and publication graphics informed by curated scientific and methodological knowledge, not coding capability alone. Recommendations and templates must explain their applicability, limitations and alternatives; the product must not claim a universal “best” method or design without evidence.

## 1.2 Core value proposition

The application should combine:

- The accessible, integrated data-analysis workflow associated with GUI scientific software.
- The breadth and depth of established statistical methods available through R and Python.
- A dedicated scientific graph editor.
- A dedicated publication-figure composition workspace.
- Project-level scientific provenance and reproducibility.
- Extensibility for new disciplines, methods, graph types and data formats.

## 1.3 Product principles

1. **GUI-first:** ordinary workflows must not require programming.
2. **General science:** the universal core must not assume that all work is biological, clinical or experimental.
3. **Design-aware statistics:** statistical recommendations must account for experimental units, dependence, pairing, repeated measurements, blocking and nesting.
4. **Scientific transparency:** assumptions, exclusions, transformations, warnings and software versions must be visible and recorded.
5. **No silent scientific decisions:** the application must not silently change a method, remove observations, impute values or reinterpret measurements.
6. **Reusable objects:** datasets, analyses, graphs, figures and reports must be persistent project objects with stable identities and relationships.
7. **Separate analysis from presentation:** graph styling must not alter statistical calculations; figure layout must not alter graph mappings.
8. **Offline-first:** core functionality must work without internet connectivity.
9. **Reproducibility by design:** provenance is a core capability, not an optional afterthought.
10. **Extensible architecture:** plugins add capabilities through versioned contracts and explicit permissions.
11. **Incremental delivery:** each milestone must deliver verified working functionality.
12. **Evidence-informed quality:** statistical guidance and graphic templates must be traceable to appropriate sources, validated methods, documented limitations and review status. AI and code generation may assist implementation and explanation but are not scientific authorities.

---

# 2. Target users and use cases

## 2.1 Primary user groups

- **Researchers and laboratory scientists:** organize measurements, analyze experiments and prepare figures.
- **Quantitative scientists and statisticians:** configure advanced models, inspect diagnostics and validate results.
- **Students and early-career researchers:** learn appropriate analysis workflows and produce reproducible outputs.
- **Interdisciplinary researchers:** work with tabular, temporal, spatial, image-derived, categorical and high-dimensional data.
- **Research groups:** use shared project structures and templates; future collaboration features may extend this use case.

## 2.2 Representative use cases

1. Import a spreadsheet, define variables and create a scientific dataset.
2. Define experimental units, treatments, factors, batches and repeated measurements.
3. Validate that the dataset matches the declared design.
4. Ask the application for suitable statistical approaches or manually choose a method.
5. Execute an analysis in an appropriate statistical runtime.
6. Inspect estimates, uncertainty, diagnostics and warnings.
7. Create a graph linked to the dataset and analysis results.
8. Assemble graphs and scientific images into a multi-panel figure.
9. Generate a report with methods, results, tables and figures.
10. Reopen or transfer the project and verify its integrity and provenance.
11. Extend the application with a third-party graph, method, importer or domain-specific module.

---

# 3. Confirmed product decisions

The following product decisions have been explicitly selected and should be treated as frozen unless the product owner deliberately revises them.

| Area | Confirmed decision |
|---|---|
| Spreadsheet | Flexible spreadsheet with configurable columns and metadata |
| Statistics | Both guided recommendations and manual method selection/configuration |
| Graphing | Integrated individual graph editor plus separate multi-panel publication figure composer |
| Scripting | Python and R scripts hidden by default; optional inspection and export |
| Extensions | Open plugin architecture for third-party extensions |
| Project model | Folder-based working project |
| Portability | Optional ZIP archive export/import for project transfer |
| Audience | General scientific disciplines, not only biology |
| Desktop platforms | macOS and Windows |
| Connectivity | Offline-first core; optional network/cloud capabilities later |
| Primary interaction | GUI-first; coding is optional for ordinary use |

## 3.1 Decisions not yet frozen

The following require evidence from prototypes or additional product review:

- PySide6/Qt versus Tauri for the desktop shell. *(2026-12-11: PySide6/Qt Widgets approved by the product owner, on three conditions: a Windows run, a packaging prototype and a Qt licence review. See ADR-001.)*
- Whether React or Svelte should be used if Tauri is selected.
- Exact Python and R runtime distribution strategy.
- Exact Parquet/Arrow storage and interprocess transfer implementation.
- Final graph renderer choices for every graph family.
- Figure Composer rendering implementation.
- Final statistical method coverage and priority beyond the MVP.
- Plugin package signing, trust and distribution mechanism.
- Cloud synchronization and collaboration model.
- Minimum supported operating-system versions and hardware requirements.

---

# 4. Product scope and release strategy

## 4.1 Release 1 — MVP: PyR stateplot

The MVP must deliver a complete and scientifically validated local workflow:

1. Create, open, save and recover a folder-based project.
2. Import CSV, TSV and Excel data.
3. Edit data in a flexible spreadsheet.
4. Configure variables and measurement metadata.
5. Define a basic experimental or observational design.
6. Represent experimental units, samples, factors, conditions and replicate structure.
7. Validate dataset and design compatibility.
8. Perform a defined core set of statistical analyses.
9. Display estimates, uncertainty, diagnostics and warnings.
10. Create core 2D scientific graphs.
11. Compose a multi-panel figure with graphs, images, labels and basic shapes.
12. Generate scientific reports.
13. Preserve provenance, checksums and environment metadata.
14. Export and reopen a portable project archive.
15. Package and test the application on macOS and Windows.

## 4.2 Release 2 — Advanced scientific platform

Planned capabilities include advanced statistical modelling, repeated-measures and mixed-effects workflows, survival analysis, dose-response extensions, advanced graph families, specialized scientific graphs, spatial visualization, advanced image workflows, 3D visualization and enhanced figure editing.

## 4.3 Release 3 — Extensible research ecosystem

Planned capabilities include a public plugin ecosystem, external integrations, optional cloud backup, project synchronization, collaboration and shared templates.

## 4.4 MVP non-goals

The MVP is not required to deliver:

- All 239 proposed graph types.
- Every method in the statistical catalogue.
- Public plugin marketplace.
- Real-time multi-user collaboration.
- Cloud-hosted analysis execution.
- Full GIS functionality.
- Full microscopy/image-analysis suite.
- Every proprietary instrument format.
- Full 3D scientific visualization.
- AI-generated scientific conclusions.
- A complete vector illustration application.

The architecture should allow future additions without requiring a redesign of the universal data, analysis, graph and figure object models.

---

# 5. Main application modules and navigation

The desktop application should provide a consistent global shell with a toolbar, navigation sidebar, active workspace and status area.

## 5.1 Primary navigation

1. Dashboard.
2. Projects.
3. Data Studio.
4. Experiment Designer.
5. Statistics Studio.
6. Graph Studio.
7. Figure Composer.
8. Spatial Studio (later release or limited initial capability).
9. Reports Studio.
10. Reproducibility Center.
11. Extensions/Plugin Manager.
12. Settings and runtime management.

## 5.2 Global shell requirements

- Resizable and collapsible side panels.
- Multiple open workspace tabs where appropriate.
- Context-sensitive toolbars.
- Light and dark appearance modes.
- Keyboard shortcuts.
- Undo/redo for supported operations.
- Autosave and visible save state.
- Background task manager.
- Clear error and warning notifications.
- Persistent workspace preferences.
- Searchable commands and settings.

## 5.3 Project dashboard

The dashboard should show project identity, recent datasets, analyses, graphs, figures, reports, activity, data-integrity status and quick actions. A project with unresolved missing assets or integrity failures must be visibly distinguished from a valid project.

---

# 6. Universal scientific data model

## 6.1 Core entities

- Project.
- Experiment or study.
- Dataset.
- Dataset version.
- Variable.
- Observation/measurement.
- Sample.
- Experimental unit.
- Assignment unit.
- Sampling unit.
- Observational unit.
- Subject or entity being studied.
- Factor and factor level.
- Condition/treatment.
- Group.
- Measurement event/timepoint.
- Batch/block/site/instrument context.
- Transformation.
- Provenance event.
- Analysis, graph, figure and report.

Not every study uses every entity. The model must allow entities to be optional and relationships to vary by study type.

## 6.2 Observation model

An observation should be representable with fields such as:

- observation_id;
- dataset_id and dataset_version_id;
- variable_id;
- sample_id;
- experimental_unit_id, where applicable;
- subject_id, where applicable;
- condition_id/factor assignments;
- value or typed value reference;
- unit;
- timepoint or measurement event;
- replicate identifiers/levels;
- batch or block;
- observation status;
- source/provenance reference.

The physical storage of observations may differ by dataset type. The logical model must not force every scientific file into a single long-format relational table.

## 6.3 Supported data types

The system should support at least:

- Continuous numerical.
- Integer/count.
- Binary/Boolean.
- Nominal categorical.
- Ordinal.
- Date/time.
- Duration.
- Text.
- Spatial coordinates/geometries.
- Image or binary asset reference.
- Vector/matrix or high-dimensional data references.
- Sequence or domain-specific typed values through extensions.

The system must distinguish storage type from scientific measurement level and variable role.

## 6.4 Missing and censored observations

Missingness must support explicit states including:

- Not measured.
- Measurement failed.
- Below detection limit.
- Above quantification limit or other defined censoring state.
- Not applicable.
- Sample lost.
- Excluded by researcher.
- Unknown reason.

Censoring must not be reduced to ordinary missingness without preserving the censoring limit and direction where relevant.

## 6.5 Measurement uncertainty

Where applicable, metadata should distinguish technical/instrument uncertainty from statistical uncertainty across independent units. Support precision, standard uncertainty, SD of repeated instrument measurements, detection limit, quantification limit and calibration metadata where relevant.

## 6.6 Units

Use a unit-aware model and evaluate UCUM as the standard representation. Preserve original units, support compatible conversion, record conversions and allow custom scientific units such as relative or arbitrary units. Incompatible dimensional conversion must be rejected or explicitly handled by a domain extension.

---

# 7. Experimental design model

## 7.1 Design concepts

The application must represent:

- Assignment unit.
- Experimental unit.
- Sampling unit.
- Observational unit.
- Subject.
- Sample.
- Independent replicate.
- Technical replicate.
- Instrument replicate.
- Repeated measurement.
- Factor and factor level.
- Treatment and control.
- Blocking factor.
- Fixed and random factors where relevant.
- Nested and crossed factors.
- Covariates.
- Batch/site/plate/instrument effects.

The application must not assume that the labels “biological” and “technical” are universal across every discipline. Replicate levels should be user-definable and their scientific roles recorded.

## 7.2 Design types

Support general representations of controlled experiments, factorial designs, paired/matched designs, repeated-measures and longitudinal studies, observational and cross-sectional studies, blocked/nested designs, dose-response studies, time series, surveys, high-throughput studies and computational experiments.

Design types may overlap; a study can be factorial, blocked and repeated-measures simultaneously.

## 7.3 Pseudoreplication safeguards

The application must distinguish independent experimental units from multiple measurements of the same unit. For example, 24 independent cultures measured at five timepoints produce 120 observations but not 120 independent cultures. Technical replicates must not automatically be counted as independent experimental units.

The system should generate design warnings when an analysis treats dependent observations as independent. It must not silently decide the correct statistical model.

---

# 8. Data Studio requirements

## 8.1 Spreadsheet

The spreadsheet must support direct cell editing, range and row/column selection, keyboard navigation, copy/paste, sorting, filtering, searching, freeze panes, column management, formula/derived columns in a later phase, undo/redo for supported operations and virtualized rendering for large datasets.

## 8.2 Column metadata

Each column should support display name, description, data type, measurement level, scientific role, unit, permissible levels, precision/format, detection and quantification limits where relevant, nullability and provenance.

Variable role examples include outcome, predictor, factor, covariate, grouping variable, subject identifier, experimental-unit identifier, time variable, batch variable and general identifier.

## 8.3 Wide and long views

Provide wide and long representations where meaningful, with explicit reshape preview, identifiers, pivot/unpivot controls, duplicate-key detection and a recorded transformation. Do not require every dataset to be physically stored in long form. Matrix, image-derived, omics and instrument datasets may need other representations.

## 8.4 Import workflow

Initial formats: CSV, TSV and Excel. The import wizard should preview data, configure header rows, delimiter, encoding, decimal separator and date formats, set or confirm types, map missing-value markers, map scientific metadata, show validation errors and warnings, preserve originals and record import provenance.

Automatic type inference is advisory. Values such as `001` may represent identifiers and must not be silently converted into numbers.

## 8.5 Data transformations

Support filtering, sorting, reshaping, pivot/unpivot, joins, split/merge columns, derived columns, basic normalization/transformation, deduplication review and dataset combination. Each transformation must record inputs, output, parameters, timestamp and application/software version. Preserve originals and create derived dataset versions rather than destructively overwriting source data.

## 8.6 Data quality

Detect invalid types, inconsistent units, missingness, duplicates, unexpected categories, invalid identifiers, out-of-range values, missing mappings and possible experimental-unit inconsistencies. Warnings should link to affected records.

---

# 9. Statistics Studio requirements

## 9.1 Two analysis workflows

- **Guided:** researcher specifies the objective, variables, design and comparisons; the application recommends methods with explanations and alternatives.
- **Manual:** researcher searches the method catalogue and configures the method directly.

Both workflows must create the same standardized analysis object type.

## 9.2 Recommendation policy

Recommendations must consider the scientific question, design, outcome/predictor types, independent units, pairing, repeated measures, nesting, blocking, censoring, missingness and relevant diagnostics. Do not recommend solely from a normality-test p-value. Recommendations must be explainable, editable and testable through documented rules. AI may assist with explanations but must not be the sole decision-maker for method selection.

## 9.3 Initial statistical catalogue

The full proposed catalogue has 15 modules:

1. Descriptive statistics.
2. Distributions and assumptions.
3. Two-group comparisons.
4. Multiple-group comparisons.
5. Factorial ANOVA and interactions.
6. Repeated measures and mixed effects.
7. Nonparametric methods.
8. Correlation and association.
9. Linear and generalized regression.
10. Nonlinear regression and curve fitting.
11. Survival analysis.
12. Categorical and contingency analysis.
13. Multivariate analysis and dimensionality reduction.
14. Bayesian methods.
15. Power, sample size, meta-analysis and advanced models.

The initial MVP method set should prioritize descriptive statistics, independent and paired t-tests, Welch's t-test, one- and two-way ANOVA, appropriate Tukey/Dunnett comparisons, Mann–Whitney, Wilcoxon signed-rank, Kruskal–Wallis and suitable post-hoc methods, Pearson/Spearman correlation and linear regression. Other methods may enter MVP only if their implementation and validation are complete.

### Specialist capabilities proposed for research and prioritization

The product owner requested broader real-data coverage on 2026-11-15. The following are **research and prioritization candidates**, not approved MVP commitments or implemented features:

- **RNA-seq differential expression (DESeq2-style workflows):** count-matrix import, experimental design and contrasts, dispersion/normalization, batch and replicate structure, multiple-testing correction, effect-size reporting and linked volcano/heatmap graphics. Raw sequence processing is a separate scope decision.
- **Microbiome alpha/beta diversity:** diversity summaries, dissimilarity measures, ordination and appropriate group/time comparisons. Account for compositionality, sampling depth, repeated subjects and dispersion; do not reduce these methods to generic univariate tests.
- **Growth kinetics:** replicate-level time-course quality checks and nonlinear curve models (for example logistic or Gompertz where justified), with fit diagnostics and treatment/time or hierarchical effects. Repeated reads from a well or culture are not independent experimental units.
- **Complex-survey analysis:** design-based estimates and uncertainty using weights, strata, primary sampling units and supported variance estimators. Survey designs are represented in the general design requirements, but a dedicated survey-analysis module is not yet in the 15-module catalogue and requires an explicit methods/scope decision.
- **Longitudinal treatment/control and animal-survival workflows:** use the planned mixed-effects and survival modules with valid repeated-measures, censoring, litter/cohort clustering and experimental-unit handling; avoid separate unadjusted tests at each time point or treating animals within a litter as independent when the design does not support it.
- **Large-data workflows:** assess high-dimensional matrices, sparse data and multi-file studies for import, analysis, graphing and report performance. Define machine-specific scale benchmarks before making performance claims.

Each candidate needs a versioned method contract, a legally usable real-data case with publication-linked reference evidence, and a defined engine/runtime before it can enter a release milestone. The research plan and dataset catalog track candidate cases and evidence gaps; these additions do not change the P0–P8 prototype gates.

## 9.4 Analysis object

An analysis object should identify:

- analysis_id and revision;
- source dataset and exact version;
- selected variables;
- method ID and method version;
- model formula or method-specific configuration;
- experimental design reference;
- exclusion and missing-data policies;
- alpha and confidence level where applicable;
- multiple-comparison procedure;
- effect-size configuration;
- diagnostics requested;
- engine/runtime/package versions;
- execution status and timestamps;
- result and warning references.

Meaningful changes to data, method, model, exclusions or settings create a new analysis revision. Graph styling does not.

## 9.5 Statistical result model

Results must be standardized while allowing method-specific payloads. Where applicable, store:

- sample/experimental-unit counts;
- statistic name/value and degrees of freedom;
- p-value;
- estimates and standard errors;
- confidence or credible intervals;
- effect sizes;
- model coefficients and contrasts;
- adjusted and unadjusted comparisons;
- model-fit measures;
- diagnostics and warnings;
- execution/environment metadata.

Do not force irrelevant fields into every result. P-values are not mandatory for every method; Bayesian and descriptive results must be represented appropriately.

## 9.6 Diagnostics and scientific warnings

Support method-relevant design, distribution, variance, residual, influence, model-structure, convergence, overdispersion, proportional-hazards, autocorrelation and Bayesian diagnostics as appropriate. Diagnostic states should distinguish passed/no issue detected, review, critical, not assessed and not applicable.

Do not automatically remove outliers, change models, impute missing data or make assumptions pass without explicit user-controlled decisions and recorded provenance.

## 9.7 Execution manager

Run long analyses outside the UI thread. Support queued, running, completed, completed-with-warnings, failed and cancelled states; progress where available; cancellation; timeouts; structured errors; logs; runtime capture and safe retry where possible. Execution status and scientific review status must remain distinct.

---

# 10. Graph Studio requirements

## 10.1 Graph object

A graph is a reusable project object, not merely an exported image. It must reference its source dataset/version and optional analysis/revision, graph type, mappings, aggregation, axis configuration, series settings, annotations, style, renderer/version and export settings.

## 10.2 Graph catalogue

The proposed inventory contains 239 graph types across 13 categories. This is a long-term catalogue, not an MVP commitment.

| Prefix | Category | Proposed range/count |
|---|---|---:|
| BG | Basic scientific graphs | 25 |
| DG | Distribution graphs | 20 |
| RG | Regression and correlation | 28 |
| HM | Heatmaps and matrices | 15 |
| OM | Omics and multivariate | 20 |
| SV | Survival and clinical | 15 |
| CP | Categorical and composition | 13 |
| GM | Geographic and spatial maps | 18 |
| NW | Network graphs | 14 |
| TD | 3D graphs | 12 |
| TS | Time series and signal | 14 |
| SP | Specialized scientific/experimental | 30 |
| IM | Image, microscopy and engineering | 15 |
| **Total** |  | **239** |

The detailed graph type definitions and IDs should live in a separate version-controlled graph catalogue. The registry must declare data roles, compatible types, validation rules, configuration schema, renderer and export capabilities.

## 10.3 MVP graph types

Initial graph types should include scatter, line, bar/grouped bar, box, histogram, error-bar, basic regression and basic heatmap. Include raw-data and summarized presentations where appropriate.

## 10.4 Common data mappings

Support X, Y, Z, color, size, shape, group, facet row/column, label, weight, time, event, spatial geometry and matrix value as applicable to the graph type.

Aggregation must be explicit. The renderer must not silently average or otherwise aggregate data to make a graph display.

## 10.5 Axes, styling and export

Support relevant linear/logarithmic/symlog scales, limits, ticks, labels, units, grids, reference lines, aspect ratios and carefully controlled secondary axes. Distinguish transforming data from displaying a transformed axis. Preserve original data values and make potentially misleading configurations visible.

Provide categorical, sequential, diverging, colorblind-aware, grayscale and user-defined palettes; markers, lines, transparency, borders, typography, legends and dimensions.

Support PNG, TIFF, SVG and PDF for the MVP, with output fidelity validated per renderer. Interactive HTML and specialist exports may follow.

## 10.6 Statistical annotations

Annotations may display exact or adjusted p-values, stars, contrast brackets, effect sizes, confidence intervals, n, model estimates and manually entered text. Calculated annotations must reference the analysis revision and specific result/contrast. Manual annotations must be labelled as manual. When a linked analysis changes, notify the user that annotations may be stale; never silently mix old results with new data.

---

## 10.7 Reusable graph templates

Graph templates are editable, parameterized starting points, not screenshots or fixed example results. A template may define a supported graph type, compatible data roles, mappings, scales, style, annotation slots and renderer/export requirements. It must not silently aggregate data, encode fabricated results or change scientific assumptions.

Each curated template should record its identifier and version, intended question/data/design, source or design rationale, known limitations, accessibility and publication-output considerations, and review status. Users must be able to inspect, adapt and save their own variants. Recommendations should explain when another graph type or representation may be more appropriate.

The library should grow from validated workflows and reviewed use cases; the long-term graph catalogue is not a claim that every type or template is already implemented. Advanced template breadth is not part of the P0–P8 prototype acceptance gate.

# 11. Figure Composer requirements

## 11.1 Separation from Graph Studio

Graph Studio edits one graph's data mapping and visual representation. Figure Composer arranges reusable graphs, images, text, shapes, legends and annotations on a publication page. Changing figure placement must not change the source graph's dataset mapping.

## 11.2 Object types

- Graph references.
- Image assets.
- Text blocks.
- Panel labels.
- Lines and arrows.
- Rectangles, circles, ellipses and polygons.
- Legends.
- Scale bars.
- Statistical annotations.
- Groups/panels.

## 11.3 Editing functionality

Support page creation, object insertion, selection, multi-selection, movement, resizing, rotation, grouping, ungrouping, locking, visibility, z-order, alignment, distribution, snapping, guides, undo/redo and configurable physical dimensions.

## 11.4 Image integrity

Preserve original images and metadata. Do not silently discard bit depth or quantitative information. Display derivatives may be created for performance, but originals must remain linked. Track display adjustments, crop/rotation and transformations. Calibrated scale bars require valid physical calibration; otherwise a user-drawn graphical bar must not be represented as calibrated.

## 11.5 Export

MVP output: SVG, PDF, TIFF and PNG. Provide physical dimensions, raster resolution, background/transparency and font handling controls. Validate clipping, missing assets, insufficient raster resolution, uncalibrated scale bars, stale analysis annotations and rasterized elements. Disclose unsupported or rasterized content rather than promising universal vector editability.

## 11.6 Reusable figure templates

Figure templates should provide editable page and panel layouts, spacing/alignment, typography, panel labels, legend placement and output profiles. They must create ordinary figure objects and preserve links to reusable graph/image assets; a template must not flatten the composition into an untraceable image or imply calibration that its source assets do not support.

Curated templates should state their intended use, page dimensions, assumptions, limitations, source or rationale, supported renderers/export formats and review status. Researchers must be able to adapt and save variants. The initial prototype may prove composition with a simple two-panel layout; a broad template library is a later capability, not a P0–P8 exit criterion.

---

# 12. Reports Studio

Reports should be assembled from reusable linked blocks:

- title and project metadata;
- researcher-authored text;
- methods;
- statistical results;
- data tables;
- statistical tables;
- graphs and figures;
- images;
- equations;
- references/citations;
- warning blocks;
- reproducibility information;
- appendices.

The report model should link generated blocks to source project objects. Editing presentation should not modify the source analysis. Automatically generated methods text must reflect saved settings. Generated narrative is a draft for researcher review, not an authoritative scientific interpretation.

Initial export: PDF and DOCX. HTML and other formats can follow. Quarto/R Markdown may be offered as optional integrations, not mandatory dependencies for ordinary GUI reporting.

---

# 13. Reproducibility and provenance

## 13.1 Provenance chain

Original source file → imported dataset → validated dataset → transformation(s) → analysis input version → statistical analysis → result(s) → graph(s) → publication figure(s) → report(s).

The graph may branch and merge; the provenance model must represent multiple analyses and outputs using a shared dataset.

## 13.2 Events to record

Project creation, import, data/metadata edits, transformations, exclusions, analysis execution and revision, graph/figure creation and changes, report generation, plugin execution, project export and integrity checks.

## 13.3 Integrity and environment

Use checksums such as SHA-256 for important files. Record application/schema version, OS, Python/R runtime versions, package versions, plugin versions and random seeds/settings when relevant. A random seed alone does not guarantee bitwise identity across different environments.

## 13.4 Reproducibility levels

- **Traceable:** data, transformations, analyses and outputs are linked.
- **Re-executable:** environment and configuration are recorded sufficiently to rerun the analysis in a compatible environment.
- **Portable:** necessary data, assets, configurations and environment instructions are included in a transfer package.

The application must report missing dependencies or assets rather than claiming full reproducibility when they are absent.

---

# 14. Plugin architecture

## 14.1 Plugin categories

Graph, statistical, data import/export, scientific-domain, spatial, image, reporting, templates, integrations and workflow plugins.

## 14.2 Plugin manifest

Every plugin must declare stable ID, name, publisher, version, licence, compatibility range, capabilities, entry point, dependencies, input/output schemas, settings schema, documentation and permissions.

## 14.3 Security model

Treat third-party code as untrusted by default. Use separate processes by default, versioned APIs, explicit project/dataset read/write permissions, controlled file and network access, dependency validation, execution limits where feasible, cancellation, logging and integrity checks. A separate process is not automatically a complete sandbox; use OS-level controls where supported and accurately disclose protection level.

## 14.4 Plugin lifecycle

Discover → validate manifest → verify package/publisher where applicable → check compatibility → review permissions → resolve dependencies → install → enable → monitor → update/disable/remove.

The core must retain outputs and metadata produced by a plugin even if that plugin is later removed. A public marketplace is not required for MVP, but the core extension boundaries should be designed from the beginning.

---

# 15. Project architecture and storage

## 15.1 Folder-based project

Example structure:

```text
ScientificProject/
├── project.json
├── project.sqlite
├── manifest.json
├── data/
│   ├── raw/
│   ├── imported/
│   ├── processed/
│   ├── derived/
│   ├── external/
│   └── metadata/
├── experiments/
│   └── designs/
├── analyses/
│   ├── configurations/
│   ├── results/
│   ├── diagnostics/
│   └── history/
├── graphs/
│   ├── configurations/
│   └── exported/
├── figures/
│   ├── projects/
│   ├── publication/
│   ├── assets/
│   └── exported/
├── reports/
│   ├── templates/
│   ├── generated/
│   └── exported/
├── scripts/
│   ├── Python/
│   └── R/
├── assets/
├── provenance/
│   ├── events/
│   ├── environments/
│   └── checksums/
├── backups/
├── cache/
└── logs/
```

Directories should be created when needed; small projects should not contain numerous empty folders. Cache content must always be regenerable and must never be the only copy of important scientific data.

## 15.2 Storage responsibilities

| Technology/storage | Responsibility |
|---|---|
| SQLite | Project metadata, entities, relationships, configurations, result metadata and provenance |
| Parquet | Persistent analytical tables and derived tabular data |
| Apache Arrow | In-memory/interprocess tabular exchange where appropriate |
| JSON | Project manifest and structured configurations |
| Original files | Preserved imported data and source assets |
| Filesystem | Images, documents, spectra, exported figures and other large assets |

Do not store every large scientific file as a SQLite BLOB. Do not duplicate complete large datasets for every minor edit without a justified versioning strategy.

## 15.3 Database entity groups

Project: `projects`, `project_settings`.  
Experiment: `experiments`, `experimental_designs`.  
Samples/units: `samples`, `experimental_units`, `conditions`, `unit_conditions`, `groups`, `unit_groups`.  
Variables: `variables`, `units`, `variable_units`, `factor_levels`, `data_dictionary`.  
Datasets: `datasets`, `dataset_columns`, `dataset_files`, `dataset_versions`.  
Provenance: `transformations`, `provenance_events`, `environment_manifests`.  
Analysis: `analyses`, `analysis_revisions`, `analysis_parameters`, `analysis_results`, `analysis_diagnostics`, `execution_records`.  
Graphs/figures: `graphs`, `graph_mappings`, `graph_annotations`, `figures`, `figure_pages`, `figure_panels`, `figure_objects`.  
Reports: `reports`, `report_sections`, `report_sources`, `report_exports`.  
Files/security/extensions: `file_assets`, `file_links`, `project_snapshots`, `plugins`, `plugin_permissions`, `plugin_dependencies`, `plugin_executions`, `security_events`, `export_manifests`.

The exact production schema must define data types, primary/foreign keys, uniqueness rules, constraints, indexes, deletion policies and migration scripts. Use stable UUIDs or another collision-resistant identifier scheme. Preserve analytical history; avoid destructive cascading deletion of scientific records.

## 15.4 Portability

Internal paths should be project-relative. Support managed copies and external references. External references must track path, size/checksum where feasible, last verification and relinking status. Project archive creation must coordinate with SQLite transactions/checkpoints and validate archive contents. Do not follow arbitrary external symlinks into unrelated folders by default.

## 15.5 Archive

ZIP archive is an optional portable snapshot, not the live project. Offer content selection for raw data, assets, scripts, environment manifests and external files where permitted. Exclude caches/temp files by default, generate checksums and manifest, and validate the archive before declaring success.

---

# 16. Provisional technical architecture

## 16.1 Architectural style

Use a **modular monolith with isolated scientific execution processes** for the initial desktop product. Do not begin with distributed microservices. Keep the domain and application layers independent from the desktop framework, R runtime and visualization libraries.

## 16.2 Provisional preferred stack

| Layer | Preferred prototype candidate | Alternative/notes |
|---|---|---|
| Desktop shell | PySide6 / Qt 6 | Tauri + React/Svelte remains a serious comparison candidate. *2026-12-11: PySide6/Qt Widgets approved with conditions (ADR-001)* |
| Core | Python modular monolith | Rust only for measured system/performance needs |
| Dataframes | pandas + Polars adapters | Benchmark; avoid unnecessary full conversions |
| Data interchange | Apache Arrow | Evaluate Arrow IPC between processes |
| Metadata DB | SQLite | Local project DB; not a shared network DB |
| Analytical storage | Parquet | Retain originals and specialist formats |
| Statistics | Isolated R subprocess | Python methods may complement, not silently replace, R methods |
| R package management | Evaluate `renv` | Managed runtime and compatibility validation needed |
| Static 2D graphs | Matplotlib | Renderer-specific output validation |
| Interactive graphs | Plotly | Optional HTML/static export dependencies |
| 3D | Evaluate PyVista/other specialist renderer | Later phase |
| Spatial | GeoPandas/Cartopy or specialist plugins | Later phase |
| Figure composition | Prototype Qt Graphics View | Compare a web vector canvas if Tauri is selected |
| Reporting | Native report object model | Optional Quarto integration |
| Plugins | Separate processes and versioned API | OS sandboxing where available |
| Packaging | Evaluate PySide6 deployment/Nuitka | Platform-specific installer and signing requirements |

## 16.3 Architecture alternatives to prototype

**Candidate A — PySide6 + Python + R:** direct scientific Python integration, Qt widgets and Graphics View, fewer frontend/backend languages, but requires Qt licensing review and interface prototyping.

**Candidate B — Tauri + React/Svelte + Python sidecar + R:** flexible modern web UI and Rust host, but adds TypeScript/Rust/Python boundaries and sidecar packaging complexity.

Electron is a third option but is not the preferred initial candidate unless team expertise or a specific Chromium requirement justifies it.

## 16.4 Architecture decision rule

Do not freeze the stack based only on subjective scoring. Prototype Candidate A and Candidate B using the same end-to-end workflow and compare correctness, performance, memory, UI responsiveness, figure editing, packaging, cross-platform behaviour, security and maintainability. Record the decision in an Architecture Decision Record (ADR).

## 16.5 Internal services

- Project service.
- Dataset service.
- Experiment service.
- Schema/validation service.
- Transformation service.
- Analysis service.
- Python execution service.
- R execution manager.
- Results service.
- Graph service.
- Figure service.
- Export/report service.
- Plugin service.
- Provenance service.
- Security and file-access service.

## 16.6 Communication contract

Use versioned request/response schemas. JSON is suitable for commands and metadata. Use Arrow IPC or Parquet references for larger tabular data, and file references for images/assets. Long-running tasks must be asynchronous and support job IDs, progress where available, cancellation, structured errors and execution records. Do not transfer large data arrays as JSON.

---

# 17. Non-functional requirements

## 17.1 Performance

Proposed targets for prototyping, not guaranteed product specifications:

- Cold application startup under 5 seconds on the agreed reference machine.
- Basic GUI interactions with a target 95th-percentile response below 100 ms, excluding compute tasks.
- Basic graph rendering under 2 seconds for an agreed medium-data benchmark.
- Smooth virtualized navigation for a 100,000-row table.
- Background processing for imports, transformations, analysis and exports.
- Avoid unnecessary complete dataset copies in memory.
- Profile memory, CPU, storage and installer size.

Benchmark dataset sizes should include approximately 1,000 rows, 100,000 rows and 1,000,000 rows, plus high-dimensional, repeated-measures and image-heavy cases.

## 17.2 Reliability

- Transactional metadata updates where appropriate.
- Safe file-write and rename patterns.
- Recovery after interrupted tasks.
- Project integrity verification.
- Backup before database migrations.
- No permanent GUI freeze during long computations.
- Clear error reporting and safe cancellation.

## 17.3 Cross-platform support

Build and test independently on macOS and Windows. Do not assume identical filesystem case sensitivity, path handling, permissions, fonts, WebView behaviour or installer behaviour. Minimum OS versions must be selected during packaging prototypes.

## 17.4 Accessibility and usability

Support keyboard navigation, scalable interface, readable typography, clear selection/focus states, color palettes that do not rely on color alone, accessible labels and adjustable panels. Avoid displaying advanced options by default when they are not needed, but make them discoverable.

## 17.5 Internationalization

Use Unicode-safe data and file handling. Separate UI strings from code. Plan for localized dates, decimals and number formatting while preserving canonical machine-readable formats. Scientific units and decimal separators must not be confused during import/export.

---

# 18. Security and privacy

## 18.1 Offline-first

Project creation, data editing, statistics, graphing, figure composition, local reporting, saving and export must work offline once required runtimes/dependencies are available. Network activity is limited to explicitly enabled updates, package/plugin acquisition, cloud backup and integrations.

## 18.2 Permissions

Control project read/write, dataset read/write, asset access, external file access, network access, execution capabilities and exports. Third-party plugins must request only what they need. A separate process is useful isolation but not a complete sandbox.

## 18.3 Credentials

Do not store API keys, passwords or access tokens in ordinary project metadata or logs. Use supported operating-system credential stores where possible. Do not automatically include credentials in portable archives.

## 18.4 Encryption

Optional encrypted archives may be supported using established authenticated encryption and reviewed cryptographic libraries. Do not implement custom cryptography. Clearly distinguish archive encryption from encryption of the working project folder and explain password-loss implications.

## 18.5 Logs

Log relevant operations and errors without unnecessarily recording sensitive scientific data values or document contents.

---

# 19. Scientific validation and quality assurance

## 19.1 Testing pyramid

1. Unit tests for domain logic, schemas and algorithms.
2. Integration tests for database, files, Python, R and rendering.
3. Scientific validation tests using trusted reference datasets.
4. End-to-end tests for complete user workflows.
5. Performance, security, recovery and cross-platform tests.

## 19.2 Reference statistical datasets

Maintain version-controlled test data and expected outputs for:

- Independent and paired comparisons.
- One-way and factorial ANOVA.
- Repeated measures.
- Linear/nonlinear regression.
- Dose-response.
- Survival.
- Categorical data.
- Mixed-effects models.
- Bayesian models where implemented.
- Multivariate analysis.
- Missing/censored data.
- Unbalanced designs.
- Small sample sizes and edge cases.

Validate against trusted independent implementations or published reference examples, document settings and define method-specific numerical tolerances.

### Real-data validation corpus

Synthetic fixtures remain essential for deterministic unit and integration tests, but do not establish that a workflow is useful or behaves appropriately on real research data. Maintain a separate, legally cleared corpus of real datasets linked to published studies, reports or surveys and their documented analyses. Cover multiple disciplines and designs over time, including survey data and, where applicable, weights, strata, clusters and primary sampling units; do not make biology the default or sole domain.

Before a scientific analysis or graphics feature is marked **Verified**, exercise it on an applicable real-data case and record the evidence. Run PyR alongside the published analysis workflow or a trusted independent implementation when available, using matched data versions, design mappings, methods and settings. Compare against published numerical results or figures only when the source provides enough detail to make that comparison meaningful. Treat discrepancies as review findings—not automatic proof that either implementation is wrong—and record limitations, missing analyses, proposed improvements and the rerun after changes. If no suitable, lawful or sufficiently documented case exists, record the gap and do not claim scientific validation that the evidence cannot support.

Each validation case must record the publication and dataset citations/identifiers, source and version, access and reuse terms, checksum, data dictionary, experimental/sampling-unit mapping, analysis code and exact settings where available, relevant software/runtime versions, source result locations, PyR outputs, comparison and tolerances, review findings, generated report and review status. Reports must preserve provenance and distinguish execution success from scientific review. Do not copy or redistribute source figures or data unless their terms permit it.

Use evidence tiers to prevent overclaiming: (A) data, publication, analysis code/settings and reference outputs permit reproducible comparison; (B) data and published results exist but important settings or code are missing, permitting only qualified comparison; (C) real data and a source are available without a usable published-analysis reference, supporting import/design/graphics evaluation but not numerical reproduction claims. State the tier and its limits for every case.

Keep the real-data corpus separate from routine synthetic tests. Run relevant real-data cases in a documented scientific acceptance/release suite before verification; routine CI may use only cases whose rights, pinned versions and runtime are suitable for that environment. Public availability alone does not grant permission to download, retain, redistribute or bundle data. Do not use confidential or identifiable participant-level data without an explicitly approved lawful basis and safeguards.

## 19.3 Required failure scenarios

- Invalid data types.
- Missing identifiers.
- Duplicate or conflicting records.
- Pseudoreplication.
- Sparse categorical cells.
- Rank-deficient model.
- Separation in logistic regression.
- Model non-convergence.
- Missing package.
- R process termination.
- Interrupted import/export.
- Corrupt/missing asset.
- Database migration failure.
- Incompatible plugin.
- Insufficient memory.

## 19.4 Definition of Ready

A feature is ready for implementation only when its purpose, user story, inputs/outputs, data requirements, dependencies, acceptance criteria and failure states are clear.

## 19.5 Definition of Done

A feature is done only when the user workflow works, inputs are validated, persistence and relationships are correct, errors are handled, relevant synthetic tests pass, and the applicable real-data validation evidence is recorded before scientific functionality is marked Verified. Documentation is updated and no critical regression remains.

Use statuses: Planned, Ready, In Progress, In Review, Blocked, Implemented, Verified and Deprecated. **Verified** is the final status for scientific functionality.

---

# 20. MVP end-to-end acceptance scenario

Use a documented synthetic dataset with three independent groups, six independent experimental units per group, a continuous outcome, explicit experimental-unit IDs and controlled missing-value cases.

The acceptance scenario must:

1. Create a project folder and manifest.
2. Import the synthetic dataset.
3. Define variable metadata.
4. Define the experimental units and three groups.
5. Validate the data against the design.
6. Configure and execute a supported group-comparison analysis.
7. Compare results to documented reference outputs within declared tolerances.
8. Display relevant diagnostics and warnings.
9. Create a distribution graph and group-comparison graph.
10. Link statistical annotations to the correct analysis revision.
11. Compose a multi-panel figure.
12. Generate a report with methods, results and figures.
13. Close and reopen the project.
14. Verify database relationships, checksums and object links.
15. Export a portable archive, extract it and reopen it.
16. Verify that no source files or results were silently lost or altered.

This scenario becomes a permanent end-to-end regression test.

---

# 21. Development milestones

| Milestone | Goal | Exit condition |
|---|---|---|
| M0 | Engineering foundation | Cross-platform prototype starts; CI and tests work |
| M1 | Project management | Project creates, saves, closes and reopens reliably |
| M2 | Universal data model | Core entities and relationships persist correctly |
| M3 | Data Studio | Import, edit, validate, transform and export |
| M4 | Experiment Designer | Design and dataset mappings validate correctly |
| M5 | Statistical engine | Core methods pass reference validation; asynchronous execution works |
| M6 | Graph Studio | Reusable core graphs and analysis-linked annotations work |
| M7 | Figure Composer | Multi-panel figures save, reopen and export correctly |
| M8 | Reports and reproducibility | Traceable reports and manifests are generated |
| M9 | MVP stabilization | macOS/Windows, recovery, security, packaging and regression tests pass |
| M10 | Advanced methods/visualizations | Advanced capabilities delivered and validated individually |
| M11 | Plugin ecosystem | SDK, permission system and isolated runtime verified |
| M12 | Cloud/collaboration | Separate synchronization and collaboration architecture validated |

A milestone is complete only after its exit conditions are demonstrated. A screen with placeholder controls or hardcoded outputs does not satisfy the exit condition.

---

# 22. Initial architecture prototype programme

Build two equivalent vertical slices:

- Candidate A: PySide6 + Python core + isolated R runtime.
- Candidate B: Tauri + React or Svelte + Python sidecar + isolated R runtime.

Both must perform:

1. Create a folder-based project.
2. Initialize SQLite metadata.
3. Import CSV/Excel and persist Parquet.
4. Define an experimental design.
5. Validate the dataset.
6. Execute a one-way ANOVA through R.
7. Store standardized results.
8. Render a Matplotlib graph.
9. Compose a two-panel figure.
10. Export PDF and TIFF.
11. Close and reopen the project.
12. Exercise process failure, missing asset and interrupted import cases.

Compare actual correctness, startup, memory, responsiveness, data transfer, figure editing, export, installer size, packaging complexity, licence obligations and cross-platform reliability. Record results in ADRs before freezing the stack.

## 22.1 Hardware reference

A useful initial development benchmark machine is an Apple Silicon M4 Mac with 16 GB RAM and 256 GB storage. This is a reference test environment, not the product's only target. A representative Windows x86-64 machine must also be tested.

---

# 23. Open decisions and unresolved questions

These are explicit decision gates, not hidden assumptions.

| Decision | Current position | Evidence required |
|---|---|---|
| Desktop framework | PySide6 preferred; Tauri prototype retained. *2026-12-11: PySide6 approved with conditions (ADR-001)* | Equivalent vertical-slice benchmarks (done for macOS in P7; Windows and packaging are conditions of ADR-001) |
| Frontend stack if Tauri | React or Svelte undecided | UI implementation and maintenance comparison |
| Python distribution | Managed/bundled runtime strategy undecided | Installer prototype and dependency audit |
| R distribution | Separate managed runtime preferred | Cross-platform package restore and offline operation |
| R communication | JSON plus Arrow/Parquet references | Data transfer and failure-recovery benchmarks |
| Dataframe strategy | pandas + Polars adapters | Memory/performance and compatibility benchmarks |
| Graph renderers | Matplotlib/Plotly candidates | Static/interactive/export quality tests |
| Figure editor | Qt Graphics View candidate | Object editing, vector export and high-DPI tests |
| Report engine | Native object model; optional Quarto | DOCX/PDF layout and dependency tests |
| Plugin sandbox | Separate process baseline | Platform-specific security review |
| Cloud collaboration | Deferred | Conflict and synchronization design |
| Supported OS versions | Undecided | Packaging and CI compatibility tests |
| Minimum hardware | Undecided | Representative performance testing |

---

# 24. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| MVP scope expansion | Project becomes unmanageable | Enforce MVP non-goals and milestone gates |
| Incorrect statistical implementation | Critical scientific harm | Reference datasets and independent validation |
| Pseudoreplication | Invalid inference | Explicit experimental-unit model and validation |
| Data loss/corruption | Critical trust failure | Transactions, checksums, backups and recovery testing |
| Python/R packaging complexity | Release blocked | Prototype managed runtimes early |
| Large-data memory use | Crashes/performance failure | Virtualization, lazy processing and profiling |
| Export differences | Publication output errors | Renderer-specific regression testing |
| Plugin security | Unauthorized access or code execution | Permissions, process isolation and OS controls |
| Licence conflicts | Distribution/business-model constraints | SBOM and legal licence review |
| Architecture lock-in | Expensive rewrite | Framework-independent domain layer and ADRs |
| External path breakage | Incomplete project | Relative paths, integrity checks and relinking |
| Cloud file conflicts | Inconsistent project state | Separate synchronization architecture; no live SQLite file syncing |

---

# 25. Requirement ID convention

Use these canonical prefixes in the implementation backlog:

| Prefix | Domain |
|---|---|
| PRJ | Project management and portability |
| DAT | Data Studio and dataset management |
| EXP | Experiment Designer and design model |
| ANA | Statistical analysis and execution |
| GRF | Graph Studio |
| FIG | Figure Composer |
| RPT | Reports |
| REP | Reproducibility and provenance |
| PLG | Plugins and extensions |
| SEC | Security and permissions |
| API | Service and communication contracts |
| NFR | Non-functional requirements |
| QA | Testing and scientific validation |
| PKG | Packaging and distribution |

Every requirement must have a unique ID, priority, description, rationale, dependencies, acceptance criteria and verification method. Legacy IDs from earlier drafts should be mapped to these canonical IDs in the backlog rather than retained as parallel competing identifiers.

---

# 26. Guidance for the future Claude development master prompt

The master prompt must use this PRD as the authoritative product baseline, but it must not ask Claude to implement the whole application at once.

The master prompt should instruct Claude to:

1. Read the complete PRD and identify unresolved decisions.
2. Inspect the existing repository before making changes.
3. Confirm the selected prototype architecture and environment.
4. Create or update the repository structure and engineering documentation.
5. Implement only the authorized milestone and its dependencies.
6. Build real working functionality; do not substitute mock buttons, hardcoded data or fabricated scientific results.
7. Define typed interfaces and schema validation.
8. Write tests with the implementation.
9. Run tests and report actual results, including failures.
10. Use reference datasets for statistical validation.
11. Preserve source data and scientific provenance.
12. Avoid unapproved architecture changes.
13. Update ADRs and documentation when a decision changes.
14. Stop at the milestone gate and report verified deliverables, remaining defects and next dependencies.

Each milestone-specific prompt should contain its scope, relevant requirement IDs, allowed dependencies, files/modules expected to change, acceptance tests, failure cases and explicit out-of-scope features.

## 26.1 Prohibited implementation shortcuts

Claude must not:

- Claim a statistical method is implemented when it is only a placeholder.
- Generate fabricated p-values or hardcoded scientific outputs.
- Silently change observations or model assumptions.
- Treat technical measurements as independent replicates by default.
- Store the only copy of important data in a cache.
- place all application functionality in one large module.
- let GUI components directly contain statistical calculations.
- make the graph renderer silently perform its own statistical tests.
- store large scientific datasets as JSON arrays.
- claim a project is reproducible when its source data or dependencies are missing.
- bypass permission controls for plugins.
- mark a feature verified without running its acceptance tests.

---

# 27. Readiness assessment

## 27.1 Product specification readiness

The product vision, core workflows, data model, main modules, project model, statistical principles, graph and figure responsibilities, reporting, provenance, plugin direction, security principles, MVP scope and development milestones are specified at a level sufficient to begin architectural prototyping.

## 27.2 Engineering readiness

The following are **not yet fully finalized** and must be completed during or immediately after the prototype phase:

- Production-grade SQLite schema with all field types, constraints, indexes and migration details.
- Final JSON schemas and versioned API contracts.
- Full graph catalogue schema and individual method specifications.
- Exact statistical method-by-method validation datasets and tolerances.
- Final UI wireframes and interaction specifications.
- Final technology stack and licensing review.
- Final installer and runtime distribution strategy.
- Detailed GitHub issues and dependency graph for each milestone.

## 27.3 Decision

**PRD v1.0 is suitable as the consolidated product baseline and starting point for technical prototyping. It is not yet a complete implementation specification for every feature.** The next step is to produce the prototype repository and compare the two leading desktop architectures. Once the architecture is selected, create the detailed engineering backlog and the Claude master prompt plus milestone-specific prompts.

---

# Appendix A — Suggested first prototype deliverables

1. Architecture decision record template.
2. Repository skeleton with linting, typing and tests.
3. Project manifest and SQLite prototype.
4. CSV/Excel import and Parquet persistence.
5. Basic experimental design model.
6. R subprocess execution and standardized result envelope.
7. Matplotlib graph object and export.
8. Minimal two-panel figure composer.
9. Project save/reopen and integrity test.
10. macOS and Windows build notes.
11. Benchmark results and architecture recommendation.

# Appendix B — Suggested architecture decision record template

```text
ADR ID:
Title:
Status: Proposed / Accepted / Rejected / Superseded
Date:

Context:
Problem or decision that must be resolved.

Decision drivers:
Requirements and constraints that matter.

Options considered:
Option A:
Option B:
Option C:

Decision:
Selected approach and rationale.

Evidence:
Prototype results, benchmarks, documentation and tests.

Consequences:
Benefits, limitations, risks and follow-up work.

Revisit conditions:
What evidence would justify changing this decision?
```

# Appendix C — Core first-workflow reference

The first complete demonstration must be reproducible from a clean project folder and a known synthetic input dataset. Its expected dataset, design configuration, statistical outputs, graph configuration and report should be committed to the test suite or generated deterministically by the test harness. Do not rely on unpublished personal research data for routine CI tests.

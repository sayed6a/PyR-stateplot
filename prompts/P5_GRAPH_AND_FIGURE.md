# Prompt P5 — Graph object, Matplotlib renderer and two-panel figure

<role>Implement prototype milestone P5 as a scientific visualization and desktop graphics engineer.</role>

<read_first>
Read both PRDs, especially graph/figure object models and PRD v1.1 section 14. Inspect the analysis result schema and current graph/figure implementation before changes.
</read_first>

<goal>
Create a renderer-independent graph configuration, render a real graph from the reference dataset using Matplotlib, link an annotation to the saved analysis result and compose a minimal two-panel figure from reusable graph/image objects.
</goal>

<scope>
1. Define and validate a versioned graph specification: graph ID/type, dataset ID/version, mappings, presentation/aggregation, axes, series/style, annotation references and renderer metadata.
2. Implement the required prototype graph type(s) specified by PRD v1.1. Do not implement the full catalogue.
3. Render from the actual stored dataset version; do not hardcode plotted data values.
4. Add analysis-linked annotation by looking up a persisted result ID and exact analysis revision.
5. Ensure the renderer does not calculate its own statistical test.
6. Persist graph configuration and source references; preview files are regenerable cache/output, not the only graph representation.
7. Implement the minimal two-panel figure using reusable graph/image objects, physical or normalized page coordinates, panel labels and stable object IDs.
8. Support the interactions required by PRD v1.1: select, move, resize and save/reopen objects. Add only necessary controls.
9. Export the prototype PDF and raster output through the specified path. If a required format is not supported by a renderer, report and document the limitation rather than silently rasterizing without notice.
10. Record renderer/library versions and export metadata.
</scope>

<scientific_and_visual_rules>
- Do not silently aggregate duplicate X values.
- Record whether raw observations, means, medians, SD, SEM or confidence intervals are displayed.
- Do not treat SD, SEM and confidence intervals as interchangeable.
- Preserve original dataset values; axis scaling is not a data transformation.
- Handle non-positive values on logarithmic scales explicitly.
- A stale analysis revision must trigger a warning before its annotations are presented as current.
- Use a consistent object coordinate system independent of screen DPI and zoom.
</scientific_and_visual_rules>

<verification>
Test graph config validation, correct source dataset/version, rendering from fixture data, annotation-to-result linkage, stale revision detection, graph save/reopen, figure object positioning, export dimensions, PDF/raster opening and regression snapshots or semantic figure checks where suitable.
</verification>

<exit_gate>
P5 passes when a graph renders from saved source data, statistical annotations reference the correct stored result, a two-panel figure saves/reopens and required exports are generated and validated.
</exit_gate>

<final_report>
Report rendered graph types, source links, annotation lineage, export validation, platform limitations and test results. Stop after P5.
</final_report>

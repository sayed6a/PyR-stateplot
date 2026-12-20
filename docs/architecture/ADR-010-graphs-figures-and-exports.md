# ADR-010 — Graphs, figures and exports

- **Status:** Accepted for the prototype; the graphics choices await the owner's scientific review
- **Date:** 2026-12-11
- **Resolves:** audit A-5 (figure-to-graph link), A-10 (graph name and revision), C-1 (export formats)
- **Related:** ADR-002, ADR-006, ADR-009, ADR-012; CLAUDE.md §4.7, §4.8; PRD v1.1 §14

## Decision

### Graphs
1. **A graph specification (version 1) stores no data and no results.** It names the dataset version, the columns, the groups, the analysis (analysis ID, revision, result ID), what is displayed, the axes, the style and the annotations.
2. **The domain decides what is drawn; the renderer only draws it.** `build_drawing()` combines the specification, the stored columns and the stored result. Matplotlib is imported only in `infrastructure/rendering/`, which an architecture test enforces. The renderer calculates no statistics.
3. **Three graph types:** individual values, box plot, and mean with error bars.
   - *Box:* type 7 quartiles; whiskers reach the furthest value within 1.5 interquartile ranges. A group of fewer than 5 values gives a warning.
   - *Error bars:* only with a linked analysis. CI, SD and SEM are separate choices, and the draft legend says which is shown.
   - *Confidence interval of a mean:* calculated in R (Student's t, that group's SD, not adjusted for the number of groups) and stored with the result. Revisions stored before this have none, and the graph asks for the analysis to be run again.
4. **Nothing is left out quietly.** Rows that are not drawn and values outside the axis limits give warnings. Zero or negative values on a logarithmic axis stop the graph.
5. **Annotations** show stored, adjusted p-values above the data area, so they never change the axis. At most six pairs are added automatically.
6. **Colour:** one blue by default. A four-colour Okabe–Ito subset is optional. More than four groups return to one colour, because colours are never repeated. Groups are always named on the axis.

### Staleness
A graph is stale when a newer revision of the same analysis **has a result**; a failed run does not count. Export stops on any warning unless the user accepts it, and accepted warnings are recorded with the export. "Use Revision N" relinks the graph. An unreviewed result is noted but does not stop an export.

### Figures
Positions and sizes are millimetres from the top left of the page, so they do not depend on screen resolution or zoom. The default page is 180 × 95 mm. A figure object refers to a graph or image by foreign key (A-5). Editing a graph updates every figure that shows it.

### Storage (migration 005, schema 5)
- Graphs and figures gain a save counter and an update time; graphs also gain a name, the renderer and the result ID (A-10). Triggers refuse a result from another analysis revision or dataset version.
- **Images** are copied unchanged, checksummed and registered. A missing one stops the project from opening, as for other registered files.
- **Exports** are recorded with checksums but not registered, because they can be made again.

### Exports (C-1)
PDF and PNG as required by PRD v1.1; SVG and TIFF also work. Every file is read back and its type and page size checked; a wrong file is removed and not recorded. A `.json` file beside each export holds its lineage. Nothing is overwritten.

| Format | Content |
|---|---|
| PDF | Vector; text stays text; DejaVu Sans embedded (TrueType) |
| SVG | Vector; text as outlines |
| PNG, TIFF | Pixels at the chosen dpi; TIFF uses LZW |

Placed images stay pixels in every format; the lineage file lists them.

## Evidence (macOS arm64)
- 133 tests in the five P5 test files.
- 17 deliberate faults were put into the code. The tests first missed two, both about the p-value above a bracket, because every p-value in the fixture read "p < 0.001". A test with three different p-values now catches both.
- Real data: `docs/research/real_data_validation/REPORT.md`. Performance: `docs/testing/benchmarks/P5_graph_benchmark_2026-12-11.md`.
- macOS's own image reader opened the PDF, PNG and TIFF at the expected sizes.

## Limitations
- No rotation, undo, grouping, snapping or font choice; no hand-drawn annotations on a graph; no calibrated scale bars.
- Earlier versions of a graph are not browsable. The save counter and the provenance events keep the specifications.
- A mouse press selects the topmost object, so an object's corner can be hidden under another, such as a panel label. The size fields still work.
- An SVG of 100,000 points is about 12 MB.
- TIFF and PNG files carry an alpha channel, although the page is white. Some journals ask for none.
- Qt's own SVG reader warns about the space character, which has an empty outline.

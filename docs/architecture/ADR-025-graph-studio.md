# ADR-025 — Graph Studio (M6)

- **Status:** Slices 1 to 3 accepted and implemented (2026-12-18; macOS only; Windows not run; not scientifically reviewed).
- **Date:** 2026-12-18
- **Related:** ADR-010 (graph model), ADR-012, ADR-020 to ADR-024; PRD v1.0 §10.1, §10.3 to §10.6; Release 1 scope, M6
- **Later addition (Release 2, 2026-12-22):** a tenth graph type, Values over time, linked to a stored description of a repeated-measures design, is decided in ADR-030, slice 3. It follows the rules here: stored numbers only, no hidden aggregation, and refusal rather than a misleading drawing.

## Context

Release 1 needs scatter, line, bar and grouped bar, histogram, error bars, basic regression and basic heatmap graphs, with annotations linked to results. The graph model of ADR-010 has three types, and all of them compare groups: the horizontal axis is a list of names. It cannot hold two numeric axes, so correlation and regression results could not be drawn.

## Decision 1: three slices

| Slice | Content |
|---|---|
| 1 (done) | Scatter plot, line graph, stored regression line with its band, graphs linked to correlation and one-predictor regression |
| 2 (done) | Bar and grouped bar with error bars; graphs of paired, two-way and Kruskal–Wallis results |
| 3 (done) | Histogram, heatmap, tick distances, grid, reference lines, greys and own colours, M6 exit gate |

## Decision 2: the specification gains two numeric axes

- Graph types `scatter` and `line`, with a horizontal scale and limits, an optional **series** column and a **fit** setting (none, line, line with band).
- These graphs are stored as specification **version 2**. Graphs of groups stay version 1, unchanged. The specification is JSON inside the project, so there is no database migration. Earlier builds cannot open a project that holds a version 2 graph.
- The module was split: `graph_model.py` (specification, drawing data, rules), `graph.py` (graphs of groups, checks of the linked result), `graph_xy.py` (scatter and line).

## Decision 3: no hidden aggregation (PRD §10.4)

- Every complete row is one point. Rows left out are counted by reason in a warning. Points that share their exact position are counted in a note, because they look like one.
- **A line graph refuses several values at one position of a series.** Averaging them, or joining them in file order, would be a choice the user did not make. The message names the positions and suggests a series column, such as the subject.
- Lines follow the order of the horizontal axis. **A missing value leaves a gap**; it is never bridged. A value with a gap on both sides is drawn as a point even when points are switched off.
- Zero or negative values stop a logarithmic axis, on either axis. A logarithmic axis changes the display, never the data.

## Decision 4: the line and its band are stored results (CLAUDE.md §4.7)

- For a regression with one predictor, R calculates the fitted mean and its pointwise 1 − α confidence interval (`stats::predict`) at up to 200 positions between the smallest and largest observed value. They are stored with the result. Half of the positions are evenly spaced on a logarithmic scale when the predictor is positive, so the curve is smooth on that axis too.
- Before the result is stored, Python checks the line against the coefficients and the band against the residual standard error and the data. A mismatch fails the run.
- The line covers the observed range only. The legend says that the band concerns the fitted mean and is not a range for new observations.
- A graph never fits a line itself. Without a linked regression there is no line, and a correlation graph has none, because a correlation does not estimate one.
- Regressions stored before this change have no line. The graph asks for the analysis to be run again.
- **Several predictors:** refused. A line through one predictor would ignore the others.

## Decision 5: linked annotations

The heading shows the stored r or ρ (with the interval for r), or the slope with its interval, p, R² and n. A graph is refused if its columns, dataset version, result or number of units differ from those of the analysis. Staleness works as in ADR-010.

## Decision 6: telling series apart

- Two to four series differ by symbol as well as by the optional colours; in one colour, joined lines also differ by dashes. A key stands above the data area.
- More than four are not told apart. A scatter plot warns about it. A line graph only notes it, because each line is still visibly one series.
- With a fitted line, a note says that it uses all units together and is not fitted to each series.

## Slice 2

### Decision 7: each result offers only graphs that show what it compared

| Analysis | Linked graphs |
|---|---|
| One-way ANOVA, independent two-group comparison | Individual values, box plot, means with error bars, bars |
| Two-way ANOVA | Means with error bars (an interaction graph) or grouped bars, always with both factors |
| Paired t-test, Wilcoxon signed-rank | Paired values: one line for each pair |
| Kruskal–Wallis | Individual values or box plot |
| Correlation, regression with one predictor | Scatter plot |
| Descriptive statistics | None: the linked graphs annotate a test |

- One function, `linked_types` in `domain/graph_sources.py`, holds this table. The service, the check of a stored graph and the window all use it. A refusal says why and names the suitable types.
- Group graphs are now refused when the number of values in a group differs from the number that the linked result used.
- After a Mann–Whitney test, means can still be drawn, with a note that the test compares ranks.

### Decision 8: bars

- A bar shows a stored mean and starts at zero, because its length is read as its value. A logarithmic axis and limits that leave out zero are refused, not corrected.
- Every value is drawn over the bars by default (weissgerber-2015). Hiding them gives a note.
- Bars and means always come from a stored analysis, so that n counts experimental units.

### Decision 9: two factors

- One factor stands along the axis. The levels of the other stand side by side and are named, with the factor, in a key. **Swap Factors** turns the graph round.
- At most four levels stand side by side. The factor with more levels is put along the axis. If both have more than four, the graph is refused.
- In the interaction graph, lines join the means of one level. The legend says that they show the interaction and not a trend.
- The heading gives the three stored F tests. There are no pairwise p-values, because the two-way analysis calculates none (ADR-021).
- The second factor differs by symbol (means) or, in one colour, by hatching (bars), so colour is never the only cue.

### Decision 10: paired values

- Each complete pair is one line between its two values. Means and error bars of the two conditions are refused, because they show the spread between units, which a paired analysis removes.
- The heading gives the stored mean difference (or pseudomedian) with its interval, the test and the number of pairs. The conditions keep the order of the analysis, which gives the direction of the difference.
- Incomplete pairs are counted in a warning that names the first three. A pair with two values under one condition is refused; values are never averaged.
- The graph can also be drawn from a dataset, with a column that identifies the pair.

### Storage

Bars, paired values and graphs with a second factor are stored as specification version 2, which gains the levels of the second factor. Version 1 graphs are unchanged. There is no database migration.

## Slice 3

### Decision 11: histogram

- It counts the values of one numeric column. It has no groups, means or linked result, and the legend says that dataset rows are not necessarily independent.
- **Bins:** a value on the edge of two bins is counted in the higher one, without an exception for the last bin. Counting uses the decimal numbers as they are written, so 0.3 falls in the bin that starts at 0.3.
- **Automatic width:** the Freedman–Diaconis rule, at the nearest of 1, 2, 2.5 and 5 times a power of ten that holds whole recording steps. Nearest means the smallest ratio. Sturges' number of bins is used when the quartiles are equal. The legend states the width, the start and the rule, or that the width was set.
- The width was first always rounded up, which gave penguin bill length 5 mm where the rule gives 2.65 mm. The owner chose the nearest width on 2026-12-18, so it now gets 2.5 mm. The user can set the width and the start of the first bin.
- **Nothing is left out silently.** A first bin that starts above some values is refused. Bins outside the axis limits give a warning.
- The axis of counts starts at zero, as for bars. Logarithmic axes are refused: bins of equal width would look unequal.
- A note appears below 20 values, and when bins of the chosen width hold different numbers of possible values.

### Decision 12: heatmap

- One column gives the columns, one the rows and one the colour. **Each cell shows one dataset value. Several values in a cell are refused, never averaged**, and the message names the cells.
- Cells without a value are marked with a cross and counted in a note.
- The order is the declared order of levels, else numeric order, else first appearance. Rows are not clustered or reordered. At most 100 rows and 100 columns.
- **Colour scales:** Cividis (default), Viridis, greys, and purple–orange around a centre. The last reaches equally far on both sides of its centre, so equal distances look equally strong.
- Values beyond colour limits set by the user keep the end colour. This gives a warning, an arrow on the colour bar and a sentence in the legend.
- Colour is read less exactly than position (cleveland-mcgill-1984). The dialog says so, and the values can be printed in the cells.
- If names overlap or printed numbers do not fit, drawing stops with advice. Text is never dropped or shrunk.

### Decision 13: axis and colour options

- **Distance between ticks** (linear axes, at most 50 ticks), **grid lines**, and one **reference line** for each numeric axis.
- A reference line is dashed, and the legend says that it was entered by hand and not calculated from the data (PRD §10.6). If the axis limits hide it, a warning says so.
- **Greys** differ also by dashes or hatching. **Own colours:** one to four. The same colour twice is refused, too few colours stop the graph, and a contrast below 3:1 on white gives a warning.

### Storage

Histograms, heatmaps and graphs that use a new option are stored as specification version 3. All other graphs keep versions 1 and 2, unchanged. There is no database migration. Earlier builds cannot open a project that holds a version 3 graph.

### M6 exit gate: "Graph exports checked; annotations linked to revisions"

`tests/integration/test_m6_exit_gate.py` does the following:

- It saves and exports every linked graph type, with each suitable analysis family except one-way ANOVA, as PDF, PNG, SVG and TIFF. One-way ANOVA is covered by `test_graphics.py`.
- It checks that the printed result is the stored one and that every annotation names the same revision as the graph.
- It runs each analysis again. The graph must then be marked as out of date, and its export must stop until the user accepts that or moves the graph to the new revision. Moving it relinks every annotation.
- It exports graphs drawn from a dataset alone and together on a figure page.

The analyses in this test use stored R responses; the tests with real R are separate.

## Alternatives not chosen

- **Histogram of proportions or densities, or overlaid groups:** later. Counts are the least ambiguous.
- **Averaging several values in a heatmap cell:** hidden aggregation.
- **A rainbow scale, or clustering of rows:** the first distorts differences; the second is an analysis and needs a stored result.
- **Leaving out names that do not fit:** the reader could not tell which rows are meant.

- **Calculating the band in the renderer or in Python:** breaks the rule that graphs show stored results.
- **Joining repeated values by their mean:** hidden aggregation. Means with error bars over a numeric axis need a stored analysis.
- **Correcting a cut axis under bars automatically:** the user would not learn why the limits changed.
- **Means of the two conditions beside the pairs:** invites the unpaired reading that the analysis avoided.
- **A graph of the paired differences alone:** useful, and a candidate for later; it hides the size of the values themselves.
- **A prediction band:** often confused with a confidence band. It can be added later as a separate, named choice.

## Evidence

- Method: refits with the origin moved to each position (an independent route to the same interval), on real R.
- Real data: 22 of 22 checks agree for slice 1 (`docs/research/real_data_validation/xy_graphs.json`), 26 of 26 for slice 2 (`group_graphs.json`) and 37 of 37 for slice 3 (`histogram_heatmap.json`); see REPORT.md.
- Speed: `docs/testing/benchmarks/P5_graph_benchmark_2026-12-18.md`.
- Test counts and planted faults: `docs/testing/README.md`, 2026-12-18.

## Limitations

- Pairs with more than two conditions, and graphs of two factors without a linked result, are not available.
- With several hundred values in a group, the points cover most of a bar and its error bar. Show the bars without points, or use a box plot.
- Dates cannot be used on the horizontal axis yet; only numeric columns.
- The fitted line lies under the points, so it never hides an observation. Among very many points it is partly covered.
- No point transparency, size mapping, facets, smoothing, secondary axes, symmetric-log axes, logarithmic colour scale or free-text annotations.
- A heatmap of a stored result, such as a correlation matrix, is not available, because no such analysis exists yet. A table with one column for each sample must be reshaped first (Data › Transform).
- The key lists series in the order in which they first appear in the data. It cannot be reordered.
- No catalogued source covers the choice between a confidence and a prediction band, or the limit of four series, and none was found yet for bars starting at zero. They are for the scientific review.
- The Freedman–Diaconis rule, its rounding, the note below 20 values and the choice of colour scales have no reviewed source. `crameri-2020-colour` is in the catalogue, but only its metadata was checked, so it is not cited as support.
- The JSONL backend (ADR-014) does not offer the new types; the Tauri spike is kept only as evidence.

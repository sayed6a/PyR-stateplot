# ADR-026 — Figure Composer (M7)

- **Status:** Accepted and implemented (2026-12-18; macOS only; Windows not run; not reviewed by the owner).
- **Date:** 2026-12-18
- **Related:** ADR-010 (figures), ADR-025 (graphs); PRD v1.0 §11, PRD v1.1 §18; Release 1 scope, M7

## Context

Release 1 needs shapes, multi-select, align and distribute, z-order, lock, group, undo/redo and page sizes in the figure editor. Export in four formats exists since P5. Rotation, snapping and guides, calibrated scale bars and image adjustments are "Later" in the approved scope.

## Decision 1: shapes are ordinary figure objects

- Line, arrow, rectangle and ellipse have a position and size in millimetres, a line width and a line colour. Rectangles and ellipses can be filled. They are exported as vector shapes in PDF and SVG.
- The outline of a rectangle or ellipse lies inside its size. An arrow ends exactly at its point. A line is stored as its rectangle plus its direction, and a horizontal or vertical line stays exactly straight.
- The editor shows shapes drawn by the same renderer as the export, so there is one implementation.
- **New shapes are not filled**, so they hide nothing. A filled shape that covers part of a graph or image gives a warning that must be accepted before export.
- A line or rectangle on an image gives a note that it is not a calibrated scale bar (PRD §11.4). The note is stored with the export.

## Decision 2: arranging

The rules are pure functions in `domain/figure_layout.py`.

- **Align:** two or more objects line up with the outer edge of the selection. One object lines up with the page. If a chosen object is locked, the others line up with it.
- **Distribute:** equal gaps between three or more objects; the first and last stay in place.
- **Order:** to the front, forward, backward, to the back.
- **Group:** a group is selected, moved, aligned, ordered, locked and deleted as one. Groups do not nest; grouping two groups merges them.
- **Lock:** a locked object can be selected, but not moved, resized, edited, reordered or deleted. A group is locked as a whole.

## Decision 3: undo and redo

- Each step holds the page and all objects before and after. One mechanism therefore covers every kind of change, and undo restores the exact earlier state.
- A drag is one step. Repeated arrow-key moves of the same objects become one step. A command that changes nothing makes no step.
- Undo reaches back beyond the last save, and is cleared when another figure is opened. The figure's name is not part of it.
- **Undo, redo and the other shortcuts act only on the view in front.** Before this change, Undo in the Figure view could undo unsaved edits of the data table (read from the code, not reproduced).

## Decision 4: page sizes

A3, A4, A5 and US Letter can be chosen, and **Turn** swaps width and height. Other sizes are typed. Column widths of journals are not offered, because no source for them has been checked.

## Storage

- No database migration. Figures that use a new feature are stored as figure version 2; all others stay version 1, unchanged. Earlier builds cannot open a project that holds a version 2 figure.
- A stored object with a setting that this build does not know is refused, so a later build's settings are never lost by saving.

## Alternatives not chosen

- **Drawing shapes with Qt in the editor:** faster, but a second implementation that could differ from the export.
- **One undo class for each kind of change:** less memory, more ways to be wrong. A figure has tens of objects.
- **Correcting covered data automatically:** covering can be intended, for example to blank out a part.

## Exit gate: "§18 figure benchmark on both platforms"

- **macOS: met.** 20 objects including 4 graphs or images, target under 100 ms a frame at p95: 3.2 ms when one object is dragged, 16.2 ms when all 20 are. Single run on battery with Low Power Mode on, painted offscreen. Record: `docs/testing/benchmarks/M7_figure_benchmark_2026-12-18.md`.
- **Windows: not run.** The gate is therefore only half met, and M7 stays open until it has.

## Limitations

- A group cannot be resized as a whole; ungroup it first. Position, size and look can be edited for one object at a time.
- The warning about covered data compares rectangles, so an ellipse can be reported when only its corner overlaps. It does not cover images or graphs that overlap each other.
- Drawing a frame around objects needs a mouse. Since M9, objects can be selected one after another with the keyboard (ADR-028).
- No rotation, polygons, snapping, guides, copy and paste of objects, visibility switch or scale bars.

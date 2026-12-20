# ADR-027 — Reports made of linked blocks, exported as PDF (M8)

- **Status:** Accepted and implemented (2026-12-19; macOS only; Windows not run; not reviewed by the owner).
- **Date:** 2026-12-19
- **Related:** ADR-010 (graphs and exports), ADR-012 (draft manuscript text), ADR-013 (archives), ADR-026 (figures); PRD v1.0 §12 and §20; Release 1 scope, M8

## Context

Release 1 needs "a report made of linked blocks (text, methods, results tables, graphs, figures, reproducibility), exported as PDF; generated text marked as a draft". PRD v1.0 §12 adds that editing a report must not change the analysis, that generated methods text must reflect the saved settings, and that generated text is a draft for the researcher and not an authoritative interpretation.

## Decision 1: a block holds a link, never a number

- A report has a title, authors, a page size (A4 or US Letter) and blocks in order: heading, text, methods, results, tables, graph, figure, reproducibility.
- Methods, results and tables blocks name the exact stored result: analysis, revision and result identifier. Graph and figure blocks name the saved graph or figure and show its current saved state. Every export records the revision of each.
- Text, tables and pictures are read from the stored objects each time the report is shown or exported. Nothing is calculated again.
- When an analysis has a newer revision, the report keeps showing the linked one and says so. **Use Revision N** changes one block; **Use Newest Results** changes all.

## Decision 2: drafts stay recognisable as drafts

- Methods, results and legends start as generated drafts. The printed report says "DRAFT, generated from …, revision N · not scientifically reviewed" above methods and results, and "[draft legend]" after a legend.
- Once edited, the text belongs to the author and the line reads "Edited by the author from a generated draft". The report stores a fingerprint (SHA-256) of the draft that was edited. If the draft changes, for example after switching to a new revision, the report warns that numbers in the edited text may be out of date. The author then keeps the text or returns to the draft.
- An unedited methods draft is followed by the list "To complete before submission": what only the author can know.
- The status comes from the stored review status of the analysis, which is separate from a successful run. A rejected result gives a warning.

## Decision 3: warnings are accepted knowingly and printed

- A report with warnings is exported only after they are accepted. They are listed in the description file and, if the report has a reproducibility block, under "Points to check in this report".
- Warnings: an older revision is shown; a rejected result; edited text from an earlier draft; a chosen table that the result does not have; characters that the font cannot print, also in file names; an empty block; and every warning of the linked graphs and figures.
- These stop an export: no blocks, no title, a broken link, and a figure with objects outside its page. In a figure file such objects are cut off; in a report they would cover the text.

## Decision 4: the reproducibility block is complete

It lists every dataset version used, the versions it was made from with the recorded reason, the original file, checksums, each analysis with its result identifier, R and package versions, graph and figure revisions, and the program version. A graph inside a figure counts as a source too. The same facts are in the JSON file beside the PDF.

## Decision 5: PDF through Matplotlib

- Pages are laid out by our own small module (`rendering/report_layout.py`) and drawn by the renderer that draws graphs and figures. Text stays text and graphs stay vector shapes.
- **A graph or figure is printed at its own size**, so its text keeps the size that was chosen. It may use the side margins up to 5 mm from the edge. One that is still too wide or too high is refused with advice; it is never scaled silently.
- Headings stay with what follows, a picture stays with the start of its caption, and a table continued on another page repeats its column names.
- The file holds no creation time, so the same pages give an identical file. After writing, the page count and page size are checked. A failed or cancelled export leaves no files.
- The preview in the window shows the same pages as the PDF.

## Storage

- Migration 009 adds `reports`, `report_blocks` and `report_exports`. It changes nothing that exists. Foreign keys and triggers refuse a block without its source, or with a result of another revision. Export records cannot be changed or deleted.
- Each save is recorded as an event with the complete specification, so earlier versions of a report are not lost.
- Files are in `reports/exports/`. Archives include them with the other exports.

## The format decision asked for in M8

**Release 1 exports PDF only.** PRD v1.0 §12 names PDF and DOCX as the initial formats; the approved Release 1 scope moves DOCX to "Later". This ADR follows the approved scope. DOCX would let co-authors edit the text in a word processor. It needs either a new dependency, whose licence and compatibility have to be checked first, or a writer of our own. **Owner decision, 2026-12-19: DOCX is left for a later release.** The report model does not depend on PDF: the parts given to the renderer (text, tables, pictures) could be given to another writer.

## Alternatives not chosen

- **ReportLab, WeasyPrint or Quarto:** better typesetting, but each is a new dependency to check and package, and graphs would pass through a second format.
- **Qt's own PDF printing:** no new dependency, but the report would depend on the window toolkit, and its text would be set differently from the graphs.
- **Copying numbers into the report:** simpler, but they could silently differ from the analysis.
- **Linking graphs to a fixed revision:** saved graphs keep only their current state, so an older one could not be drawn. The export records which revision was shown.

## Exit gate: "The §20 report step passes"

**Met on macOS.** `tests/integration/test_acceptance_scenario.py` runs all 16 steps of PRD v1.0 §20 with real R, through the services the application uses, and reads the report's text back from the PDF. It also covers the two missing-value cases: the analysis is refused, and the unit is left out only by a recorded step with a reason. The window itself is tested separately (`tests/ui/test_report_view.py`). **Windows: not run.**

## Limitations

- The PDF has no tags for screen readers, no bookmarks and no links.
- No hyphenation, columns, footnotes, equations or reference list. Citations are typed by hand.
- The font is DejaVu Sans. Scripts it lacks, such as Chinese or Japanese, give a warning and print as boxes. Scripts that need joined letters or right-to-left order have not been tested.
- Generated text is in English only.
- A report's page size is A4 or US Letter, upright. A wider figure has to be made narrower.
- The methods draft uses the unit type of the design. If that was left at its default, the sentence reads "The experimental unit was the experimental unit" and should be edited.

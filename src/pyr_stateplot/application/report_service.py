"""Report use cases: assemble linked blocks, preview the pages and export a PDF (M8).

Every number in a report is read from a stored result, a stored dataset version or a saved
graph; nothing is recalculated. Text written by the software is a draft and is printed as
such, with the result and revision it comes from.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pyr_stateplot import APP_DISPLAY_NAME, __version__
from pyr_stateplot.application.analysis_service import AnalysisService
from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.figure_service import FigureService
from pyr_stateplot.application.graph_service import GraphService, ResolvedGraph
from pyr_stateplot.application.graphics_support import (
    accepted_warnings,
    check_open,
    new_files,
    raise_for_errors,
    write_description,
)
from pyr_stateplot.application.ports import (
    CancelCheck,
    PicturePart,
    ProgressCallback,
    ReportPage,
    ReportPart,
    ReportRenderer,
    ReportStore,
    ReportStoreFactory,
    TablePart,
    TextPart,
    TextStyle,
)
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.analysis import DIAGNOSTICS_NOTE, AnalysisRun, ReviewStatus
from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.errors import ExportFailedError, InvalidGraphicError, ProjectError
from pyr_stateplot.domain.graph_model import AnalysisReference
from pyr_stateplot.domain.graphics import (
    GraphicIssue,
    graphic_error,
    graphic_warning,
)
from pyr_stateplot.domain.operation_plans import describe, measures_text, summary_text
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.report import (
    ANALYSIS_KINDS,
    BLOCK_LABELS,
    BlockKind,
    ReportBlock,
    ReportExport,
    ReportInfo,
    ReportSpec,
    content_issues,
    edited_draft_issue,
    fingerprint,
    replace_block,
    starting_report,
    validate_report,
)
from pyr_stateplot.domain.reporting import ManuscriptText
from pyr_stateplot.domain.result_tables import result_tables
from pyr_stateplot.domain.transformation import TransformationKind
from pyr_stateplot.shared.ids import new_id

PREVIEW_DPI = 96


@dataclass(frozen=True)
class ResolvedBlock:
    """What one block shows now, for the editor beside the page."""

    source: str = ""  # what it is linked to, in words
    draft: str = ""  # the software's text, whether or not it is used
    to_complete: tuple[str, ...] = ()  # what only the author can know
    tables: tuple[tuple[str, str], ...] = ()  # key and title of every available table
    newest_revision: int | None = None  # set when it is newer than the linked one


@dataclass(frozen=True)
class ResolvedReport:
    parts: tuple[ReportPart, ...]
    blocks: dict[str, ResolvedBlock]
    issues: tuple[GraphicIssue, ...]
    lineage: dict[str, Any]


@dataclass(frozen=True)
class ReportPreview:
    resolved: ResolvedReport
    pages: tuple[tuple[ReportPage, bytes], ...]  # each page with its picture
    issues: tuple[GraphicIssue, ...]


@dataclass(frozen=True)
class ReportChoices:
    """What a linked block can show: identifiers with names."""

    analyses: tuple[tuple[str, int, str], ...]  # newest revision with a result
    graphs: tuple[tuple[str, str], ...]
    figures: tuple[tuple[str, str], ...]


@dataclass
class _Sources:
    """Everything the blocks refer to, each read once and listed once."""

    session: ProjectSession
    latest: dict[str, int] = field(default_factory=dict)
    runs: dict[str, AnalysisRun] = field(default_factory=dict)  # by result identifier
    drafts: dict[str, ManuscriptText] = field(default_factory=dict)
    versions: dict[str, DatasetVersionInfo] = field(default_factory=dict)
    origins: dict[str, str] = field(default_factory=dict)  # how a version was made
    graphs: dict[str, dict[str, Any]] = field(default_factory=dict)
    figures: dict[str, dict[str, Any]] = field(default_factory=dict)
    images: dict[str, dict[str, Any]] = field(default_factory=dict)
    issues: list[GraphicIssue] = field(default_factory=list)
    tables: int = 0
    pictures: int = 0


class ReportService:
    def __init__(
        self,
        store: ReportStoreFactory,
        graphs: GraphService,
        figures: FigureService,
        analyses: AnalysisService,
        datasets: DatasetService,
        renderer: ReportRenderer,
    ) -> None:
        self._store_factory = store
        self._graphs = graphs
        self._figures = figures
        self._analyses = analyses
        self._datasets = datasets
        self._renderer = renderer

    def store(self, session: ProjectSession) -> ReportStore:
        check_open(session)
        return self._store_factory(session.root)

    # ------------------------------------------------------------------- start
    def spec_from_analysis(
        self, session: ProjectSession, analysis_id: str, revision: int
    ) -> ReportSpec:
        """Methods, results, the saved graphs and figures of one stored result, and its origin.

        A graph that is already a panel of one of the figures is not shown twice.
        """
        check_open(session)
        run = self._analyses.get_run(session, analysis_id, revision)
        reference = self._reference(run)
        graphs = {g.graph_id for g in self._graphs.list(session) if g.spec.analysis == reference}
        figures = [f for f in self._figures.list(session) if graphs & set(f.graph_ids())]
        shown = {g for f in figures for g in f.graph_ids()}
        alone = [g.graph_id for g in self._graphs.list(session) if g.graph_id in graphs - shown]
        return starting_report(run.name, reference, alone, [f.figure_id for f in figures], new_id)

    @staticmethod
    def empty_spec(title: str) -> ReportSpec:
        return ReportSpec(title, blocks=(ReportBlock(new_id(), BlockKind.TEXT),))

    @staticmethod
    def _reference(run: AnalysisRun) -> AnalysisReference:
        if run.result is None or run.result_id is None:
            raise InvalidGraphicError(
                f"Revision {run.revision} of {run.name} has no result to report",
                user_action="Choose a completed revision.",
            )
        return AnalysisReference(run.analysis_id, run.revision, run.result_id)

    def choices(self, session: ProjectSession) -> ReportChoices:
        newest = self._newest(session)
        return ReportChoices(
            tuple(
                (run.analysis_id, run.revision, run.name)
                for run in self._analyses.list_runs(session)
                if newest.get(run.analysis_id) == run.revision
            ),
            tuple((g.graph_id, g.name) for g in self._graphs.list(session)),
            tuple((f.figure_id, f.name) for f in self._figures.list(session)),
        )

    def analysis_block(
        self, session: ProjectSession, kind: BlockKind, analysis_id: str, revision: int
    ) -> ReportBlock:
        run = self._analyses.get_run(session, analysis_id, revision)
        return ReportBlock(new_id(), kind, analysis=self._reference(run))

    def use_newest(
        self, session: ProjectSession, spec: ReportSpec, block_id: str | None = None
    ) -> ReportSpec:
        """Link one block, or every block, to the newest result of its analysis.

        Text that the author edited stays as it is, and is then reported as out of date.
        """
        newest = self._newest(session)
        for block in spec.blocks:
            if block.analysis is None or block_id not in (None, block.block_id):
                continue
            analysis_id = block.analysis.analysis_id
            run = self._analyses.get_run(session, analysis_id, newest[analysis_id])
            spec = replace_block(spec, dataclasses.replace(block, analysis=self._reference(run)))
        return spec

    def _newest(self, session: ProjectSession) -> dict[str, int]:
        """The newest revision of each analysis that has a result."""
        newest: dict[str, int] = {}
        for run in self._analyses.list_runs(session):
            if run.result is not None:
                newest[run.analysis_id] = max(run.revision, newest.get(run.analysis_id, 0))
        return newest

    # ------------------------------------------------------------------- store
    def save(
        self, session: ProjectSession, name: str, spec: ReportSpec, report_id: str | None = None
    ) -> ReportInfo:
        raise_for_errors("report cannot be saved", validate_report(spec))
        for block in spec.blocks:  # a clear message instead of a database constraint error
            if block.analysis is not None:
                link = block.analysis
                run = self._analyses.get_run(session, link.analysis_id, link.revision)
                if run.result_id != link.result_id:
                    raise InvalidGraphicError("A block is linked to a result of another revision")
            elif block.graph_id is not None:
                self._graphs.get(session, block.graph_id)
            elif block.figure_id is not None:
                self._figures.get(session, block.figure_id)
        return self.store(session).save_report(name, spec, report_id)

    def get(self, session: ProjectSession, report_id: str) -> ReportInfo:
        return self.store(session).get_report(report_id)

    def list(self, session: ProjectSession) -> list[ReportInfo]:
        return self.store(session).list_reports()

    def list_exports(self, session: ProjectSession) -> Sequence[ReportExport]:
        return self.store(session).list_exports()

    # ----------------------------------------------------------------- resolve
    def resolve(self, session: ProjectSession, spec: ReportSpec) -> ResolvedReport:
        """The parts of the report as they are now, read from the stored objects."""
        check_open(session)
        sources = _Sources(session, latest=self._newest(session))
        sources.issues += validate_report(spec) + content_issues(spec)
        parts: list[ReportPart] = [
            TextPart(spec.title.strip() or "Untitled report", TextStyle.TITLE),
        ]
        if spec.authors.strip():
            parts.append(TextPart(spec.authors.strip(), TextStyle.AUTHORS))
        parts.append(TextPart(self._project_line(session), TextStyle.NOTE))
        blocks: dict[str, ResolvedBlock] = {}
        at_end: list[tuple[int, str]] = []
        for block in spec.blocks:
            if block.kind is BlockKind.REPRODUCIBILITY:
                at_end.append((len(parts), block.block_id))  # every source must be known first
                continue
            try:
                blocks[block.block_id], made = self._block(sources, block)
                parts += made
            except ProjectError as exc:
                label = BLOCK_LABELS[block.kind]
                sources.issues.append(graphic_error(exc.code, f"{label}: {exc}", exc.user_action))
                blocks[block.block_id] = ResolvedBlock(source=str(exc))
        origin = self._reproducibility(sources) if at_end else []  # names of files as well
        self._check_characters(sources, [*parts, *origin])
        for at, block_id in reversed(at_end):
            parts[at:at] = self._reproducibility(sources)
            blocks[block_id] = ResolvedBlock(source="Everything this report is linked to")
        return ResolvedReport(tuple(parts), blocks, tuple(sources.issues), self._lineage(sources))

    def _project_line(self, session: ProjectSession) -> str:
        today = self.store(session).timestamp()[:10]
        return f"Project: {session.identity.name} · Report made {today} (UTC)"

    def _check_characters(self, sources: _Sources, parts: Sequence[ReportPart]) -> None:
        texts: list[str] = []
        for part in parts:
            if isinstance(part, TextPart):
                texts.append(part.text)
            elif isinstance(part, TablePart):
                texts += [part.title, *part.headers, *(c for row in part.rows for c in row)]
            else:
                texts.append(part.caption)
        missing = self._renderer.unprintable("".join(texts))
        if missing:
            sources.issues.append(
                graphic_warning(
                    "unprintable_text",
                    f"The report font cannot print: {' '.join(missing[:20])}"
                    + (" …" if len(missing) > 20 else ""),
                    "Write these characters in another way; they would print as empty boxes.",
                )
            )

    def _block(
        self, sources: _Sources, block: ReportBlock
    ) -> tuple[ResolvedBlock, list[ReportPart]]:
        if block.kind is BlockKind.HEADING:
            text = " ".join(block.text.split())
            return ResolvedBlock(), [TextPart(text, TextStyle.HEADING)] if text else []
        if block.kind is BlockKind.TEXT:
            text = block.text.strip()
            return ResolvedBlock(), [TextPart(text)] if text else []
        if block.kind in ANALYSIS_KINDS:
            return self._analysis_block(sources, block)
        return self._picture_block(sources, block)

    # ------------------------------------------------------- results in words, tables
    def _run(self, sources: _Sources, link: AnalysisReference) -> AnalysisRun:
        if link.result_id not in sources.runs:
            run = self._analyses.get_run(sources.session, link.analysis_id, link.revision)
            if run.result is None or run.result_id != link.result_id:
                raise InvalidGraphicError("The linked result is not the one of this revision")
            self._add_run(sources, run)
        return sources.runs[link.result_id]

    def _add_run(self, sources: _Sources, run: AnalysisRun) -> None:
        assert run.result_id is not None
        if run.result_id in sources.runs:
            return
        sources.runs[run.result_id] = run
        self._add_version(sources, run.configuration.dataset_version_id)
        if run.review_status is ReviewStatus.REJECTED:
            sources.issues.append(
                graphic_warning(
                    "rejected_result",
                    f"{run.name}, revision {run.revision}, was rejected in its scientific review",
                    "Do not report a rejected result without saying why.",
                )
            )

    def _analysis_block(
        self, sources: _Sources, block: ReportBlock
    ) -> tuple[ResolvedBlock, list[ReportPart]]:
        assert block.analysis is not None
        run = self._run(sources, block.analysis)
        label = f"{BLOCK_LABELS[block.kind]} of {run.name}"
        source = f"{run.name}, revision {run.revision}"
        newest = sources.latest.get(run.analysis_id, run.revision)
        newer = newest if newest > run.revision else None
        if newer is not None:
            sources.issues.append(
                graphic_warning(
                    "stale_analysis",
                    f"{label}: revision {run.revision} is shown; revision {newer} is newer",
                    "Use the newest result, or keep the older one knowingly.",
                )
            )
        if block.kind is BlockKind.TABLES:
            return self._tables(sources, block, run, label, source, newer)
        if block.analysis.result_id not in sources.drafts:
            sources.drafts[block.analysis.result_id] = self._analyses.manuscript_text(
                sources.session, run
            )
        written = sources.drafts[block.analysis.result_id]
        methods = block.kind is BlockKind.METHODS
        draft = written.methods if methods else written.results
        to_complete = written.author_items if methods else ()
        parts = self._drafted(sources, block, label, source, draft, run)
        if to_complete and not block.edited:
            parts.append(TextPart("To complete before submission", TextStyle.SUBHEADING))
            parts.append(TextPart("\n".join(to_complete), TextStyle.LIST))
        return ResolvedBlock(source, draft, to_complete, newest_revision=newer), parts

    @staticmethod
    def _status(run: AnalysisRun) -> str:
        if run.review_status is ReviewStatus.ACCEPTED:
            return "scientifically reviewed and accepted"
        if run.review_status is ReviewStatus.REJECTED:
            return "rejected in scientific review"
        return "not scientifically reviewed"

    def _drafted(
        self,
        sources: _Sources,
        block: ReportBlock,
        label: str,
        source: str,
        draft: str,
        run: AnalysisRun,
    ) -> list[ReportPart]:
        """The draft or the author's version of it, under a line that says which it is."""
        outdated = edited_draft_issue(block, label, draft)
        if outdated is not None:
            sources.issues.append(outdated)
        if block.edited:
            note = f"Edited by the author from a generated draft · {source} · {self._status(run)}"
            return [TextPart(note, TextStyle.NOTE, True), TextPart(block.text.strip())]
        note = f"DRAFT, generated from {source} · {self._status(run)}"
        return [TextPart(note, TextStyle.NOTE, True), TextPart(draft)]

    def _tables(
        self,
        sources: _Sources,
        block: ReportBlock,
        run: AnalysisRun,
        label: str,
        source: str,
        newer: int | None,
    ) -> tuple[ResolvedBlock, list[ReportPart]]:
        tables = [t for t in result_tables(run) if t.rows]
        available = tuple((t.key, t.title) for t in tables)
        missing = set(block.tables) - {key for key, _ in available}
        if missing:
            sources.issues.append(
                graphic_warning(
                    "table_missing",
                    f"{label}: {len(missing)} chosen table(s) do not exist in this result",
                    "Choose the tables again.",
                )
            )
        parts: list[ReportPart] = []
        for table in tables:
            if block.tables and table.key not in block.tables:
                continue
            sources.tables += 1
            rows = tuple(tuple(text for text, _ in row) for row in table.rows)
            parts.append(TablePart(f"Table {sources.tables}. {table.title}", table.headers, rows))
            if table.key == "diagnostics":
                parts.append(TextPart(DIAGNOSTICS_NOTE, TextStyle.NOTE))
        assert run.result is not None
        if run.result.warnings:
            parts.append(TextPart("Warnings from R", TextStyle.SUBHEADING))
            parts.append(TextPart("\n".join(run.result.warnings), TextStyle.LIST))
        if parts:
            note = f"Tables from {source} · {self._status(run)}"
            parts.insert(0, TextPart(note, TextStyle.NOTE, True))
        return ResolvedBlock(source, tables=available, newest_revision=newer), parts

    # ----------------------------------------------------------------- pictures
    def _picture_block(
        self, sources: _Sources, block: ReportBlock
    ) -> tuple[ResolvedBlock, list[ReportPart]]:
        session = sources.session
        if block.kind is BlockKind.GRAPH:
            assert block.graph_id is not None
            graph = self._graphs.get(session, block.graph_id)
            resolved = self._graphs.resolve(session, graph.spec)
            saved_name, draft = graph.name, resolved.legend
            name = f"The graph {saved_name}"
            size = (graph.spec.style.width_mm, graph.spec.style.height_mm)
            items = () if resolved.result.drawing is None else (self._graphs.item(resolved),)
            issues = list(resolved.result.issues)
            self._add_graph(sources, graph.graph_id, graph.name, graph.revision, resolved)
        else:
            assert block.figure_id is not None
            figure = self._figures.get(session, block.figure_id)
            shown = self._figures.resolve(session, figure.page, figure.objects)
            saved_name, draft = figure.name, shown.legend
            name = f"The figure {saved_name}"
            size = (figure.page.width_mm, figure.page.height_mm)
            items, issues = shown.items, [self._inside_page(i) for i in shown.issues]
            for graph_id, resolved in shown.graphs.items():
                saved = self._graphs.get(session, graph_id)
                self._add_graph(sources, graph_id, saved.name, saved.revision, resolved)
            sources.images |= {
                i: {"name": a.name, "sha256": a.sha256} for i, a in shown.images.items()
            }
            sources.figures[figure.figure_id] = {
                "name": figure.name,
                "revision": figure.revision,
                "graphs": sorted(shown.graphs),
                "images": sorted(shown.images),
            }
        sources.issues += [dataclasses.replace(i, message=f"{name}: {i.message}") for i in issues]
        outdated = edited_draft_issue(block, f"The legend of {saved_name}", draft)
        if outdated is not None:
            sources.issues.append(outdated)
        sources.pictures += 1
        words = block.text.strip() if block.edited else draft
        mark = "" if block.edited or not draft else " [draft legend]"
        caption = f"Figure {sources.pictures}. {words}{mark}".strip()
        parts: list[ReportPart] = []
        if items and not any(i.severity is Severity.ERROR for i in issues):
            parts.append(PicturePart(name, tuple(items), *size, caption))
        return ResolvedBlock(saved_name, draft), parts

    @staticmethod
    def _inside_page(issue: GraphicIssue) -> GraphicIssue:
        """A figure file cuts off what lies outside its page; in a report it would cover text."""
        if issue.code != "outside_page":
            return issue
        return graphic_error(
            issue.code,
            issue.message.replace("will be cut off", "would cover the text of the report"),
            issue.user_action,
        )

    def _add_graph(
        self, sources: _Sources, graph_id: str, name: str, revision: int, graph: ResolvedGraph
    ) -> None:
        if graph_id in sources.graphs:
            return
        sources.graphs[graph_id] = {
            "name": name,
            "revision": revision,
            **self._graphs.lineage(graph),
        }
        if graph.run is not None and graph.run.result is not None:
            self._add_run(sources, graph.run)
        if graph.version is not None:
            self._add_version(sources, graph.version.dataset_version_id)

    # --------------------------------------------------------------- provenance
    def _add_version(self, sources: _Sources, version_id: str) -> None:
        """A dataset version and every version it was made from, back to the original file."""
        waiting = [version_id]
        while waiting:
            current = waiting.pop()
            if current in sources.versions:
                continue
            sources.versions[current] = self._datasets.get_version(sources.session, current)
            record = self._datasets.transformation_for(sources.session, current)
            made = describe(record.kind)
            inputs = [i.dataset_version_id for i in record.inputs if i.dataset_version_id]
            names = [self._datasets.get_version(sources.session, i) for i in inputs]
            if names:
                made += " from " + ", ".join(
                    f"{v.dataset_name} version {v.version_number}" for v in names
                )
            if record.kind is TransformationKind.SUMMARISE_REPEATS:  # named in the methods
                made += "; " + summary_text(record.parameters)
            if record.kind is TransformationKind.SUMMARY_MEASURES:  # named in the methods
                made += "; " + measures_text(record.parameters)
                results = record.parameters.get("results") or {}
                made += f"; {results.get('units_without_summary', 0)} unit(s) without a summary"
            if record.kind is TransformationKind.UNITS_FROM_COLUMNS:
                results = record.parameters.get("results") or {}
                blank = results.get("blank_cells_left_out", 0)
                if record.parameters.get("unit_per_column"):
                    made += (
                        "; each value column made one unit, measured on every row; "
                        f"{results.get('missing_readings', 0)} missing reading(s) were left "
                        "out, not filled in"
                    )
                else:
                    made += (
                        f"; each filled cell made one unit; {blank} blank cell(s) were not units"
                    )
            if record.parameters.get("note"):  # why rows or values were changed
                made += f"; reason: {record.parameters['note']}"
            sources.origins[current] = made
            waiting += inputs

    def _reproducibility(self, sources: _Sources) -> list[ReportPart]:
        parts: list[ReportPart] = []

        def table(title: str, rows: list[tuple[str, str]]) -> None:
            if rows:
                parts.append(TablePart(title, (), tuple(rows)))

        data, originals = [], set()
        for v in sorted(
            sources.versions.values(), key=lambda v: (v.dataset_name, v.version_number)
        ):
            data.append((
                f"{v.dataset_name}, version {v.version_number}",
                f"{v.row_count:,} rows × {v.column_count} columns; "
                f"{sources.origins[v.dataset_version_id]}\nSHA-256 {v.sha256}",
            ))  # fmt: skip
            if v.raw_file is not None and v.raw_file.sha256 not in originals:
                originals.add(v.raw_file.sha256)
                data.append((
                    "Original file (preserved)",
                    f"{v.raw_file.original_name}\nSHA-256 {v.raw_file.sha256}",
                ))  # fmt: skip
        table("Data", data)
        runs = []
        for run in sources.runs.values():
            runtime = run.execution.runtime
            packages = ", ".join(
                f"{k} {v}" for k, v in sorted((runtime.get("packages") or {}).items())
            )
            engine = runtime.get("version_string") or run.execution.engine
            runs.append((
                f"{run.name}, revision {run.revision}",
                f"Result {run.result_id}\nRun {run.created_at}; {self._status(run)}\n{engine}"
                + (f"; {packages}" if packages else ""),
            ))  # fmt: skip
        table("Analyses", runs)
        drawn = [(g["name"], f"Graph, revision {g['revision']}") for g in sources.graphs.values()]
        drawn += [
            (f["name"], f"Figure, revision {f['revision']}") for f in sources.figures.values()
        ]
        drawn += [(i["name"], f"Image\nSHA-256 {i['sha256']}") for i in sources.images.values()]
        table("Graphs and figures", drawn)
        info = self._renderer.info()
        software = [
            ("Program", f"{APP_DISPLAY_NAME} {__version__}"),
            ("Drawn with", f"{info.name} {info.version}"),
        ]
        table("Software", software)
        warnings = [i.message for i in sources.issues if i.severity is Severity.WARNING]
        if warnings:
            parts.append(TextPart("Points to check in this report", TextStyle.SUBHEADING))
            parts.append(TextPart("\n".join(dict.fromkeys(warnings)), TextStyle.LIST))
        return parts

    def _lineage(self, sources: _Sources) -> dict[str, Any]:
        return {
            "analyses": {
                result_id: {
                    "analysis_id": run.analysis_id,
                    "name": run.name,
                    "revision": run.revision,
                    "latest_result_revision": sources.latest.get(run.analysis_id),
                    "dataset_version_id": run.configuration.dataset_version_id,
                    "review_status": str(run.review_status),
                    "engine": run.execution.engine,
                    "engine_version": run.execution.engine_version,
                }
                for result_id, run in sources.runs.items()
            },
            "datasets": {
                version_id: {
                    "name": v.dataset_name,
                    "version": v.version_number,
                    "sha256": v.sha256,
                    "origin": sources.origins[version_id],
                    "original_file": None
                    if v.raw_file is None
                    else {"name": v.raw_file.original_name, "sha256": v.raw_file.sha256},
                }
                for version_id, v in sources.versions.items()
            },
            "graphs": sources.graphs,
            "figures": sources.figures,
            "images": sources.images,
        }

    # ------------------------------------------------------------------ editing
    @staticmethod
    def edit_draft(block: ReportBlock, draft: str, text: str) -> ReportBlock:
        """The author's version of a draft; text equal to the draft stays a draft."""
        if not text.strip() or text == draft:
            return dataclasses.replace(block, text="", draft_sha256=None)
        written_from = block.draft_sha256 if block.edited else fingerprint(draft)
        return dataclasses.replace(block, text=text, draft_sha256=written_from)

    @staticmethod
    def keep_text(block: ReportBlock, draft: str) -> ReportBlock:
        """The author compared their text with the changed draft and keeps it."""
        return dataclasses.replace(block, draft_sha256=fingerprint(draft))

    # ------------------------------------------------------------ pages and export
    def _pages(self, spec: ReportSpec, resolved: ResolvedReport) -> tuple[ReportPage, ...]:
        return self._renderer.lay_out(resolved.parts, *spec.page_mm, spec.title)

    def preview(
        self,
        session: ProjectSession,
        spec: ReportSpec,
        *,
        dpi: int = PREVIEW_DPI,
        previous: ReportPreview | None = None,
        cancel: CancelCheck | None = None,
    ) -> ReportPreview:
        """Pictures of the pages. A page that did not change is not drawn again."""
        resolved = self.resolve(session, spec)
        issues = resolved.issues
        if any(i.code == "invalid_page" for i in issues):
            return ReportPreview(resolved, (), issues)
        try:
            pages = self._pages(spec, resolved)
        except ProjectError as exc:
            return ReportPreview(
                resolved, (), (*issues, graphic_error(exc.code, str(exc), exc.user_action))
            )
        known = list(previous.pages) if previous is not None else []
        drawn = []
        for page in pages:
            if cancel is not None and cancel():
                break
            png = next((png for old, png in known if old == page), None)
            drawn.append((page, png or self._renderer.page_png(page, *spec.page_mm, dpi)))
        return ReportPreview(resolved, tuple(drawn), issues)

    def export(
        self,
        session: ProjectSession,
        report_id: str,
        *,
        acknowledge_warnings: bool = False,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> ReportExport:
        """Write the saved report as a PDF with a description beside it."""
        store = self.store(session)
        info = store.get_report(report_id)
        spec = info.spec
        if progress is not None:
            progress("Reading the linked results…", None)
        resolved = self.resolve(session, spec)
        warnings = accepted_warnings("report", resolved.issues, acknowledge_warnings)
        pages = self._pages(spec, resolved)
        width, height = spec.page_mm
        created = store.timestamp()
        renderer = self._renderer.info().to_dict()
        details: dict[str, Any] = {
            **resolved.lineage,
            "kind": "report",
            "id": report_id,
            "name": info.name,
            "revision": info.revision,
            "specification": spec.to_dict(),
            "pages": len(pages),
            "width_mm": width,
            "height_mm": height,
            "renderer": renderer,
            "accepted_warnings": [i.to_dict() for i in warnings],
            "app_version": __version__,
            "created_at": created,
        }
        if progress is not None:
            progress(f"Writing {len(pages)} pages…", None)
        path: Path = store.export_path(info.name)
        with new_files() as written:
            written.append(path)
            self._renderer.write_pdf(
                pages, width, height, path, title=spec.title, authors=spec.authors, cancel=cancel
            )
            problems = self._renderer.check_pdf(path, len(pages), width, height)
            if problems:
                raise ExportFailedError(f"The PDF file is not correct: {'; '.join(problems)}")
            sha256, size = store.file_facts(path)
            details["files"] = {path.name: sha256}
            record = ReportExport(
                new_id(), report_id, info.revision, store.relative(path), sha256, size,
                len(pages), width, height, renderer, details, created,
            )  # fmt: skip
            written.append(path.with_suffix(".json"))
            write_description(written[-1], details)
            store.record_export(record)
        return record

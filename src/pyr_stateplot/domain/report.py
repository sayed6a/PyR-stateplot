"""Reports: an ordered list of blocks, most of them linked to stored objects (M8, ADR-027).

Standard library only. A linked block stores *which* result, graph or figure it shows, never
a copy of its numbers. Text that the software writes is a draft: the author may replace it,
and the block then remembers a fingerprint of the draft it was edited from, so that a later
change of the draft (for example a newer revision) is reported instead of going unnoticed.
"""

from __future__ import annotations

import dataclasses
import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.figure import PAGE_SIZES
from pyr_stateplot.domain.graph_model import AnalysisReference
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning

REPORT_SPEC_VERSION = 1
REPORT_PAGE_SIZES = tuple(name for name in PAGE_SIZES if name in ("A4", "US Letter"))
MAX_BLOCKS = 200
MAX_TEXT = 50_000


class BlockKind(StrEnum):
    HEADING = "heading"
    TEXT = "text"
    METHODS = "methods"
    RESULTS = "results"
    TABLES = "tables"
    GRAPH = "graph"
    FIGURE = "figure"
    REPRODUCIBILITY = "reproducibility"


BLOCK_LABELS = {
    BlockKind.HEADING: "Heading",
    BlockKind.TEXT: "Text",
    BlockKind.METHODS: "Methods",
    BlockKind.RESULTS: "Results",
    BlockKind.TABLES: "Result tables",
    BlockKind.GRAPH: "Graph",
    BlockKind.FIGURE: "Figure",
    BlockKind.REPRODUCIBILITY: "Reproducibility",
}
OWN_KINDS = frozenset({BlockKind.HEADING, BlockKind.TEXT})  # written by the author
ANALYSIS_KINDS = frozenset({BlockKind.METHODS, BlockKind.RESULTS, BlockKind.TABLES})
PICTURE_KINDS = frozenset({BlockKind.GRAPH, BlockKind.FIGURE})
# Kinds whose words are drafted by the software and may be replaced by the author's.
DRAFTED_KINDS = frozenset({BlockKind.METHODS, BlockKind.RESULTS}) | PICTURE_KINDS


def fingerprint(text: str) -> str:
    """Identifies a draft without keeping a copy of it."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReportBlock:
    """One block. ``text`` is the author's; for a drafted kind, empty text shows the draft."""

    block_id: str
    kind: BlockKind
    text: str = ""
    analysis: AnalysisReference | None = None
    graph_id: str | None = None
    figure_id: str | None = None
    tables: tuple[str, ...] = ()  # keys of the result tables to show; empty: all of them
    draft_sha256: str | None = None  # the draft that ``text`` was edited from

    @property
    def edited(self) -> bool:
        return self.kind in DRAFTED_KINDS and bool(self.text.strip())

    def properties(self) -> dict[str, Any]:
        """What is stored beside the links."""
        return {
            "text": self.text,
            "tables": list(self.tables),
            "draft_sha256": self.draft_sha256,
        }

    @staticmethod
    def from_properties(data: dict[str, Any]) -> dict[str, Any]:
        """The stored properties as arguments. An unknown one is refused, never dropped."""
        unknown = set(data) - {"text", "tables", "draft_sha256"}
        if unknown:
            raise ValueError(f"Unknown report block settings: {', '.join(sorted(unknown))}")
        return {
            "text": str(data["text"]),
            "tables": tuple(str(t) for t in data["tables"]),
            "draft_sha256": data["draft_sha256"],
        }

    def to_dict(self) -> dict[str, Any]:
        link = self.analysis
        return {
            "block_id": self.block_id,
            "kind": str(self.kind),
            "analysis": None if link is None else dataclasses.asdict(link),
            "graph_id": self.graph_id,
            "figure_id": self.figure_id,
            **self.properties(),
        }


@dataclass(frozen=True)
class ReportSpec:
    title: str
    authors: str = ""
    page_size: str = "A4"
    blocks: tuple[ReportBlock, ...] = field(default=())

    @property
    def page_mm(self) -> tuple[float, float]:
        return PAGE_SIZES[self.page_size]

    def block(self, block_id: str) -> ReportBlock:
        return next(b for b in self.blocks if b.block_id == block_id)

    def settings(self) -> dict[str, Any]:
        """The report without its blocks, which have rows of their own."""
        return {
            "spec_version": REPORT_SPEC_VERSION,
            "title": self.title,
            "authors": self.authors,
            "page_size": self.page_size,
        }

    def to_dict(self) -> dict[str, Any]:
        return {**self.settings(), "blocks": [b.to_dict() for b in self.blocks]}

    @classmethod
    def from_settings(cls, data: dict[str, Any], blocks: Sequence[ReportBlock]) -> ReportSpec:
        if data.get("spec_version") != REPORT_SPEC_VERSION:
            raise ValueError(f"Unsupported report version: {data.get('spec_version')!r}")
        unknown = set(data) - {"spec_version", "title", "authors", "page_size"}
        if unknown:
            raise ValueError(f"Unknown report settings: {', '.join(sorted(unknown))}")
        return cls(str(data["title"]), str(data["authors"]), str(data["page_size"]), tuple(blocks))


@dataclass(frozen=True)
class ReportInfo:
    report_id: str
    name: str
    spec: ReportSpec
    revision: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ReportExport:
    """One exported report file; the record is never changed."""

    export_id: str
    report_id: str
    source_revision: int
    relative_path: str
    sha256: str
    size_bytes: int
    page_count: int
    width_mm: float
    height_mm: float
    renderer: dict[str, Any]
    metadata: dict[str, Any]
    created_at: str


# -------------------------------------------------------------------- validation
def _link_problem(block: ReportBlock) -> bool:
    return (
        (block.analysis is not None) != (block.kind in ANALYSIS_KINDS)
        or (block.graph_id is not None) != (block.kind is BlockKind.GRAPH)
        or (block.figure_id is not None) != (block.kind is BlockKind.FIGURE)
    )


def validate_report(spec: ReportSpec) -> list[GraphicIssue]:
    """Problems of the report itself; those of its sources are found when it is resolved."""
    issues = []
    if not spec.title.strip():
        issues.append(graphic_error("no_title", "The report has no title", "Enter a title."))
    if spec.page_size not in REPORT_PAGE_SIZES:
        issues.append(
            graphic_error(
                "invalid_page", f"A report page is {' or '.join(REPORT_PAGE_SIZES)}",
                "Choose one of these page sizes.",
            )
        )  # fmt: skip
    if len({b.block_id for b in spec.blocks}) != len(spec.blocks):
        issues.append(graphic_error("duplicate_block", "Two blocks have the same identifier"))
    if len(spec.blocks) > MAX_BLOCKS:
        issues.append(graphic_error("too_many_blocks", f"A report has at most {MAX_BLOCKS} blocks"))
    for block in spec.blocks:
        label = BLOCK_LABELS[block.kind]
        if _link_problem(block):
            issues.append(
                graphic_error("broken_link", f"A {label} block is not linked to its source")
            )
        if len(block.text) > MAX_TEXT:
            issues.append(
                graphic_error(
                    "text_too_long", f"The text of a {label} block is longer than {MAX_TEXT:,} "
                    "characters", "Split it into several blocks.",
                )
            )  # fmt: skip
    return issues


def content_issues(spec: ReportSpec) -> list[GraphicIssue]:
    """What an exported report would lack. Allowed while the report is being written."""
    issues = []
    if not spec.blocks:
        issues.append(graphic_error("empty_report", "The report has no blocks", "Add a block."))
    empty = sum(b.kind in OWN_KINDS and not b.text.strip() for b in spec.blocks)
    if empty:
        noun = "block has" if empty == 1 else "blocks have"
        issues.append(
            graphic_warning(
                "empty_block", f"{empty} heading or text {noun} no text and will be left out",
                "Write the text, or remove the block.",
            )
        )  # fmt: skip
    return issues


def edited_draft_issue(block: ReportBlock, label: str, draft: str) -> GraphicIssue | None:
    """The author's words were written from a draft that has since become another one."""
    if not block.edited or block.draft_sha256 in (None, fingerprint(draft)):
        return None
    return graphic_warning(
        "edited_text_outdated",
        f"{label}: the text was edited from an earlier draft; its numbers may be out of date",
        "Compare it with the new draft, then keep your text or use the draft.",
    )


# ----------------------------------------------------------------------- editing
def move_block(spec: ReportSpec, block_id: str, steps: int) -> ReportSpec:
    blocks = list(spec.blocks)
    at = next(i for i, b in enumerate(blocks) if b.block_id == block_id)
    to = max(0, min(len(blocks) - 1, at + steps))
    blocks.insert(to, blocks.pop(at))
    return dataclasses.replace(spec, blocks=tuple(blocks))


def insert_block(spec: ReportSpec, block: ReportBlock, after: str | None = None) -> ReportSpec:
    """Add ``block`` after another one, or at the end."""
    ids = [b.block_id for b in spec.blocks]
    at = ids.index(after) + 1 if after in ids else len(ids)
    return dataclasses.replace(spec, blocks=(*spec.blocks[:at], block, *spec.blocks[at:]))


def remove_block(spec: ReportSpec, block_id: str) -> ReportSpec:
    return dataclasses.replace(spec, blocks=tuple(b for b in spec.blocks if b.block_id != block_id))


def replace_block(spec: ReportSpec, block: ReportBlock) -> ReportSpec:
    return dataclasses.replace(
        spec, blocks=tuple(block if b.block_id == block.block_id else b for b in spec.blocks)
    )


def starting_report(
    title: str,
    reference: AnalysisReference,
    graphs: Sequence[str],
    figures: Sequence[str],
    make_id: Callable[[], str],
    page_size: str = "A4",
) -> ReportSpec:
    """Methods, results, pictures and reproducibility of one stored result."""

    def heading(text: str) -> ReportBlock:
        return ReportBlock(make_id(), BlockKind.HEADING, text=text)

    def linked(kind: BlockKind) -> ReportBlock:
        return ReportBlock(make_id(), kind, analysis=reference)

    blocks = [heading("Methods"), linked(BlockKind.METHODS), heading("Results")]
    blocks.append(linked(BlockKind.RESULTS))
    blocks += [ReportBlock(make_id(), BlockKind.FIGURE, figure_id=f) for f in figures]
    blocks += [ReportBlock(make_id(), BlockKind.GRAPH, graph_id=g) for g in graphs]
    blocks += [linked(BlockKind.TABLES), heading("Reproducibility")]
    blocks.append(ReportBlock(make_id(), BlockKind.REPRODUCIBILITY))
    return ReportSpec(title=title, page_size=page_size, blocks=tuple(blocks))

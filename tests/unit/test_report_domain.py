"""Reports: blocks, links, drafts and editing (M8, ADR-027)."""

from __future__ import annotations

import dataclasses
import itertools

import pytest

from pyr_stateplot.domain.graph_model import AnalysisReference
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.report import (
    MAX_BLOCKS,
    MAX_TEXT,
    BlockKind,
    ReportBlock,
    ReportSpec,
    content_issues,
    edited_draft_issue,
    fingerprint,
    insert_block,
    move_block,
    remove_block,
    replace_block,
    starting_report,
    validate_report,
)

LINK = AnalysisReference("a", 1, "r")


def ids():
    numbers = itertools.count(1)
    return lambda: f"b{next(numbers)}"


def codes(issues):
    return [i.code for i in issues]


def text_blocks(*names):
    return ReportSpec("T", blocks=tuple(ReportBlock(n, BlockKind.TEXT, text=n) for n in names))


def order(spec):
    return "".join(b.block_id for b in spec.blocks)


def test_a_report_of_a_result_links_everything_to_that_result():
    spec = starting_report("Growth", LINK, ["g"], ["f1", "f2"], ids())
    assert [str(b.kind) for b in spec.blocks] == [
        "heading", "methods", "heading", "results", "figure", "figure", "graph", "tables",
        "heading", "reproducibility",
    ]  # fmt: skip
    assert {b.analysis for b in spec.blocks if b.analysis} == {LINK}
    assert [b.figure_id for b in spec.blocks if b.figure_id] == ["f1", "f2"]
    assert len({b.block_id for b in spec.blocks}) == 10
    assert validate_report(spec) == [] and content_issues(spec) == []


def test_settings_and_blocks_survive_storage():
    block = ReportBlock(
        "b", BlockKind.TABLES, "x", LINK, tables=("test", "groups"), draft_sha256="d"
    )
    again = ReportBlock("b", BlockKind.TABLES, analysis=LINK,
                        **ReportBlock.from_properties(block.properties()))  # fmt: skip
    assert again == block
    spec = ReportSpec("T", "A and B", "US Letter", (block,))
    assert ReportSpec.from_settings(spec.settings(), [again]) == spec
    assert spec.page_mm == (215.9, 279.4)
    assert spec.to_dict()["blocks"][0]["analysis"] == {
        "analysis_id": "a", "revision": 1, "result_id": "r",
    }  # fmt: skip


def test_what_this_version_does_not_know_is_refused():
    settings = ReportSpec("T").settings()
    with pytest.raises(ValueError, match="version"):
        ReportSpec.from_settings({**settings, "spec_version": 2}, [])
    with pytest.raises(ValueError, match="columns"):
        ReportSpec.from_settings({**settings, "columns": 2}, [])
    with pytest.raises(ValueError, match="width"):
        ReportBlock.from_properties({"text": "", "tables": [], "draft_sha256": None, "width": 3})


@pytest.mark.parametrize(
    ("block", "ok"),
    [
        (ReportBlock("b", BlockKind.METHODS), False),
        (ReportBlock("b", BlockKind.METHODS, analysis=LINK), True),
        (ReportBlock("b", BlockKind.TEXT, text="x", analysis=LINK), False),
        (ReportBlock("b", BlockKind.GRAPH), False),
        (ReportBlock("b", BlockKind.GRAPH, figure_id="f"), False),
        (ReportBlock("b", BlockKind.GRAPH, graph_id="g"), True),
        (ReportBlock("b", BlockKind.FIGURE, graph_id="g"), False),
        (ReportBlock("b", BlockKind.FIGURE, figure_id="f"), True),
        (ReportBlock("b", BlockKind.REPRODUCIBILITY, graph_id="g"), False),
    ],
)
def test_each_kind_has_exactly_its_link(block, ok):
    assert codes(validate_report(ReportSpec("T", blocks=(block,)))) == (
        [] if ok else ["broken_link"]
    )


def test_limits_of_a_report():
    assert codes(validate_report(ReportSpec(" "))) == ["no_title"]
    assert codes(validate_report(ReportSpec("T", page_size="A3"))) == ["invalid_page"]
    assert codes(validate_report(text_blocks("a", "a"))) == ["duplicate_block"]
    many = text_blocks(*(f"b{i}" for i in range(MAX_BLOCKS + 1)))
    assert codes(validate_report(many)) == ["too_many_blocks"]
    fits = ReportBlock("b", BlockKind.TEXT, text="x" * MAX_TEXT)
    assert validate_report(ReportSpec("T", blocks=(fits,))) == []
    longer = dataclasses.replace(fits, text=fits.text + "x")
    assert codes(validate_report(ReportSpec("T", blocks=(longer,)))) == ["text_too_long"]


def test_empty_content_is_reported_but_can_be_saved():
    [nothing] = content_issues(ReportSpec("T"))
    assert (nothing.code, nothing.severity) == ("empty_report", Severity.ERROR)
    spec = text_blocks("a", "b")
    spec = replace_block(spec, dataclasses.replace(spec.blocks[0], text=" \n"))
    [empty] = content_issues(spec)
    assert (empty.code, empty.severity) == ("empty_block", Severity.WARNING)
    assert empty.message.startswith("1 heading or text block has")
    assert validate_report(spec) == []


def test_an_edited_draft_is_reported_once_the_draft_is_another_one():
    plain = ReportBlock("b", BlockKind.RESULTS, analysis=LINK)
    assert not plain.edited and edited_draft_issue(plain, "Results", "F = 61") is None
    mine = dataclasses.replace(plain, text="We found F = 61", draft_sha256=fingerprint("F = 61"))
    assert mine.edited and edited_draft_issue(mine, "Results", "F = 61") is None
    issue = edited_draft_issue(mine, "Results", "F = 12")
    assert issue.code == "edited_text_outdated" and issue.severity is Severity.WARNING
    # A heading or text block is the author's from the start: there is no draft to compare.
    assert not ReportBlock("b", BlockKind.TEXT, text="x").edited


def test_blocks_move_within_the_report():
    spec = text_blocks("a", "b", "c")
    assert order(move_block(spec, "a", 1)) == "bac"
    assert order(move_block(spec, "c", -1)) == "acb"
    assert order(move_block(spec, "a", -1)) == "abc" == order(move_block(spec, "c", 5))
    new = ReportBlock("n", BlockKind.TEXT)
    assert order(insert_block(spec, new, "a")) == "anbc"
    assert order(insert_block(spec, new)) == "abcn" == order(insert_block(spec, new, "gone"))
    assert order(remove_block(spec, "b")) == "ac"
    changed = replace_block(spec, ReportBlock("b", BlockKind.TEXT, text="other"))
    assert [b.text for b in changed.blocks] == ["a", "other", "c"]

"""P5 benchmark (PRD v1.1 section 18): drawing 100,000 points, and editing a 20-object figure.

M6 added a histogram of 100,000 values and the largest heatmap, 100 by 100 cells. M7 added a
page of 20 objects with shapes and a group: drag one, drag all, align and undo. M8 added a
report of 20 graphs and 20 long texts.

Each workload runs in a fresh child process so peak memory (``ru_maxrss``) is not inflated by
an earlier one. Data are generated deterministically in a temporary folder. Qt paints offscreen,
so the frame times leave out the window system; a visible window can be slower.

    uv run python scripts/benchmark_p5_graphs.py --output docs/testing/benchmarks
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "src"))

from scripts.benchmark_p2_import import machine, peak_rss_mib, percentile, timed  # noqa: E402
from scripts.benchmark_p7_shells import power  # noqa: E402

PREVIEW_TARGET_SECONDS = 2.0  # PRD v1.1 section 18
FRAME_STEPS = 120


def write_cells_csv(path: Path, side: int) -> Path:
    """One row for each cell of a square heatmap."""
    lines = [
        f"c{j:03d},r{i:03d},{(i * 37 + j * 91) % 1009 / 10}"
        for i in range(side)
        for j in range(side)
    ]
    path.write_text("column,row,response\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return path


def open_project(folder: Path, rows: int, cells: int = 0):
    """A project holding one dataset of ``rows`` rows in three groups, or of heatmap cells."""
    from tests.fixtures.data_files import write_large_csv

    from pyr_stateplot.bootstrap import services
    from pyr_stateplot.domain.dataset import ImportOptions, ImportRequest, SourceFormat

    projects, datasets = services.create_project_service(), services.create_dataset_service()
    root = folder / "Benchmark"
    projects.create_project(root, "Benchmark")
    session = projects.open_project(root)
    path = folder / "data.csv"
    source = write_cells_csv(path, cells) if cells else write_large_csv(path, rows)
    preview = datasets.preview_import(session, source, ImportOptions(SourceFormat.DELIMITED))
    version = datasets.import_dataset(
        session,
        ImportRequest(
            source, preview.options, preview.suggested_specs(), "Data", None, preview.sha256
        ),
    )
    return session, version, {c.name: c.column_id for c in version.columns}


def graph_workload(kind: str, rows: int, cells: int = 0) -> dict[str, object]:
    from pyr_stateplot.bootstrap import services
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.domain.graphics import ExportFormat

    what = f"{cells} × {cells} cells" if cells else f"{rows:,} points"
    result: dict[str, object] = {"workload": f"{kind} graph, {what}"}
    with tempfile.TemporaryDirectory() as tmp:
        session, version, ids = open_project(Path(tmp), rows, cells)
        graphs = services.create_graph_service()
        result["rss_before_mib"] = round(peak_rss_mib(), 1)
        columns = {
            "histogram": (ids["response"], ""),
            "heatmap": (ids.get("column"), ids.get("row")),
        }.get(kind, (ids.get("group"), ids["response"]))
        spec = graphs.spec_from_dataset(
            session, version.dataset_version_id, *columns, GraphType(kind),
            value_column_id=ids["response"] if cells else None,
        )  # fmt: skip
        if cells:  # a hundred names need room
            spec = dataclasses.replace(
                spec, style=dataclasses.replace(spec.style, width_mm=400, height_mm=400)
            )
        preview, result["first_preview_seconds"] = timed(graphs.preview, session, spec)
        assert preview.png is not None
        drawing = preview.resolved.result.drawing
        shown = sum(len(g.values) for g in drawing.groups) + sum(b.count for b in drawing.bins)
        if cells:
            shown = sum(v is not None for row in drawing.heat.cells for v in row)
        assert shown == (cells**2 if cells else rows)
        _, result["second_preview_seconds"] = timed(graphs.preview, session, spec)
        _, result["of_which_data_and_layout_seconds"] = timed(graphs.resolve, session, spec)
        result["preview_peak_rss_mib"] = round(peak_rss_mib(), 1)
        saved = graphs.save(session, "Benchmark", spec)
        for output in ExportFormat:
            [record], result[f"export_{output}_seconds"] = timed(
                graphs.export, session, saved.graph_id, [output], acknowledge_warnings=True
            )
            result[f"export_{output}_bytes"] = record.size_bytes
        result["peak_rss_end_mib"] = round(peak_rss_mib(), 1)
        result["preview_target_seconds"] = PREVIEW_TARGET_SECONDS
        result["preview_meets_target"] = result["first_preview_seconds"] < PREVIEW_TARGET_SECONDS
        session.close()
    return result


def figure_workload() -> dict[str, object]:
    """Drag and resize a graph on a page of 20 objects: 2 graphs, 2 images and 16 texts."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from pyr_stateplot.bootstrap import services
    from pyr_stateplot.domain.figure import FigureObject, ObjectType, PageSpec
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt.figure_view import FigurePanel
    from pyr_stateplot.shared.ids import new_id

    app = QApplication.instance() or QApplication([])
    result: dict[str, object] = {"workload": "figure of 20 objects (2 graphs, 2 images, 16 texts)"}
    with tempfile.TemporaryDirectory() as tmp:
        session, version, ids = open_project(Path(tmp), 300)
        graphs = services.create_graph_service()
        figures = services.create_figure_service(graphs)
        made = []
        for name, kind in (("Points", GraphType.STRIP), ("Boxes", GraphType.BOX)):
            spec = graphs.spec_from_dataset(
                session, version.dataset_version_id, ids["group"], ids["response"], kind
            )
            made.append(graphs.save(session, name, spec))
        picture = Path(tmp) / "picture.png"
        picture.write_bytes(graphs.preview(session, made[0].spec, dpi=300).png)
        asset = figures.import_image(session, picture)

        def place(kind: ObjectType, index: int, x: float, y: float, w: float, h: float, **links):
            return FigureObject(new_id(), kind, x, y, w, h, index, **links)

        objects = [
            place(ObjectType.GRAPH, i, 4 + 88 * i, 10, 84, 60, graph_id=g.graph_id)
            for i, g in enumerate(made)
        ]
        objects += [
            place(ObjectType.IMAGE, 2 + i, 4 + 88 * i, 80, 84, 60, asset_id=asset.asset_id)
            for i in range(2)
        ]
        objects += [
            place(ObjectType.TEXT, 4 + i, 4 + 11 * i, 150, 10, 5, text=f"Note {i}")
            for i in range(16)
        ]
        assert len(objects) == 20
        info = figures.save(session, "Figure", PageSpec(184, 160), objects)
        panel = FigurePanel(figures)
        panel.resize(1300, 850)
        panel.show()

        def settle() -> None:
            while panel.busy:
                app.processEvents()
                time.sleep(0.002)
            app.processEvents()

        start = time.perf_counter()
        panel.open_figure(session, info, made)
        settle()
        result["open_until_all_drawn_seconds"] = time.perf_counter() - start
        view, viewport = panel.view, panel.view.viewport()
        item = panel.item(objects[0].object_id)
        for action in ("drag", "resize"):
            item.setSelected(True)
            panel.bring_to_front()  # presses go to the object on top
            settle()
            obj = item.object
            corner = QPointF(obj.x_mm + obj.width_mm, obj.y_mm + obj.height_mm)
            middle = QPointF(obj.x_mm + obj.width_mm / 2, obj.y_mm + obj.height_mm / 2)
            first = view.mapFromScene(corner if action == "resize" else middle)
            button, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
            QTest.mousePress(viewport, button, none, first)
            frames = []
            position = first
            for step in range(FRAME_STEPS):
                position = first + (view.mapFromScene(QPointF(40, 40)) - view.mapFromScene(
                    QPointF(0, 0))) * ((step + 1) / FRAME_STEPS)  # fmt: skip
                begin = time.perf_counter()
                QTest.mouseMove(viewport, position)
                viewport.repaint()
                app.processEvents()
                frames.append((time.perf_counter() - begin) * 1000)
            QTest.mouseRelease(viewport, button, none, position)
            after = item.object
            changed = dataclasses.replace(after, z_index=obj.z_index) != obj
            assert changed, f"the {action} did not change the object"
            assert (after.width_mm != obj.width_mm) == (action == "resize")
            settle()
            result[f"{action}_frame_ms_p50"] = round(statistics.median(frames), 2)
            result[f"{action}_frame_ms_p95"] = round(percentile(frames, 0.95), 2)
            result[f"{action}_frame_ms_max"] = round(max(frames), 2)
        result["frames_per_action"] = FRAME_STEPS
        result["peak_rss_end_mib"] = round(peak_rss_mib(), 1)
        panel.close()
        panel.clear()
        session.close()
    return result


def composer_workload() -> dict[str, object]:
    """20 objects, 4 of them graphs or images and 8 shapes: drag one, drag all, align, undo."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from pyr_stateplot.bootstrap import services
    from pyr_stateplot.domain.figure import SHAPE_TYPES, FigureObject, ObjectType, PageSpec
    from pyr_stateplot.domain.figure_layout import Edge
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt.figure_view import FigurePanel

    app = QApplication.instance() or QApplication([])
    result: dict[str, object] = {
        "workload": "figure composer, 20 objects (2 graphs, 2 images, 8 texts, 8 shapes)"
    }
    with tempfile.TemporaryDirectory() as tmp:
        session, version, ids = open_project(Path(tmp), 300)
        graphs = services.create_graph_service()
        figures = services.create_figure_service(graphs)
        spec = graphs.spec_from_dataset(
            session, version.dataset_version_id, ids["group"], ids["response"], GraphType.STRIP
        )
        graph = graphs.save(session, "Points", spec)
        picture = Path(tmp) / "picture.png"
        picture.write_bytes(graphs.preview(session, spec, dpi=300).png)
        asset = figures.import_image(session, picture)
        objects = []
        for i in range(2):
            x = 4.0 + 88 * i
            objects += [
                FigureObject(f"g{i}", ObjectType.GRAPH, x, 10, 80, 60, i, graph_id=graph.graph_id),
                FigureObject(
                    f"i{i}", ObjectType.IMAGE, x, 78, 80, 60, 2 + i, asset_id=asset.asset_id
                ),
            ]
        for i in range(8):
            x, kind = 4.0 + 20 * i, SHAPE_TYPES[i % 4]
            objects += [
                FigureObject(f"t{i}", ObjectType.TEXT, x, 142, 15, 6, 4 + i, text=f"Note {i}"),
                FigureObject(f"s{i}", kind, x, 60, 15, 25, 12 + i, group_id="s" if i < 4 else None),
            ]
        assert len(objects) == 20
        info = figures.save(session, "Figure", PageSpec(184, 160), objects)
        panel = FigurePanel(figures)
        panel.resize(1300, 850)
        panel.show()

        def settle() -> None:
            while panel.busy:
                app.processEvents()
                time.sleep(0.002)
            app.processEvents()

        panel.open_figure(session, info, [graph])
        settle()
        view, viewport = panel.view, panel.view.viewport()
        button, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        for action, everything in (("drag_one", False), ("drag_all_20", True)):
            panel.scene.clearSelection()
            panel.item("g0").setSelected(True)
            if everything:
                panel.select_all()
            assert len(panel.selected()) == (20 if everything else 1)
            before = panel.objects()
            at = panel.item("g0").object
            first = view.mapFromScene(QPointF(at.x_mm + 30, at.y_mm + 30))
            reach = view.mapFromScene(QPointF(15, 10)) - view.mapFromScene(QPointF(0, 0))
            QTest.mousePress(viewport, button, none, first)
            frames, position = [], first
            for step in range(FRAME_STEPS):
                position = first + reach * ((step + 1) / FRAME_STEPS)
                begin = time.perf_counter()
                QTest.mouseMove(viewport, position)
                viewport.repaint()
                app.processEvents()
                frames.append((time.perf_counter() - begin) * 1000)
            QTest.mouseRelease(viewport, button, none, position)
            moved = sum(a != b for a, b in zip(before, panel.objects(), strict=True))
            assert moved == (20 if everything else 1), moved
            settle()
            result[f"{action}_frame_ms_p50"] = round(statistics.median(frames), 2)
            result[f"{action}_frame_ms_p95"] = round(percentile(frames, 0.95), 2)
            result[f"{action}_frame_ms_max"] = round(max(frames), 2)
        panel.scene.clearSelection()
        panel.item("t0").setSelected(True)
        panel.item("t5").setSelected(True)
        panel.item("s5").setSelected(True)
        _, result["align_seconds"] = timed(panel.align, Edge.BOTTOM)
        _, result["undo_seconds"] = timed(panel.undo)
        settle()
        result["frames_per_action"] = FRAME_STEPS
        result["frame_target_ms_p95"] = 100
        result["peak_rss_end_mib"] = round(peak_rss_mib(), 1)
        panel.close()
        panel.clear()
        session.close()
    return result


def report_workload() -> dict[str, object]:
    """A long report: 20 graphs, 20 texts of about 400 words and the reproducibility block."""
    from pyr_stateplot.bootstrap import services
    from pyr_stateplot.domain.report import BlockKind, ReportBlock, ReportSpec, replace_block

    result: dict[str, object] = {"workload": "report, 20 graphs and 20 texts of 400 words"}
    with tempfile.TemporaryDirectory() as tmp:
        session, version, ids = open_project(Path(tmp), 300)
        graphs = services.create_graph_service()
        reports = services.create_report_service(
            graphs,
            services.create_figure_service(graphs),
            services.create_analysis_service(),
            services.create_dataset_service(),
        )
        spec = graphs.spec_from_dataset(
            session, version.dataset_version_id, ids["group"], ids["response"]
        )
        words = "The plants were measured once at the end of the experiment. " * 40
        blocks = [ReportBlock("origin", BlockKind.REPRODUCIBILITY)]
        for i in range(20):
            saved = graphs.save(session, f"Graph {i + 1}", spec)
            blocks.append(ReportBlock(f"g{i}", BlockKind.GRAPH, graph_id=saved.graph_id))
            blocks.append(ReportBlock(f"t{i}", BlockKind.TEXT, text=words))
        report = ReportSpec("Benchmark", blocks=tuple(blocks))
        result["rss_before_mib"] = round(peak_rss_mib(), 1)
        first, result["first_preview_seconds"] = timed(reports.preview, session, report)
        assert first.pages and not first.issues
        result["pages"] = len(first.pages)
        _, result["unchanged_preview_seconds"] = timed(
            reports.preview, session, report, previous=first
        )
        typed = replace_block(report, ReportBlock("t10", BlockKind.TEXT, text=words + "New."))
        _, result["preview_after_typing_seconds"] = timed(
            reports.preview, session, typed, previous=first
        )
        info = reports.save(session, "Benchmark", report)
        record, result["export_pdf_seconds"] = timed(reports.export, session, info.report_id)
        result["export_pdf_bytes"] = record.size_bytes
        result["peak_rss_end_mib"] = round(peak_rss_mib(), 1)
        session.close()
    return result


WORKLOADS = {
    "strip": lambda: graph_workload("strip", 100_000),
    "box": lambda: graph_workload("box", 100_000),
    "histogram": lambda: graph_workload("histogram", 100_000),
    "heatmap": lambda: graph_workload("heatmap", 0, cells=100),
    "figure": figure_workload,
    "composer": composer_workload,
    "report": report_workload,
}


def markdown(info: dict[str, object], results: list[dict[str, object]]) -> str:
    lines = [
        f"# Graph, figure and report benchmark — {info['date']}",
        "",
        "Generated by `scripts/benchmark_p5_graphs.py`: single runs on the machine below, each "
        "workload in a fresh process. Qt painted offscreen, so frame times leave out the window "
        "system.",
        "",
        "| Machine | Value |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in info.items()],
    ]
    for r in results:
        lines += [
            "",
            f"## {str(r['workload']).capitalize()}",
            "",
            "| Measure | Value |",
            "|---|---|",
        ]
        for key, value in r.items():
            if key != "workload":
                shown = f"{value:.3f}" if isinstance(value, float) else f"{value}"
                lines.append(f"| {key} | {shown} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "docs/testing/benchmarks")
    parser.add_argument("--child", choices=WORKLOADS)
    args = parser.parse_args()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if args.child:
        print(json.dumps(WORKLOADS[args.child]()))
        return 0
    results = []
    for name in WORKLOADS:
        print(f"running {name} …", flush=True)
        done = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--child", name],
            capture_output=True, text=True, timeout=900, check=False,
        )  # fmt: skip
        if done.returncode != 0:
            print(done.stderr, file=sys.stderr)
            return done.returncode
        results.append(json.loads(done.stdout.strip().splitlines()[-1]))
    import matplotlib

    info = machine() | {"matplotlib": matplotlib.__version__} | power()
    args.output.mkdir(parents=True, exist_ok=True)
    stem = args.output / f"graph_figure_report_benchmark_{info['date']}"
    stem.with_suffix(".json").write_text(
        json.dumps({"machine": info, "results": results}, indent=2) + "\n", encoding="utf-8"
    )
    text = markdown(info, results)
    stem.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

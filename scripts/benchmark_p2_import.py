"""P2 benchmark: import, storage, reopen and grid access at 100,000 and 1,000,000 rows.

Each workload runs in a fresh child process so peak memory (``ru_maxrss``) is
not inflated by an earlier run. Source files are generated deterministically
(``tests/fixtures/data_files.write_large_csv``) in a temporary folder and
deleted afterwards. Results are written as JSON and Markdown.

    uv run python scripts/benchmark_p2_import.py --output docs/testing/benchmarks
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import random
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "src"))

WORKLOADS = [("csv", 100_000), ("csv", 1_000_000), ("xlsx", 100_000)]
VIEWPORT_ROWS = 40


def peak_rss_mib() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))]


def timed(function, *args, **kwargs):
    start = time.perf_counter()
    result = function(*args, **kwargs)
    return result, time.perf_counter() - start


def write_xlsx(path: Path, csv_path: Path) -> None:
    import csv

    from openpyxl import Workbook

    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Data")
    with csv_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        sheet.append(next(reader))
        for unit, group, count, response in reader:
            sheet.append([unit, group, int(count), float(response)])
    workbook.save(path)


def run_workload(kind: str, rows: int) -> dict[str, object]:
    """Executed in a child process."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import pyarrow as pa
    from tests.fixtures.data_files import write_large_csv

    from pyr_stateplot.application.table_window import RowWindowCache
    from pyr_stateplot.bootstrap.services import create_dataset_service, create_project_service
    from pyr_stateplot.domain.dataset import ImportOptions, ImportRequest, SourceFormat

    result: dict[str, object] = {"kind": kind, "rows": rows}
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        source = write_large_csv(tmp_path / "large.csv", rows)
        options = ImportOptions(SourceFormat.DELIMITED)
        if kind == "xlsx":
            xlsx = tmp_path / "large.xlsx"
            _, result["xlsx_write_seconds"] = timed(write_xlsx, xlsx, source)
            source, options = xlsx, ImportOptions(SourceFormat.XLSX)
        result["source_bytes"] = source.stat().st_size
        projects, datasets = create_project_service(), create_dataset_service()
        root = tmp_path / "Benchmark"
        projects.create_project(root, "Benchmark")
        session = projects.open_project(root)
        result["rss_before_import_mib"] = round(peak_rss_mib(), 1)

        preview, result["preview_seconds"] = timed(
            datasets.preview_import, session, source, options
        )
        request = ImportRequest(
            source, preview.options, preview.suggested_specs(), "Large", None, preview.sha256
        )
        version, result["import_seconds"] = timed(datasets.import_dataset, session, request)
        result["peak_rss_after_import_mib"] = round(peak_rss_mib(), 1)
        result["arrow_bytes_retained_after_import"] = pa.total_allocated_bytes()
        result["parquet_bytes"] = version.size_bytes
        result["column_types"] = [str(c.data_type) for c in version.columns]
        session.close()

        _, result["inspect_seconds"] = timed(projects.inspect_project, root)
        session, result["open_project_seconds"] = timed(projects.open_project, root)
        reader, result["open_dataset_seconds"] = timed(
            datasets.open_table, session, version.dataset_version_id
        )
        cache = RowWindowCache(reader)
        generator = random.Random(7)
        jumps = []
        for _ in range(200):
            top = generator.randrange(0, rows - VIEWPORT_ROWS)
            start = time.perf_counter()
            for row in range(top, top + VIEWPORT_ROWS):
                for column in range(cache.column_count):
                    cache.value(row, column)
            jumps.append(time.perf_counter() - start)
        result["random_viewport_ms_p50"] = round(statistics.median(jumps) * 1000, 3)
        result["random_viewport_ms_p95"] = round(percentile(jumps, 0.95) * 1000, 3)
        result["random_viewport_ms_max"] = round(max(jumps) * 1000, 3)
        steps = []
        for top in range(0, min(rows, 200_000) - VIEWPORT_ROWS, VIEWPORT_ROWS // 2):
            start = time.perf_counter()
            for row in range(top, top + VIEWPORT_ROWS):
                cache.row(row)
            steps.append(time.perf_counter() - start)
        result["scroll_step_ms_p95"] = round(percentile(steps, 0.95) * 1000, 3)
        result["scroll_steps"] = len(steps)
        result["cached_rows_max"] = cache.cached_rows
        result["row_groups_read"] = reader.row_groups_read

        result.update(qt_rendering(cache, rows))
        result["peak_rss_end_mib"] = round(peak_rss_mib(), 1)
        cache.close()
        session.close()
    return result


def qt_rendering(cache, rows: int) -> dict[str, object]:
    """Time jumps of the real QTableView (offscreen raster painting) to random rows."""
    from PySide6.QtWidgets import QApplication

    from pyr_stateplot.presentation.qt.data_table.table_model import DatasetTableModel
    from pyr_stateplot.presentation.qt.data_table.table_view import DataTableView

    app = QApplication.instance() or QApplication([])
    model = DatasetTableModel()
    view = DataTableView()
    view.setModel(model)
    view.resize(1200, 800)
    view.show()
    start = time.perf_counter()
    model.set_source(cache)
    app.processEvents()
    first_paint = time.perf_counter() - start
    generator = random.Random(11)
    jumps = []
    for _ in range(100):
        target = model.index(generator.randrange(0, rows), 0)
        start = time.perf_counter()
        view.scrollTo(target)
        view.viewport().repaint()
        app.processEvents()
        jumps.append(time.perf_counter() - start)
    model.beginResetModel()  # detach without closing the cache the caller owns
    model._cache = None  # noqa: SLF001 (benchmark-only detach)
    model.endResetModel()
    view.close()
    return {
        "qt_first_paint_ms": round(first_paint * 1000, 3),
        "qt_jump_repaint_ms_p50": round(statistics.median(jumps) * 1000, 3),
        "qt_jump_repaint_ms_p95": round(percentile(jumps, 0.95) * 1000, 3),
    }


def machine() -> dict[str, object]:
    import openpyxl
    import pyarrow
    import PySide6

    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    return {
        "date": dt.date.today().isoformat(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "memory_gib": round(memory / 1024**3, 1),
        "python": platform.python_version(),
        "pyarrow": pyarrow.__version__,
        "openpyxl": openpyxl.__version__,
        "pyside6": PySide6.__version__,
    }


def markdown(info: dict[str, object], results: list[dict[str, object]]) -> str:
    lines = [
        f"# P2 dataset benchmark — {info['date']}",
        "",
        "Generated by `scripts/benchmark_p2_import.py`; numbers are single runs on the machine "
        "below, not averages across machines. Each workload ran in a fresh process.",
        "",
        "| Machine | Value |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in info.items()],
        "",
        "| Measure | "
        + " | ".join(f"{r['kind'].upper()} {r['rows']:,} rows" for r in results)
        + " |",
        "|---|" + "---|" * len(results),
    ]
    keys = [k for k in results[0] if k not in ("kind", "rows")]
    for key in keys:
        values = []
        for r in results:
            value = r.get(key, "—")
            values.append(f"{value:.3f}" if isinstance(value, float) else str(value))
        lines.append(f"| {key} | " + " | ".join(values) + " |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "docs/testing/benchmarks")
    parser.add_argument("--child", nargs=2, metavar=("KIND", "ROWS"))
    args = parser.parse_args()
    if args.child:
        print(json.dumps(run_workload(args.child[0], int(args.child[1]))))
        return 0
    results = []
    for kind, rows in WORKLOADS:
        print(f"running {kind} {rows:,} rows …", flush=True)
        completed = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--child", kind, str(rows)],
            capture_output=True,
            text=True,
            timeout=1800,
            check=False,
        )
        if completed.returncode != 0:
            print(completed.stderr, file=sys.stderr)
            return completed.returncode
        results.append(json.loads(completed.stdout.strip().splitlines()[-1]))
    info = machine()
    args.output.mkdir(parents=True, exist_ok=True)
    stem = f"P2_dataset_benchmark_{info['date']}"
    (args.output / f"{stem}.json").write_text(
        json.dumps({"machine": info, "results": results}, indent=2) + "\n", encoding="utf-8"
    )
    (args.output / f"{stem}.md").write_text(markdown(info, results), encoding="utf-8")
    print(markdown(info, results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

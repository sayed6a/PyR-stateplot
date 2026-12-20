"""P7 comparison: the same workflow measured in the Qt shell and in the Tauri spike.

Both shells use the same Python services, the same generated projects and real windows on the
display. Every measurement starts a fresh process. Start-up is measured from the moment the
process is launched, by the same clock, and the two shells take turns.

Build the benchmark version of the spike first (apps/desktop_tauri_spike/README.md), leave the
windows visible and the computer alone while it runs, then:

    uv run python scripts/benchmark_p7_shells.py --output docs/testing/benchmarks

Memory is the "physical footprint" that macOS shows in Activity Monitor, summed over a shell's
processes. WebKit's helper processes are not children of the Tauri application, so they are
found by comparing the process list before and after; close other programs that use WebKit.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "src"))

TAURI = (
    REPO_ROOT / "apps/desktop_tauri_spike/src-tauri/target/release/bundle/macos"
    "/PyR stateplot Tauri spike.app/Contents/MacOS/pyr-stateplot-tauri-spike"
)
JUMPS = 200
LIMIT_SECONDS = 240


# ---------------------------------------------------------------- Qt, in a child process
def qt_child(scenario: str, project: str) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QAbstractItemView, QApplication

    from pyr_stateplot.bootstrap.app_config import load_config
    from pyr_stateplot.bootstrap.services import create_dataset_service, create_project_service
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt import background
    from pyr_stateplot.presentation.qt.main import RuntimeProbe
    from pyr_stateplot.presentation.qt.main_window import MainWindow

    def mark(name: str, value: object = None) -> None:
        print(json.dumps({"mark": name, "value": value, "time": time.time()}), flush=True)

    app = QApplication([])
    window = MainWindow(create_project_service(), create_dataset_service())
    window.ask_unsaved = lambda _what: "discard"
    window.resize(1200, 800)

    def until(test, what: str, seconds: float = 60) -> None:
        end = time.perf_counter() + seconds
        while not test():
            if time.perf_counter() > end:
                raise TimeoutError(what)
            app.processEvents()
            time.sleep(0.0005)

    def graph_ms(begin) -> None:
        start = time.perf_counter()
        assert begin()
        until(lambda: not window.graph_panel.busy, "the graph")
        assert not window.graph_panel.image.pixmap().isNull()
        window.graph_panel.image.repaint()
        mark("graph_ms", (time.perf_counter() - start) * 1000)

    shown: list[str] = []
    probe = RuntimeProbe()
    probe.finished.connect(lambda text, _ok: shown.append(text))
    if scenario == "startup":
        probe.start(load_config())  # before the window is shown, as in the application
    window.show()
    until(window.windowHandle().isExposed, "the window")
    app.processEvents()
    if scenario == "startup":
        mark("window_interactive")
        until(lambda: shown, "R")
        mark("environment_shown")
    elif scenario == "grid":
        assert window.open_project_at(Path(project))
        view = window.table_view
        model, rows = view.model(), view.model().rowCount()
        view.viewport().repaint()
        app.processEvents()
        mark("first_rows")
        generator = random.Random(7)
        jumps = []
        for _ in range(JUMPS):
            index = model.index(generator.randrange(0, rows - 100), 0)
            start = time.perf_counter()
            view.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtTop)
            view.viewport().repaint()
            jumps.append((time.perf_counter() - start) * 1000)
            app.processEvents()
        mark("jump_laid_out_ms", jumps)
        bar = view.verticalScrollBar()
        bar.setValue(0)
        steps = []
        for _ in range(300):
            start = time.perf_counter()
            bar.setValue(bar.value() + 5)
            view.viewport().repaint()
            steps.append((time.perf_counter() - start) * 1000)
            app.processEvents()
        mark("scroll_step_ms", steps)
        version = window._datasets.list_datasets(window.session)[0]
        ids = {c.name: c.column_id for c in version.columns}
        graph_ms(
            lambda: window.new_graph_from_dataset(ids["group"], ids["response"], GraphType.STRIP)
        )
    elif scenario == "analysis":
        assert window.open_project_at(Path(project))
        app.processEvents()
        mark("project_ready")
        session, service = window.session, window._analyses
        [info] = window._experiments.list_experiments(session)
        [mapping] = window._experiments.mappings(session, info.experiment_id)

        def work(progress, cancel):
            plan = service.plan_one_way_anova(
                session,
                info.experiment_id,
                mapping.mapping.dataset_version_id,
                variance_model="equal",
            )
            return service.run(session, plan, progress=progress, cancel=cancel)

        for _ in range(5):
            finished: list[object] = []
            ticks = [time.perf_counter()]
            timer = QTimer()
            timer.setInterval(5)
            timer.timeout.connect(lambda t=ticks: t.append(time.perf_counter()))
            timer.start()
            start = time.perf_counter()
            task = background.BackgroundTask(work)
            task.signals.succeeded.connect(finished.append)
            task.signals.failed.connect(finished.append)
            background.start(task)
            until(lambda f=finished: f, "a result")
            window._analysis_finished(finished[0])
            window.repaint()
            app.processEvents()
            mark("analysis_ms", (time.perf_counter() - start) * 1000)
            seen = len(ticks)
            until(lambda t=ticks, n=seen: len(t) > n, "a timer tick")
            timer.stop()
            pauses = [b - a for a, b in zip(ticks, ticks[1:], strict=False)]
            mark("analysis_longest_pause_ms", max(pauses) * 1000)
        table = window.analysis_panel.tables["test"]
        mark("result", [table.item(0, c).text() for c in range(4)])
        graph_ms(lambda: window.new_graph_from_analysis(GraphType.MEAN_CI))
    mark("done")
    end = time.perf_counter() + (0 if scenario == "startup" else 3)
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.005)
    window.close()


# ----------------------------------------------------------------- running and measuring
def processes() -> dict[int, tuple[int, str]]:
    """pid -> (parent pid, command) of every process."""
    text = subprocess.run(
        ["/bin/ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True, check=True
    ).stdout
    found = {}
    for line in text.splitlines():
        pid, parent, command = line.split(None, 2)
        found[int(pid)] = (int(parent), command)
    return found


def webkit(table: dict[int, tuple[int, str]]) -> set[int]:
    return {pid for pid, (_, command) in table.items() if "com.apple.WebKit" in command}


def descendants(root: int, table: dict[int, tuple[int, str]]) -> set[int]:
    found = {root}
    while more := {p for p, (parent, _) in table.items() if parent in found} - found:
        found |= more
    return found


UNITS = {"K": 1 / 1024, "M": 1, "G": 1024, "B": 1 / 1024**2}


def footprints_mib(pids: set[int]) -> dict[int, float]:
    """top reports the physical footprint of any process without special rights."""
    text = subprocess.run(
        ["/usr/bin/top", "-l", "1", "-stats", "pid,mem"], capture_output=True, text=True, check=True
    ).stdout
    found = {}
    for pid, amount, unit in re.findall(r"^(\d+)\*?\s+(\d+)([KMGB])", text, re.MULTILINE):
        if int(pid) in pids:
            found[int(pid)] = int(amount) * UNITS[unit]
    return found


def memory(root: int, webkit_before: set[int]) -> dict[str, float]:
    table = processes()
    mine = descendants(root, table) | (webkit(table) - webkit_before)
    by_name: dict[str, float] = {}
    for pid, amount in footprints_mib(mine).items():
        command = Path(table[pid][1]).name if pid in table else "?"
        name = "python" if "python" in command.lower() else command
        by_name[name] = by_name.get(name, 0) + amount
    return {"total": sum(by_name.values()), **by_name}


def run(shell: str, scenario: str, project: str = "", on_mark=None) -> dict[str, object]:
    """Marks of one fresh process, repeated if its window was covered meanwhile."""
    for _ in range(3):
        marks = run_once(shell, scenario, project, on_mark)
        if "visibility" not in marks:
            return marks
        print(f"{shell} {scenario}: the window was covered; trying again", flush=True)
        time.sleep(5)
    raise RuntimeError("the window keeps being covered; leave it in front while this runs")


def run_once(shell: str, scenario: str, project: str, on_mark) -> dict[str, object]:
    """Marks of one fresh process; each is a list of (seconds since launch, value)."""
    environment = dict(os.environ)
    if shell == "qt":
        command = [sys.executable, str(Path(__file__).resolve()), "--child", scenario, project]
        environment.pop("QT_QPA_PLATFORM", None)
    else:
        command = [str(TAURI), *(["--project", project] if project else [])]
        environment["PYR_BENCH_SCENARIO"] = scenario
    before = webkit(processes())
    launched = time.time()
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=environment
    )
    marks: dict[str, list] = {}
    stop = time.time() + LIMIT_SECONDS
    try:
        for line in process.stdout:
            if time.time() > stop:
                raise TimeoutError(f"{shell} {scenario}")
            message = json.loads(line)
            name = message["mark"]
            marks.setdefault(name, []).append((message["time"] - launched, message["value"]))
            if on_mark is not None:
                on_mark(name, process.pid)
            if name == "failed":
                raise RuntimeError(f"{shell} {scenario}: {message['value']}")
            if name == "done" and scenario != "startup":
                marks["memory"] = memory(process.pid, before)
        code = process.wait(timeout=30)
    finally:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        process.wait()
        process.stdout.close()
    if code != 0 or "done" not in marks:
        raise RuntimeError(f"{shell} {scenario} ended with {code}: {sorted(marks)}")
    return marks


def power() -> dict[str, str]:
    """Low Power Mode slows the processor and halves WebKit's frame rate."""
    if sys.platform != "darwin":
        return {}

    def pmset(*arguments: str) -> str:
        return subprocess.run(
            ["/usr/bin/pmset", *arguments], capture_output=True, text=True, check=True
        ).stdout

    source = re.search(r"'(.+?)'", pmset("-g", "batt"))
    low = re.search(r"lowpowermode\s+(\d)", pmset("-g"))
    return {
        "power_source": source.group(1) if source else "unknown",
        "low_power_mode": {"1": "on", "0": "off"}.get(low.group(1), "?") if low else "unknown",
    }


def summary(values: list[float]) -> dict[str, float]:
    from scripts.benchmark_p2_import import percentile  # not at the top: Qt's child would load it

    return {
        "p50": round(statistics.median(values), 2),
        "p95": round(percentile(values, 0.95), 2),
        "max": round(max(values), 2),
        "n": len(values),
    }


def at(marks: dict, name: str) -> float:
    return marks[name][0][0]


def values(marks: dict, name: str) -> list[float]:
    """Every value of a mark, whether it was sent as one list or one at a time."""
    found = [value for _, value in marks[name]]
    return found[0] if isinstance(found[0], list) else found


def lifecycle(project: str) -> dict[str, object]:
    """What happens to the Python backend when the window is killed, or the backend is."""
    process = subprocess.Popen(
        [str(TAURI), "--project", project], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(4)
    children = descendants(process.pid, processes()) - {process.pid}
    os.kill(process.pid, signal.SIGKILL)
    process.wait()
    killed, left = time.time(), children
    while left and time.time() - killed < 20:
        time.sleep(0.05)
        left = children & set(processes())
    result: dict[str, object] = {
        "children_when_killed": len(children),
        "children_left_after_kill": len(left),
        "seconds_until_they_ended": round(time.time() - killed, 2),
    }

    def kill_backend(name: str, pid: int) -> None:
        if name == "ready_for_crash":
            for child in descendants(pid, processes()) - {pid}:
                os.kill(child, signal.SIGKILL)

    marks = run("tauri", "crash", project, kill_backend)
    result["crash_message"] = values(marks, "crash_shown")[0]
    result["message_after_restart"] = values(marks, "restarted_alert")[0]
    result["footer_after_restart"] = values(marks, "restarted_footer")[0]
    result["restart_to_data_ms"] = round(values(marks, "restarted_ms")[0])
    result["permissions"] = run("tauri", "permissions", project)["permissions"][0][1]
    return result


def measure(folder: Path, repeats: int) -> dict[str, object]:
    from tests.fixtures.demo import create_large_project, create_reference_project

    reference = folder / "Reference"
    create_reference_project(reference, REPO_ROOT / "prototype_data/reference_groups.csv")
    large = {}
    for rows in (100_000, 1_000_000):
        large[rows] = folder / f"{rows}"
        create_large_project(large[rows], rows)

    results: dict[str, dict] = {"qt": {}, "tauri": {}}
    starts: dict[str, list] = {"qt": [], "tauri": []}
    print("start-up …", flush=True)
    for number in range(repeats + 1):  # the first of each is reported on its own
        for shell in ("qt", "tauri") if number % 2 else ("tauri", "qt"):
            starts[shell].append(run(shell, "startup"))
            time.sleep(0.5)
    for shell, runs in starts.items():
        for name in ("window_interactive", "environment_shown"):
            seconds = [at(marks, name) for marks in runs]
            results[shell][f"launch_to_{name}_s"] = {
                "first": round(seconds[0], 2),
                **summary(seconds[1:]),
            }

    for shell in ("qt", "tauri"):
        print(f"{shell}: analysis …", flush=True)
        opened, analysed, pauses, graphs, memories = [], [], [], [], []
        for number in range(3):
            copy = folder / f"{shell}-{number}"
            subprocess.run(["/bin/cp", "-R", str(reference), str(copy)], check=True)
            marks = run(shell, "analysis", str(copy))
            opened.append(at(marks, "project_ready"))
            analysed += values(marks, "analysis_ms")
            pauses += values(marks, "analysis_longest_pause_ms")
            graphs += values(marks, "graph_ms")
            memories.append(marks["memory"])
            results[shell]["result_shown"] = values(marks, "result")[:4]
        results[shell] |= {
            "launch_to_project_shown_s": summary(opened),
            "analysis_ms": summary(analysed),
            "analysis_longest_pause_ms": summary(pauses),
            "result_graph_ms": summary(graphs),
            "memory_after_analysis_mib": memories[-1],
        }
        for rows, project in large.items():
            print(f"{shell}: {rows:,} rows …", flush=True)
            marks = run(shell, "grid", str(project))
            section: dict[str, object] = {
                "launch_to_first_rows_s": round(at(marks, "first_rows"), 2),
                "graph_ms": round(values(marks, "graph_ms")[0]),
                "memory_mib": marks["memory"],
            }
            for name in (
                "jump_laid_out_ms", "jump_frame_ms", "rows_round_trip_ms", "scroll_step_ms",
                "scroll_frame_gap_ms",
            ):  # fmt: skip
                if name in marks:
                    section[name] = summary(values(marks, name))
            for name in ("scroll_frames_still_loading", "rows_in_page"):
                if name in marks:
                    section[name] = values(marks, name)[0]
            results[shell][f"grid_{rows}"] = section
    print("tauri: lifecycle and permissions …", flush=True)
    results["tauri"]["lifecycle"] = lifecycle(str(reference))
    return results


def rows_of(data: dict, prefix: str = "") -> list[tuple[str, str]]:
    found = []
    for key, value in data.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict) and not {"p50", "total"} & set(value):
            found += rows_of(value, f"{name} / ")
        elif isinstance(value, dict):
            found.append((name, ", ".join(f"{k} {round(v, 2)}" for k, v in value.items())))
        else:
            found.append((name, str(value)))
    return found


def markdown(info: dict[str, object], results: dict[str, dict]) -> str:
    lines = [
        f"# P7 desktop shell comparison — {info['date']}",
        "",
        "Generated by `scripts/benchmark_p7_shells.py`: the Qt shell and the Tauri spike on the "
        "same machine, with the same Python core, projects and workflow, in real windows. "
        "What the numbers do and do not compare is explained in "
        "`docs/testing/P7_SHELL_COMPARISON.md`.",
        "",
        "| Machine | Value |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in info.items()],
    ]
    sides = {shell: dict(rows_of(results[shell])) for shell in ("qt", "tauri")}
    names = list(sides["qt"]) + [n for n in sides["tauri"] if n not in sides["qt"]]
    lines += ["", "| Measure | Qt | Tauri |", "|---|---|---|"]
    for name in names:
        left, right = (sides[s].get(name, "—").replace("|", "\\|") for s in ("qt", "tauri"))
        lines.append(f"| {name} | {left} | {right} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "docs/testing/benchmarks")
    parser.add_argument("--repeats", type=int, default=10, help="start-ups of each shell")
    parser.add_argument("--child", nargs=2, metavar=("SCENARIO", "PROJECT"))
    args = parser.parse_args()
    if args.child:
        qt_child(*args.child)
        return 0
    if not TAURI.is_file():
        parser.error(f"build the benchmark version of the spike first: {TAURI}")
    with tempfile.TemporaryDirectory() as tmp:
        results = measure(Path(tmp).resolve(), args.repeats)
    from scripts.benchmark_p2_import import machine

    info = machine() | power()
    args.output.mkdir(parents=True, exist_ok=True)
    stem = args.output / f"P7_shell_benchmark_{info['date']}"
    stem.with_suffix(".json").write_text(
        json.dumps({"machine": info, "results": results}, indent=2) + "\n", encoding="utf-8"
    )
    text = markdown(info, results)
    stem.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

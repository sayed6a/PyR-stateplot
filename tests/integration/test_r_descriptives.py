"""Real R: descriptive statistics (M5 slice 5, ADR-024).

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

References, independent of the R script and of the engine's own consistency check: NumPy
``mean``, ``std(ddof=1)``, ``quantile`` (linear, the same definition as R type 7) and SciPy
``stats.t.interval``; for the reference dataset, the values in PRD v1.1 section 12.3.

Tolerances, fixed before any comparison: counts, minimum and maximum exact; every other
statistic relative 1e-10, or absolute 1e-12 times the largest value when that is larger (a mean
near zero has no relative accuracy).
"""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.domain.analysis import ExecutionStatus, FailureKind
from pyr_stateplot.domain.descriptives import (
    DescriptivesConfiguration,
    DescriptivesInput,
    Series,
    SeriesKind,
)
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.data_files import REFERENCE_CSV

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")


def _values(seed, n, *, centre=0.0, spread=1.0, digits=6):
    rng = random.Random(seed)
    return [round(rng.gauss(centre, spread), digits) for _ in range(n)]


DATA = {
    "two": [1.5, 4.0],
    "three_equal": [2.2, 2.2, 2.2],
    "even": _values(1, 8),
    "odd": _values(2, 11, centre=-40, spread=7),
    "ties": _values(3, 30, digits=0),
    "skewed": [round(2 ** (5 * abs(v)), 4) for v in _values(4, 60)],
    "large_offset": _values(5, 25, centre=1e6),
    "small_numbers": [v * 1e-12 for v in _values(6, 12)],
    "thousand": _values(7, 1000, centre=3),
}


def _run(tmp_path, series, *, alpha=0.05, units=None):
    config = DescriptivesConfiguration(
        "e", "d", "m", "cu", "independent_groups", (("cy", "yield"),),
        (("group", "cg", tuple(s.label for s in series)),),
        tuple((s.label, s.kind) for s in series), alpha=alpha,
    )  # fmt: skip
    data = DescriptivesInput(tuple(series), units or sum(len(s.values) for s in series))
    engine = REngine(Path(REAL_RSCRIPT))
    return engine.run_descriptives(config, data, tmp_path, request_id="r", analysis_id="a/1")


def _series(label, values):
    return Series(label, SeriesKind.GROUP, tuple(f"{label}{i}" for i in range(len(values))),
                  tuple(values))  # fmt: skip


def _assert_matches(summary, values, alpha):
    x = np.array(values)
    n = len(x)
    near = {"rel": 1e-10, "abs": 1e-12 * float(np.abs(x).max())}
    assert summary.n == n
    assert (summary.minimum, summary.maximum) == (x.min(), x.max())
    assert summary.mean == pytest.approx(x.mean(), **near)
    for name, q in (("q1", 0.25), ("median", 0.5), ("q3", 0.75)):
        assert getattr(summary, name) == pytest.approx(np.quantile(x, q), **near)
    if n < 2:
        assert summary.sd is summary.ci_lower is summary.ci_upper is None
        return
    sd = x.std(ddof=1)
    assert summary.sd == pytest.approx(sd, **near)
    if sd > near["abs"]:
        low, high = stats.t.interval(1 - alpha, n - 1, loc=x.mean(), scale=sd / np.sqrt(n))
        assert summary.ci_lower == pytest.approx(low, **near)
        assert summary.ci_upper == pytest.approx(high, **near)


@pytest.mark.parametrize("alpha", [0.05, 0.01])
def test_every_statistic_matches_numpy_and_scipy(tmp_path, alpha):
    outcome = _run(tmp_path, [_series(k, v) for k, v in DATA.items()], alpha=alpha)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    assert outcome.result.conf_level == 1 - alpha
    for summary, (label, values) in zip(outcome.result.series, DATA.items(), strict=True):
        assert summary.label == label and summary.missing == 0
        _assert_matches(summary, values, alpha)


def test_reference_dataset_gives_the_specified_values(tmp_path):
    """PRD v1.1 section 12.3: n 6; means 10, 15 and 19; SD 1.414214."""
    with REFERENCE_CSV.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    group, value = list(rows[0])[1], list(rows[0])[2]
    expected = {"Control": 10, "Treatment_A": 15, "Treatment_B": 19}
    series = [_series(g, [float(r[value]) for r in rows if r[group] == g]) for g in expected]
    outcome = _run(tmp_path, series)
    assert outcome.result.independent_units == 18
    for summary, mean in zip(outcome.result.series, expected.values(), strict=True):
        assert (summary.n, summary.mean) == (6, pytest.approx(mean, rel=1e-12))
        assert summary.sd == pytest.approx(1.414214, abs=5e-7)


def test_missing_single_and_empty_series_give_nulls_not_zeros(tmp_path):
    series = [
        _series("some", [1.0, None, 4.0, None]), _series("one", [None, 7.5]),
        _series("none", [None, None]), _series("no units", []),
    ]  # fmt: skip
    outcome = _run(tmp_path, series)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    some, one, none, empty = outcome.result.series
    assert (some.n, some.missing, some.mean) == (2, 2, 2.5)
    assert (one.n, one.missing, one.mean, one.median) == (1, 1, 7.5, 7.5)
    assert one.sd is None and one.ci_lower is None
    for s, missing in ((none, 2), (empty, 0)):
        assert (s.n, s.missing) == (0, missing)
        assert {s.mean, s.sd, s.median, s.q1, s.q3, s.minimum, s.maximum, s.ci_upper} == {None}


def test_labels_with_any_text_survive(tmp_path):
    labels = ["a,b", 'quote " “x”', "Tiếng Việt × µg", "NA", " lead", "1"]
    outcome = _run(tmp_path, [_series(label, [1.0, 2.0 + i]) for i, label in enumerate(labels)])
    assert [s.label for s in outcome.result.series] == labels
    assert [s.maximum for s in outcome.result.series] == [2.0 + i for i in range(6)]


def test_one_series_is_still_a_list(tmp_path):
    outcome = _run(tmp_path, [_series("only", [1.0, 2.0])])
    assert outcome.status is ExecutionStatus.COMPLETED and len(outcome.result.series) == 1


def test_overflow_stops_with_a_reason_instead_of_an_infinite_sd(tmp_path):
    outcome = _run(tmp_path, [_series("huge", [1e308, -1e308, 1e308])])
    assert outcome.status is ExecutionStatus.FAILED and outcome.result is None
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert "not a finite number" in outcome.message


def test_inconsistent_input_is_refused_before_r_runs(tmp_path):
    bad = Series("a", SeriesKind.GROUP, ("u1",), (1.0, 2.0))
    outcome = _run(tmp_path, [bad])
    assert outcome.failure_kind is FailureKind.INVALID_DATASET
    assert not (tmp_path / "input.csv").exists()
    assert _run(tmp_path, [_series("a", [None])]).failure_kind is FailureKind.INVALID_DATASET


def test_values_reach_r_exactly_and_the_request_holds_no_data(tmp_path):
    _run(tmp_path, [_series("a", [0.1, None])])
    lines = (tmp_path / "input.csv").read_text(encoding="utf-8").splitlines()
    assert lines == ["unit_id,series,value", f"a0,1,{(0.1).hex()}", "a1,1,"]
    request = json.loads((tmp_path / "request.json").read_text(encoding="utf-8"))
    assert request["settings"] == {"alpha": 0.05, "labels": ["a"], "kinds": ["group"]}

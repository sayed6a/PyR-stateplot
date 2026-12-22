"""Real R: two-way ANOVA against independent references (M5 slice 2, ADR-021).

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

References (``tests/fixtures/two_way_reference.py``), written independently of the R script:

* Type III sums of squares from linear hypotheses on the cell means (no model matrix, no
  coding of factors); Type II from nested least-squares fits with NumPy; for balanced data
  also the textbook closed forms, where both types must agree.
* F p-values from SciPy ``f``; partial eta squared intervals from SciPy ``ncf`` and
  ``brentq``; Brown-Forsythe from ``levene(center="median")``; Shapiro-Wilk of the
  deviations from the cell means (the full model's residuals); cell intervals from ``t``.

Tolerances, fixed before any comparison:

* Counts and degrees of freedom: exact.
* Sums of squares, mean squares, F, partial eta squared, cell means, SDs and t intervals:
  relative 1e-9 (two different least-squares algorithms), with an absolute floor of
  1e-10 x the residual sum of squares for terms whose sum of squares is near zero.
* p-values: relative 1e-9.
* Partial eta squared intervals: absolute 1e-7 (two root-finders, each to about 1e-12 in
  the noncentrality, then transformed).
* Brown-Forsythe F and p: relative 1e-9. Shapiro-Wilk: W absolute 1e-6, p absolute 1e-4.
"""

from __future__ import annotations

import json
import math
import random
import subprocess
from importlib import resources
from pathlib import Path

import pytest

from pyr_stateplot.domain.analysis import ExecutionStatus, FailureKind
from pyr_stateplot.domain.two_way import (
    SumsOfSquares,
    TwoWayConfiguration,
    TwoWayInput,
)
from pyr_stateplot.infrastructure.statistics.r_engine import (
    SCRIPT_PACKAGE,
    TWO_WAY_SCRIPT,
    REngine,
)
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.two_way_reference import Cells, balanced_ss, reference

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")

REL = 1e-9
ETA_ABS = 1e-7


def close(a: float, b: float, rel: float = REL, floor: float = 0.0) -> bool:
    return math.isclose(a, b, rel_tol=rel, abs_tol=max(floor, 1e-300))


def _cells(
    seed: int,
    levels_a: tuple[str, ...],
    levels_b: tuple[str, ...],
    sizes: list[int],
    *,
    effects: tuple[float, float, float] = (1.0, 0.5, 0.8),
    offset: float = 10.0,
) -> Cells:
    rng = random.Random(seed)
    values = {}
    for i, ((ia, la), (ib, lb)) in enumerate(
        (x, y) for x in enumerate(levels_a) for y in enumerate(levels_b)
    ):
        mean = offset + effects[0] * ia + effects[1] * ib + effects[2] * ia * ib
        values[(la, lb)] = [round(rng.gauss(mean, 1.0 + 0.3 * ia), 6) for _ in range(sizes[i])]
    return Cells(levels_a, levels_b, values)


DATA = {
    "balanced_2x2": _cells(1, ("ctrl", "drug"), ("dark", "light"), [5, 5, 5, 5]),
    "balanced_3x4": _cells(2, ("a1", "a2", "a3"), ("b1", "b2", "b3", "b4"), [3] * 12),
    "unbalanced_3x2": _cells(3, ("low", "mid", "high"), ("f", "m"), [7, 3, 5, 6, 2, 4]),
    "unbalanced_2x3_no_interaction": _cells(
        4, ("ctrl", "trt"), ("x", "y", "z"), [4, 6, 3, 8, 2, 5], effects=(2.0, 0.4, 0.0)
    ),
    "unbalanced_large_offset": _cells(5, ("p", "q"), ("r", "s"), [3, 9, 6, 2], offset=1.0e6),
}


def as_input(cells: Cells) -> TwoWayInput:
    a, b, y = cells.rows()
    return TwoWayInput(tuple(f"U{i}" for i in range(len(y))), tuple(a), tuple(b), tuple(y))


def configuration(cells: Cells, ss: SumsOfSquares, alpha: float = 0.05) -> TwoWayConfiguration:
    return TwoWayConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_a="A",
        factor_a_column_id="ca",
        levels_a=cells.levels_a,
        factor_b="B",
        factor_b_column_id="cb",
        levels_b=cells.levels_b,
        outcome_column_id="co",
        alpha=alpha,
        sums_of_squares=ss,
    )


def run(tmp_path, cells: Cells, ss: SumsOfSquares, alpha: float = 0.05, data=None):
    work = tmp_path / f"run-{len(list(tmp_path.iterdir()))}"
    work.mkdir()
    return REngine(Path(REAL_RSCRIPT)).run_two_way_anova(
        configuration(cells, ss, alpha),
        data or as_input(cells),
        work,
        request_id="r",
        analysis_id="a",
    )


def completed(outcome):
    assert outcome.status in (ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED_WITH_WARNINGS), (
        outcome.message
    )
    return outcome.result


# ------------------------------------------------------------------ references
@pytest.mark.parametrize("name", sorted(DATA))
@pytest.mark.parametrize("ss", list(SumsOfSquares))
def test_two_way_anova_matches_the_independent_reference(tmp_path, name, ss):
    cells = DATA[name]
    result = completed(run(tmp_path, cells, ss))
    ref = reference(cells, str(ss))
    df_res, rss, ms_res = ref["residual"]
    floor = 1e-10 * rss
    assert result.sums_of_squares is ss
    assert result.n_total == result.experimental_units == cells.n
    assert result.balanced == (len({len(v) for v in cells.values.values()}) == 1)
    assert result.residual.df == df_res
    assert close(result.residual.sum_sq, rss) and close(result.residual.mean_sq, ms_res)
    for term in result.terms:
        expected = ref["terms"][term.term]
        assert term.df == expected["df"]
        assert close(term.sum_sq, expected["sum_sq"], floor=floor), term
        assert close(term.mean_sq, expected["sum_sq"] / expected["df"], floor=floor)
        assert close(term.f, expected["f"], floor=floor / ms_res), term
        assert close(term.p_value, expected["p"]), term
        effect = result.effect(term.term)
        assert effect is not None and effect.name == "partial_eta_squared"
        assert close(effect.value, expected["eta"], floor=1e-10)
        low, high = expected["eta_ci"]
        assert abs(effect.ci_lower - low) < ETA_ABS and abs(effect.ci_upper - high) < ETA_ABS
        assert effect.conf_level == pytest.approx(0.95, abs=1e-15)
    for summary, (key, n, mean, sd, low, high) in zip(
        result.cell_summaries, ref["cells"], strict=True
    ):
        assert (summary.level_a, summary.level_b, summary.n) == (*key, n)
        assert close(summary.mean, mean) and close(summary.sd, sd)
        assert close(summary.ci_lower, low) and close(summary.ci_upper, high)
    diagnostics = {d.diagnostic_id: d for d in result.diagnostics}
    bf_f, bf_p = ref["brown_forsythe"]
    bf = diagnostics["brown_forsythe"]
    assert close(bf.statistic, bf_f) and close(bf.p_value, bf_p)
    assert bf.df == (len(cells.keys) - 1, cells.n - len(cells.keys))
    sw_w, sw_p = ref["shapiro"]
    sw = diagnostics["shapiro_wilk_residuals"]
    assert abs(sw.statistic - sw_w) < 1e-6 and abs(sw.p_value - sw_p) < 1e-4
    assert close(diagnostics["cell_sd_ratio"].statistic, ref["sd_ratio"])
    assert result.model["formula"] == "response ~ A + B + A:B"
    assert result.model["contrasts"] == (
        "contr.sum" if ss is SumsOfSquares.TYPE_III else "contr.treatment"
    )


@pytest.mark.parametrize("name", ["balanced_2x2", "balanced_3x4"])
def test_balanced_data_give_the_textbook_sums_of_squares_for_both_types(tmp_path, name):
    cells = DATA[name]
    textbook = balanced_ss(cells)
    for ss in SumsOfSquares:
        result = completed(run(tmp_path, cells, ss))
        for term in result.terms:
            assert close(term.sum_sq, textbook[term.term]), (ss, term)


def test_the_types_differ_on_unbalanced_data_but_share_the_interaction(tmp_path):
    cells = DATA["unbalanced_3x2"]
    two = completed(run(tmp_path, cells, SumsOfSquares.TYPE_II))
    three = completed(run(tmp_path, cells, SumsOfSquares.TYPE_III))
    assert not close(two.term("factor_a").sum_sq, three.term("factor_a").sum_sq, rel=1e-3)
    assert close(two.term("interaction").sum_sq, three.term("interaction").sum_sq)
    assert two.residual.df == three.residual.df  # two model fits: equal up to rounding
    assert close(two.residual.sum_sq, three.residual.sum_sq)
    assert close(two.residual.mean_sq, three.residual.mean_sq)


def test_level_order_does_not_change_the_tests(tmp_path):
    cells = DATA["unbalanced_3x2"]
    flipped = Cells(cells.levels_a[::-1], cells.levels_b[::-1], cells.values)
    for ss in SumsOfSquares:
        first = completed(run(tmp_path, cells, ss))
        second = completed(run(tmp_path, flipped, ss))
        for term in ("factor_a", "factor_b", "interaction"):
            assert close(first.term(term).f, second.term(term).f)
        assert [c.group for c in second.cell_summaries][0] == "high × m"


def test_alpha_sets_every_interval(tmp_path):
    cells = DATA["unbalanced_3x2"]
    result = completed(run(tmp_path, cells, SumsOfSquares.TYPE_II, alpha=0.1))
    ref = reference(cells, "type_ii", alpha=0.1)
    levels = [e.conf_level for e in result.effect_sizes]
    levels += [c.conf_level for c in result.cell_summaries]
    assert all(abs(x - 0.9) < 1e-15 for x in levels)
    low, high = ref["terms"]["factor_a"]["eta_ci"]
    assert abs(result.effect("factor_a").ci_lower - low) < ETA_ABS
    assert abs(result.effect("factor_a").ci_upper - high) < ETA_ABS


# -------------------------------------------------------------------- refusals
def test_a_combination_with_one_unit_fails_with_r_s_reason(tmp_path):
    cells = _cells(6, ("a", "b"), ("c", "d"), [3, 3, 1, 3])
    outcome = run(tmp_path, cells, SumsOfSquares.TYPE_II)
    assert outcome.status is ExecutionStatus.FAILED and outcome.result is None
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert "at least two experimental units" in outcome.message
    assert outcome.exit_code == 1


def test_no_variation_within_cells_fails(tmp_path):
    values = {("a", "c"): [1.0, 1.0], ("a", "d"): [2.0, 2.0], ("b", "c"): [3.0, 3.0]}
    values[("b", "d")] = [4.0, 4.0]
    cells = Cells(("a", "b"), ("c", "d"), values)
    outcome = run(tmp_path, cells, SumsOfSquares.TYPE_III)
    assert outcome.status is ExecutionStatus.FAILED
    assert "No variation within the combinations" in outcome.message


def test_brown_forsythe_is_not_computed_when_every_combination_has_two_units(tmp_path):
    cells = _cells(7, ("a", "b"), ("c", "d"), [2, 2, 2, 2])
    result = completed(run(tmp_path, cells, SumsOfSquares.TYPE_II))
    bf = next(d for d in result.diagnostics if d.diagnostic_id == "brown_forsythe")
    assert not bf.computed and bf.statistic is None and "two units" in bf.note
    assert result.residual.df == 4


def test_a_mismatched_input_is_refused_before_r_runs(tmp_path):
    cells = DATA["balanced_2x2"]
    data = as_input(cells)
    broken = TwoWayInput(data.unit_ids, data.levels_a, data.levels_b[:-1], data.values)
    outcome = run(tmp_path, cells, SumsOfSquares.TYPE_II, data=broken)
    assert outcome.failure_kind is FailureKind.INVALID_DATASET
    assert not any(tmp_path.glob("*/request.json"))


def test_an_unusable_request_exits_with_status_2(tmp_path):
    request = tmp_path / "request.json"
    request.write_text(
        json.dumps(
            {
                "protocol_version": "1.0",
                "request_id": "r",
                "analysis_id": "a",
                "operation": "one_way_anova",
                "input_data_path": "x",
                "output_path": "y",
                "settings": {},
            }
        ),
        encoding="utf-8",
    )
    with resources.as_file(resources.files(SCRIPT_PACKAGE) / TWO_WAY_SCRIPT) as script:
        completed_process = subprocess.run(  # noqa: S603
            [REAL_RSCRIPT, "--vanilla", str(script), str(request)],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    assert completed_process.returncode == 2
    assert "unsupported operation" in completed_process.stderr


@pytest.mark.parametrize(
    ("change", "needle"),
    [
        (lambda raw: raw["residual"].update(df=99), "residual degrees of freedom should be"),
        (lambda raw: raw["terms"][0].update(f=raw["terms"][0]["f"] * 2), "F of factor_a"),
        (lambda raw: raw.update(sums_of_squares="type_iii"), "not the type chosen"),
        (lambda raw: raw["cell_summaries"].reverse(), "do not follow the configured levels"),
    ],
)
def test_a_result_inconsistent_with_the_input_is_not_trusted(tmp_path, monkeypatch, change, needle):
    from pyr_stateplot.infrastructure.statistics import r_engine

    original = r_engine.two_way_response_from_json

    def tampered(raw):
        change(raw)
        return original(raw)

    monkeypatch.setattr(r_engine, "two_way_response_from_json", tampered)
    outcome = run(tmp_path, DATA["unbalanced_3x2"], SumsOfSquares.TYPE_II)
    assert outcome.status is ExecutionStatus.FAILED and outcome.result is None
    assert outcome.failure_kind is FailureKind.SCHEMA_INVALID
    assert needle in outcome.message

"""Real R: Kruskal-Wallis test with Dunn's comparisons and Holm's adjustment (M5 slice 3,
ADR-022).

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

References, written in this module independently of the R script:

* H (tie-corrected) and its chi-squared p-value: SciPy ``stats.kruskal``;
* mean ranks and the tie correction: SciPy ``rankdata`` and NumPy ``unique``;
* Dunn's z and two-sided p: the textbook formula with NumPy and SciPy ``norm``;
* Holm: a vectorised step-down (cumulative maximum over the sorted p-values), written apart
  from both R's ``p.adjust`` and the domain's checking function;
* medians and quartiles: NumPy ``percentile(method="linear")`` (R's type 7);
* the exact p-value: every assignment of the ranks to groups of the observed sizes listed
  one by one with ``itertools.combinations`` and H compared in floating point (the R script
  builds the distribution by dynamic programming over whole-number statistics), and the
  number of assignments from ``math.comb``.

Tolerances, fixed before any comparison: counts, df and the order of the pairs exact; the
exact p-value as a count of assignments exact (H compared with a relative margin of 1e-12,
far below the gap between distinct values of H for these sizes); H, p-values, z, mean
ranks, the tie correction and epsilon squared relative 1e-12 (absolute 1e-300 for p-values
that underflow); medians and quartiles relative 1e-12.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import math
import random
import subprocess
from importlib import resources
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.domain.analysis import AnovaInput, ExecutionStatus, FailureKind
from pyr_stateplot.domain.kruskal_wallis import (
    KruskalWallisConfiguration,
    assignments,
    check_kw_consistency,
    exact_p_available,
)
from pyr_stateplot.infrastructure.statistics.r_engine import (
    KRUSKAL_WALLIS_SCRIPT,
    SCRIPT_PACKAGE,
    REngine,
)
from tests.fixtures.analysis import REAL_RSCRIPT

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
REL = 1e-12


def _groups(seed, sizes, shifts=None, *, digits=6, offset=10.0):
    rng = random.Random(seed)
    shifts = shifts or {}
    return {
        g: [round(offset + shifts.get(g, 0.0) + rng.gauss(0, 1), digits) for _ in range(n)]
        for g, n in sizes.items()
    }


DATA = {
    "no_ties": _groups(1, {"ctrl": 6, "a": 5, "b": 7}, {"b": 1.5}),
    "many_ties": _groups(2, {"ctrl": 8, "a": 6, "b": 9, "c": 5}, {"a": 1.0}, digits=0),
    "pairs_of_two": _groups(3, dict.fromkeys(("p", "q", "r", "s"), 2), {"s": 3.0}),
    "six_groups": _groups(4, {f"g{i}": 4 + i for i in range(6)}, {"g2": 1.2, "g5": -0.8}),
    "large_offset": _groups(5, {"x": 5, "y": 6, "z": 4}, {"z": 0.5}, offset=1.0e9),
    "strong_effect": _groups(6, {"lo": 30, "mid": 30, "hi": 30}, {"mid": 3, "hi": 6}),
    # exact p-values, with and without ties
    "small_ties": _groups(7, {"a": 4, "b": 4, "c": 3}, {"c": 1.5}, digits=0),
    "four_threes": _groups(8, dict.fromkeys(("w", "x", "y", "z"), 3), {"z": 1.0}),
}


def exact_reference(groups):
    """(count of assignments with H >= observed, number of assignments), by listing them."""
    names = list(groups)
    sizes = [len(groups[g]) for g in names]
    ranks = stats.rankdata(np.concatenate([np.asarray(groups[g], float) for g in names]))
    bounds = np.cumsum([0, *sizes])

    def statistic(sums):
        return sum(s * s / n for s, n in zip(sums, sizes, strict=True))

    observed = statistic([ranks[bounds[i] : bounds[i + 1]].sum() for i in range(len(names))])
    total = ranks.sum()
    at_least = listed = 0

    def place(remaining, i, sums):
        nonlocal at_least, listed
        if i == len(sizes) - 1:
            listed += 1
            if statistic([*sums, total - sum(sums)]) >= observed * (1 - 1e-12):
                at_least += 1
            return
        for chosen in itertools.combinations(remaining, sizes[i]):
            rest = tuple(x for x in remaining if x not in chosen)
            place(rest, i + 1, [*sums, sum(ranks[j] for j in chosen)])

    place(tuple(range(len(ranks))), 0, [])
    assert listed == math.factorial(sum(sizes)) // math.prod(math.factorial(n) for n in sizes)
    return at_least, listed


def configuration(levels, alpha=0.05):
    return KruskalWallisConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_name="group",
        group_column_id="cg",
        outcome_column_id="co",
        levels=tuple(levels),
        reference_level=levels[0],
        alpha=alpha,
    )


def to_input(groups):
    labels = [g for g, v in groups.items() for _ in v]
    values = [float(x) for v in groups.values() for x in v]
    return AnovaInput(tuple(f"u{i}" for i in range(len(values))), tuple(labels), tuple(values))


@pytest.fixture(scope="module")
def engine():
    return REngine(Path(REAL_RSCRIPT))


def run(engine, tmp_path, groups, data=None):
    work = tmp_path / f"work-{len(list(tmp_path.iterdir()))}"
    work.mkdir()
    return engine.run_kruskal_wallis(
        configuration(list(groups)), data or to_input(groups), work,
        request_id="req", analysis_id="an/1",
    )  # fmt: skip


def holm_reference(p):
    p = np.asarray(p, dtype=float)
    order = np.argsort(p, kind="stable")
    m = len(p)
    stepped = np.minimum(1.0, (m - np.arange(m)) * p[order])
    adjusted = np.empty(m)
    adjusted[order] = np.maximum.accumulate(stepped)
    return adjusted


def reference(groups):
    names = list(groups)
    values = np.concatenate([np.asarray(groups[g], dtype=float) for g in names])
    ranks = stats.rankdata(values)
    n_total = len(values)
    _, ties = np.unique(values, return_counts=True)
    tie_sum = float(((ties**3) - ties).sum())
    variance = n_total * (n_total + 1) / 12 - tie_sum / (12 * (n_total - 1))
    sizes = {g: len(groups[g]) for g in names}
    bounds = np.cumsum([0, *sizes.values()])
    mean_rank = {g: ranks[bounds[i] : bounds[i + 1]].mean() for i, g in enumerate(names)}
    pairs = [(names[j], names[i]) for j in range(len(names)) for i in range(j + 1, len(names))]
    z = [
        (mean_rank[b] - mean_rank[a]) / np.sqrt(variance * (1 / sizes[a] + 1 / sizes[b]))
        for a, b in pairs
    ]
    p = [2 * stats.norm.sf(abs(x)) for x in z]
    kw = stats.kruskal(*(groups[g] for g in names))
    return {
        "h": kw.statistic,
        "p": kw.pvalue,
        "tie_correction": 1 - tie_sum / (n_total**3 - n_total),
        "tied": int(ties[ties > 1].sum()),
        "mean_rank": mean_rank,
        "pairs": pairs,
        "z": z,
        "p_unadjusted": p,
        "p_adjusted": holm_reference(p),
        "epsilon": kw.statistic / (n_total - 1),
    }


@pytest.mark.parametrize("name", list(DATA))
def test_matches_independent_references(engine, tmp_path, name):
    groups = DATA[name]
    ref = reference(groups)
    outcome = run(engine, tmp_path, groups)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    result = outcome.result
    test = result.test
    assert test.df == len(groups) - 1
    assert test.statistic == pytest.approx(ref["h"], rel=REL)
    assert test.p_chi_squared == pytest.approx(ref["p"], rel=REL, abs=1e-300)
    sizes = [len(v) for v in groups.values()]
    if exact_p_available(sizes):
        at_least, listed = exact_reference(groups)
        assert test.p_method == "exact_permutation" and test.p_value == test.p_exact
        assert test.exact_assignments == listed == assignments(sizes)
        assert round(test.p_exact * listed) == at_least
        assert test.p_exact == pytest.approx(at_least / listed, rel=1e-14)
    else:
        assert test.p_method == "chi_squared_approximation" and test.p_exact is None
        assert test.p_value == test.p_chi_squared and test.exact_assignments is None
    assert test.tie_correction == pytest.approx(ref["tie_correction"], rel=REL)
    assert test.tied_values == ref["tied"]
    assert result.effect("epsilon_squared").value == pytest.approx(ref["epsilon"], rel=REL)
    assert [(c.group_a, c.group_b) for c in result.comparisons] == ref["pairs"]
    for c, z, p, adj in zip(
        result.comparisons, ref["z"], ref["p_unadjusted"], ref["p_adjusted"], strict=True
    ):
        assert c.z == pytest.approx(z, rel=REL)
        assert c.p_unadjusted == pytest.approx(p, rel=REL, abs=1e-300)
        assert c.p_adjusted == pytest.approx(adj, rel=REL, abs=1e-300)
    for g in result.group_summaries:
        values = np.asarray(groups[g.group], dtype=float)
        q1, median, q3 = np.percentile(values, [25, 50, 75], method="linear")
        assert g.n == len(values)
        assert (g.q1, g.median, g.q3) == pytest.approx((q1, median, q3), rel=REL)
        assert (g.minimum, g.maximum) == (values.min(), values.max())
        assert g.mean_rank == pytest.approx(ref["mean_rank"][g.group], rel=REL)
    assert result.warnings == ()


def test_small_groups_and_ties_are_reported_as_diagnostics(engine, tmp_path):
    outcome = run(engine, tmp_path, DATA["pairs_of_two"])
    diagnostics = {d.diagnostic_id: d for d in outcome.result.diagnostics}
    assert diagnostics["smallest_group"].statistic == 2
    assert "Below 5: the exact p-value is reported" in diagnostics["smallest_group"].note
    ties = run(engine, tmp_path, DATA["many_ties"]).result
    tie = next(d for d in ties.diagnostics if d.diagnostic_id == "tie_correction")
    assert tie.statistic < 1 and "share their value" in tie.note


def test_level_order_changes_only_the_order_of_the_pairs(engine, tmp_path):
    groups = DATA["no_ties"]
    reordered = {g: groups[g] for g in ("b", "ctrl", "a")}
    first = run(engine, tmp_path, groups).result
    second = run(engine, tmp_path, reordered).result
    assert first.test == second.test
    by_pair = {frozenset((c.group_a, c.group_b)): c for c in first.comparisons}
    for c in second.comparisons:
        same = by_pair[frozenset((c.group_a, c.group_b))]
        sign = 1 if (same.group_a, same.group_b) == (c.group_a, c.group_b) else -1
        assert c.z == pytest.approx(sign * same.z, rel=REL)
        assert c.p_adjusted == pytest.approx(same.p_adjusted, rel=REL)


def test_identical_values_are_refused_by_r(engine, tmp_path):
    groups = {"a": [1.0, 1.0], "b": [1.0, 1.0, 1.0], "c": [1.0, 1.0]}
    outcome = run(engine, tmp_path, groups)
    assert outcome.status is ExecutionStatus.FAILED
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert "statistic is undefined" in outcome.message


def test_r_refuses_two_levels_and_wrong_procedures(tmp_path):
    """The script's own checks, behind the schema's (which already require three levels)."""
    groups = {"a": [1.0, 2.0, 3.0], "b": [2.0, 3.0, 4.0]}
    work = tmp_path / "direct"
    work.mkdir()
    rows = ["unit_id,group,response"] + [
        f"u{g}{i},{g},{float(v).hex()}" for g, vs in groups.items() for i, v in enumerate(vs)
    ]
    (work / "input.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    def call(settings):
        request = {
            "protocol_version": "1.0", "request_id": "r", "analysis_id": "a",
            "operation": "kruskal_wallis", "input_data_path": str(work / "input.csv"),
            "output_path": str(work / "out.json"), "settings": settings,
        }  # fmt: skip
        (work / "request.json").write_text(json.dumps(request), encoding="utf-8")
        with resources.as_file(resources.files(SCRIPT_PACKAGE) / KRUSKAL_WALLIS_SCRIPT) as s:
            done = subprocess.run(  # noqa: S603
                [REAL_RSCRIPT, "--vanilla", str(s), str(work / "request.json")],
                capture_output=True, text=True, check=False, timeout=60,
            )  # fmt: skip
        return done.returncode, json.loads((work / "out.json").read_text(encoding="utf-8"))

    code, out = call(
        {"levels": ["a", "b"], "alpha": 0.05, "posthoc": "dunn", "p_adjustment": "holm"}
    )
    assert code == 1 and "three distinct levels" in out["error"]["message"]
    groups["c"] = [5.0, 6.0]
    rows += [f"uc{i},c,{v.hex()}" for i, v in enumerate(groups["c"])]
    (work / "input.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    code, out = call(
        {"levels": ["a", "b", "c"], "alpha": 0.05, "posthoc": "dunn", "p_adjustment": "none"}
    )
    assert code == 1 and "Holm" in out["error"]["message"]


def test_a_tampered_result_is_refused(engine, tmp_path):
    groups = DATA["no_ties"]
    outcome = run(engine, tmp_path, groups)
    result, data = outcome.result, to_input(groups)
    config = configuration(list(groups))
    assert check_kw_consistency(config, data, result) == []
    first = result.comparisons[0]
    bonferroni = dataclasses.replace(first, p_adjusted=min(1.0, 3 * first.p_unadjusted))
    tampered = [
        dataclasses.replace(result, comparisons=(bonferroni, *result.comparisons[1:]))
        if bonferroni.p_adjusted != first.p_adjusted
        else None,
        dataclasses.replace(result, comparisons=result.comparisons[::-1]),
        dataclasses.replace(result, test=dataclasses.replace(result.test, df=result.test.df + 1)),
        dataclasses.replace(
            result,
            group_summaries=tuple(
                dataclasses.replace(g, mean_rank=g.mean_rank + 0.5) for g in result.group_summaries
            ),
        ),
        dataclasses.replace(
            result,
            effect_sizes=(dataclasses.replace(result.effect_sizes[0], value=0.5),),
        ),
    ]
    for bad in tampered:
        if bad is not None:
            assert check_kw_consistency(config, data, bad), bad


def test_the_exact_rule_at_its_limit(engine, tmp_path):
    """5,717,712 assignments (6, 6, 5): exact; 17,153,136 (6, 6, 6): chi-squared only."""
    at = run(engine, tmp_path, _groups(9, {"a": 6, "b": 6, "c": 5}, {"c": 0.7})).result.test
    assert at.p_method == "exact_permutation" and at.exact_assignments == 5717712
    over = run(engine, tmp_path, _groups(10, dict.fromkeys("abc", 6), {"c": 0.7})).result.test
    assert over.p_method == "chi_squared_approximation" and over.p_exact is None

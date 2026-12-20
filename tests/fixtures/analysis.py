"""Test helpers for P4: a fake ``Rscript`` executable and a canned protocol response.

The fake lets failure paths (timeouts, crashes, malformed output ...) be tested
deterministically. It is never used to check numerical results: those tests run
the real R (``tests/integration/test_r_reference.py``) and skip, reported as not
run, when R is unavailable.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

REAL_RSCRIPT = shutil.which("Rscript")

FAKE_RSCRIPT = """#!{python}
import json, os, sys, time
from pathlib import Path

here = Path(__file__).resolve().parent
mode = (here / "mode.txt").read_text().strip()
args = sys.argv[1:]
if args[:2] == ["--vanilla", "-e"]:
    if mode == "probe-crash":
        sys.exit(3)
    version = "4.4.0" if mode == "old-version" else "4.5.2"
    jsonlite = "MISSING" if mode == "no-jsonlite" else "2.0.0"
    print("R_VERSION\\t" + version)
    print("R_VERSION_STRING\\tR version " + version + " (fake)")
    print("PLATFORM\\tfake-platform")
    print("PACKAGE\\tjsonlite\\t" + jsonlite)
    print("PACKAGE\\tstats\\t" + version)
    print("LIBPATH\\t/fake/library")
    sys.exit(0)
request = json.loads(Path(args[2]).read_text())
(here / "seen.json").write_text(json.dumps(
    {{"args": args, "cwd": os.getcwd(), "env": sorted(os.environ)}}))
out = Path(request["output_path"])
if mode == "timeout":
    time.sleep(60)
if mode == "exit1":
    print("Error in something: boom", file=sys.stderr)
    sys.exit(1)
if mode == "no-memory":
    print("Error: cannot allocate vector of size 74.5 Gb", file=sys.stderr)
    sys.exit(1)
if mode == "killed":
    os.kill(os.getpid(), 9)
if mode == "exit2":
    print("Unusable request: missing fields", file=sys.stderr)
    sys.exit(2)
if mode == "no-output":
    sys.exit(0)
if mode == "malformed":
    out.write_text("{{not json")
    sys.exit(0)
response = json.loads((here / "template.json").read_text())
response["request_id"] = request["request_id"]
response["analysis_id"] = request["analysis_id"]
if mode == "schema":
    del response["test"]
if mode == "wrong-id":
    response["request_id"] = "someone-else"
if mode == "inconsistent":
    response["test"]["df_denominator"] = 99
if mode == "warning":
    response["warnings"] = ["a warning raised in R"]
if mode == "failed":
    for key in ("model", "sample_information", "test"):
        response.pop(key)
    response.update(status="failed", group_summaries=[], comparisons=[], diagnostics=[],
                    error={{"type": "simpleError", "message": "Empty group(s): Treatment_B"}})
if mode == "failed-memory":
    for key in ("model", "sample_information", "test"):
        response.pop(key)
    response.update(status="failed", group_summaries=[], comparisons=[], diagnostics=[],
                    error={{"type": "simpleError",
                            "message": "vector memory limit of 16.0 Gb reached"}})
out.write_text(json.dumps(response))
sys.exit(1 if mode in ("failed", "failed-memory", "exit-after-success") else 0)
"""


def reference_response() -> dict[str, Any]:
    """A protocol-1.0 response shaped like real R output for the reference fixture."""
    levels = ["Control", "Treatment_A", "Treatment_B"]
    means = {"Control": 10.0, "Treatment_A": 15.0, "Treatment_B": 19.0}
    pairs = [(0, 1), (0, 2), (1, 2)]
    p_adj = [5.472174280829467e-05, 3.926658231900859e-08, 0.0005321828247658589]
    return {
        "protocol_version": "1.0",
        "request_id": "",
        "analysis_id": "",
        "status": "completed",
        "method_id": "one_way_anova",
        "model": {
            "formula": "response ~ group",
            "fit": "stats::aov",
            "posthoc": "stats::TukeyHSD",
            "levels": levels,
            "conf_level": 0.95,
            "centring": 14.666666666666666,
            "variance_model": "equal",
        },
        "sample_information": {"n_total": 18, "experimental_units": 18, "group_count": 3},
        "test": {
            "statistic_name": "F",
            "test_name": "classical_f",
            "statistic": 61.0,
            "df_numerator": 2,
            "df_denominator": 15,
            "p_value": 6.2413737382227e-08,
            "sum_sq_between": 244.0,
            "sum_sq_within": 30.0,
            "mean_sq_between": 122.0,
            "mean_sq_within": 2.0,
        },
        "group_summaries": [
            {
                "group": g,
                "n": 6,
                "mean": means[g],
                "sd": 1.4142135623730951,
                "ci_lower": means[g] - 1.4841288,
                "ci_upper": means[g] + 1.4841288,
                "conf_level": 0.95,
            }
            for g in levels
        ],
        "comparisons": [
            {
                "group_a": levels[a],
                "group_b": levels[b],
                "estimate": means[levels[b]] - means[levels[a]],
                "ci_lower": means[levels[b]] - means[levels[a]] - 2.120825561,
                "ci_upper": means[levels[b]] - means[levels[a]] + 2.120825561,
                "p_adjusted": p,
                "conf_level": 0.95,
            }
            for (a, b), p in zip(pairs, p_adj, strict=True)
        ],
        "effect_sizes": [
            {
                "name": "eta_squared",
                "value": 244.0 / 274.0,
                "ci_lower": 0.6,
                "ci_upper": 0.95,
                "conf_level": 0.95,
                "basis": "sums of squares",
            },
            {
                "name": "omega_squared",
                "value": (244.0 - 2 * 2.0) / (274.0 + 2.0),
                "ci_lower": None,
                "ci_upper": None,
                "conf_level": 0.95,
                "basis": "sums of squares",
            },
        ],
        "diagnostics": [
            {
                "diagnostic_id": "group_sd_ratio",
                "label": "Largest / smallest group standard deviation",
                "computed": True,
                "statistic_name": "ratio",
                "statistic": 1.0,
                "df": [],
                "p_value": None,
                "note": "Review information only",
            }
        ],
        "warnings": [],
        "environment": {
            "engine": "R",
            "r_version": "4.5.2",
            "r_version_string": "R version 4.5.2 (fake)",
            "platform": "fake-platform",
            "packages": {"stats": "4.5.2", "jsonlite": "2.0.0"},
        },
    }


def make_fake_rscript(folder: Path, mode: str = "ok") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "Rscript"
    script.write_text(FAKE_RSCRIPT.format(python=sys.executable), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    (folder / "mode.txt").write_text(mode, encoding="utf-8")
    (folder / "template.json").write_text(json.dumps(reference_response()), encoding="utf-8")
    return script


def set_mode(script: Path, mode: str) -> None:
    (script.parent / "mode.txt").write_text(mode, encoding="utf-8")


def seen(script: Path) -> dict[str, Any]:
    return json.loads((script.parent / "seen.json").read_text(encoding="utf-8"))


FAKE_SUPPORTED = os.name == "posix"  # shebang executables


class StubEngine:
    """Stands in for R only where timing or failure recording is tested, never for numbers."""

    name = "R"

    def __init__(self, behaviour: str = "succeed", seconds: float = 0.0) -> None:
        self.behaviour = behaviour
        self.seconds = seconds

    def runtime_check(self, *, refresh: bool = False):  # noqa: ARG002
        from pyr_stateplot.domain.analysis import RuntimeCheck, RuntimeInfo

        return RuntimeCheck(True, None, "stub R", RuntimeInfo("R", "/stub/Rscript", "4.5.2"))

    def run_one_way_anova(self, config, data, workdir, *, request_id, analysis_id, cancel=None):  # noqa: ARG002
        import time

        from pyr_stateplot.domain.analysis import EngineOutcome, ExecutionStatus, FailureKind
        from pyr_stateplot.infrastructure.statistics.schemas import response_from_json

        runtime = self.runtime_check().runtime
        log = workdir / "stderr.log"
        log.write_text("stub engine log\n", encoding="utf-8")
        if self.behaviour == "raise":
            raise RuntimeError("engine crashed")
        if self.behaviour == "fail":
            return EngineOutcome(
                ExecutionStatus.FAILED, FailureKind.ANALYSIS_FAILED, "stub failure", None,
                runtime, 1, 0.01, {"stderr": log},
            )  # fmt: skip
        deadline = time.monotonic() + self.seconds
        while time.monotonic() < deadline:
            if cancel is not None and cancel():
                return EngineOutcome(
                    ExecutionStatus.CANCELLED, FailureKind.CANCELLED, "Cancelled by the user",
                    None, runtime, None, None, {"stderr": log},
                )  # fmt: skip
            time.sleep(0.02)
        result = response_from_json(reference_response()).to_result()
        return EngineOutcome(
            ExecutionStatus.COMPLETED, None, None, result, runtime, 0, self.seconds,
            {"stderr": log},
        )  # fmt: skip

    def run_comparison(self, config, data, workdir, *, request_id, analysis_id, cancel=None):
        """Canned comparison (sizes follow the input; the numbers are placeholders)."""
        from collections import Counter

        from pyr_stateplot.domain.analysis import EngineOutcome, ExecutionStatus
        from pyr_stateplot.infrastructure.statistics.comparison_schemas import (
            comparison_response_from_json,
        )

        outcome = self.run_one_way_anova(
            config, data, workdir, request_id=request_id, analysis_id=analysis_id, cancel=cancel
        )
        if outcome.status is not ExecutionStatus.COMPLETED:
            return outcome
        paired = config.paired
        n = len(data.pair_ids) if paired else len(data.values)
        sizes = {lv: n for lv in config.levels} if paired else Counter(data.groups)
        response = comparison_response(str(config.method), list(config.levels), sizes, paired)
        result = comparison_response_from_json(response).to_result()
        return EngineOutcome(
            ExecutionStatus.COMPLETED, None, None, result, outcome.runtime, 0, self.seconds,
            outcome.artifacts,
        )  # fmt: skip

    def run_two_way_anova(self, config, data, workdir, *, request_id, analysis_id, cancel=None):
        """Canned two-way result (sizes follow the input; the numbers are placeholders)."""
        from collections import Counter

        from pyr_stateplot.domain.analysis import EngineOutcome, ExecutionStatus
        from pyr_stateplot.infrastructure.statistics.two_way_schemas import (
            two_way_response_from_json,
        )

        outcome = self.run_one_way_anova(
            config, data, workdir, request_id=request_id, analysis_id=analysis_id, cancel=cancel
        )
        if outcome.status is not ExecutionStatus.COMPLETED:
            return outcome
        sizes = Counter(zip(data.levels_a, data.levels_b, strict=True))
        response = two_way_response(
            list(config.levels_a), list(config.levels_b), dict(sizes), str(config.sums_of_squares)
        )
        result = two_way_response_from_json(response).to_result()
        return EngineOutcome(
            ExecutionStatus.COMPLETED, None, None, result, outcome.runtime, 0, self.seconds,
            outcome.artifacts,
        )  # fmt: skip

    def run_kruskal_wallis(self, config, data, workdir, *, request_id, analysis_id, cancel=None):
        """Canned Kruskal-Wallis result (sizes follow the input)."""
        from collections import Counter

        from pyr_stateplot.domain.analysis import EngineOutcome, ExecutionStatus
        from pyr_stateplot.infrastructure.statistics.kruskal_schemas import (
            kruskal_wallis_response_from_json,
        )

        outcome = self.run_one_way_anova(
            config, data, workdir, request_id=request_id, analysis_id=analysis_id, cancel=cancel
        )
        if outcome.status is not ExecutionStatus.COMPLETED:
            return outcome
        response = kruskal_response(list(config.levels), dict(Counter(data.groups)))
        result = kruskal_wallis_response_from_json(response).to_result()
        return EngineOutcome(
            ExecutionStatus.COMPLETED, None, None, result, outcome.runtime, 0, self.seconds,
            outcome.artifacts,
        )  # fmt: skip

    def _canned_variables(self, response, parse, config, data, workdir, cancel):
        from dataclasses import replace

        from pyr_stateplot.domain.analysis import EngineOutcome, ExecutionStatus

        outcome = self.run_one_way_anova(
            config, data, workdir, request_id="r", analysis_id="a", cancel=cancel
        )
        if outcome.status is not ExecutionStatus.COMPLETED:
            return outcome
        result = replace(parse(response).to_result(), excluded_units=data.excluded_units)
        return EngineOutcome(
            ExecutionStatus.COMPLETED, None, None, result, outcome.runtime, 0, self.seconds,
            outcome.artifacts,
        )  # fmt: skip

    def run_correlation(self, config, data, workdir, *, request_id, analysis_id, cancel=None):
        """Canned correlation (names and sizes follow the input; numbers are placeholders)."""
        from pyr_stateplot.infrastructure.statistics.variables_schemas import (
            correlation_response_from_json,
        )

        response = correlation_response(config, len(data.unit_ids))
        return self._canned_variables(
            response, correlation_response_from_json, config, data, workdir, cancel
        )

    def run_linear_regression(self, config, data, workdir, *, request_id, analysis_id, cancel=None):
        """Canned regression (names and sizes follow the input; numbers are placeholders)."""
        from pyr_stateplot.infrastructure.statistics.variables_schemas import (
            regression_response_from_json,
        )

        response = regression_response(config, data.unit_ids)
        return self._canned_variables(
            response, regression_response_from_json, config, data, workdir, cancel
        )

    def run_descriptives(self, config, data, workdir, *, request_id, analysis_id, cancel=None):
        """Canned description (simple statistics of the input; the interval is a placeholder)."""
        from pyr_stateplot.domain.analysis import EngineOutcome, ExecutionStatus
        from pyr_stateplot.infrastructure.statistics.descriptives_schemas import (
            descriptives_response_from_json,
        )

        outcome = self.run_one_way_anova(
            config, data, workdir, request_id=request_id, analysis_id=analysis_id, cancel=cancel
        )
        if outcome.status is not ExecutionStatus.COMPLETED:
            return outcome
        response = descriptives_response_from_json(descriptives_response(data, config.alpha))
        return EngineOutcome(
            ExecutionStatus.COMPLETED, None, None, response.to_result(data.independent_units),
            outcome.runtime, 0, self.seconds, outcome.artifacts,
        )  # fmt: skip


def descriptives_response(data, alpha: float) -> dict[str, Any]:
    """A protocol-1.0 descriptives response: real simple statistics, a placeholder interval
    (four SD wide on each side, so it is centred and wider than the normal interval)."""
    from pyr_stateplot.domain.descriptives import _expected

    series = []
    for s in data.series:
        found = _expected(s.present)
        sd, mean = found["sd"], found["mean"]
        series.append(
            {"label": s.label, "kind": s.kind.value, "n": len(s.present), "missing": s.missing,
             **found, "ci_lower": None if sd is None else mean - 4 * sd,
             "ci_upper": None if sd is None else mean + 4 * sd}
        )  # fmt: skip
    return {
        "protocol_version": "1.0", "request_id": "r", "analysis_id": "a", "status": "completed",
        "method_id": "descriptives",
        "model": {"family": "descriptives", "quantile_type": 7, "sd_divisor": "n - 1",
                  "mean_interval": "t", "conf_level": 1 - alpha},
        "series": series, "warnings": [], "environment": reference_response()["environment"],
        "error": None,
    }  # fmt: skip


def _variables_envelope(method_id: str, n: int, names: list[str], diagnostic: str) -> dict:
    environment = reference_response()["environment"]
    return {
        "protocol_version": "1.0", "request_id": "r", "analysis_id": "a",
        "status": "completed", "method_id": method_id, "n_units": n,
        "variable_summaries": [
            {"variable": name, "n": n, "mean": 2.0, "sd": 1.0, "median": 2.0, "minimum": 0.0,
             "maximum": 4.0, "tied_values": 0}
            for name in names
        ],
        "diagnostics": [
            {"diagnostic_id": diagnostic, "label": "Placeholder diagnostic", "computed": False,
             "statistic_name": None, "statistic": None, "df": [], "p_value": None,
             "note": "placeholder"}
        ],
        "warnings": [], "environment": environment, "error": None,
    }  # fmt: skip


def correlation_response(config, n: int) -> dict[str, Any]:
    """A protocol-1.0 correlation response with placeholder numbers (r = 0.6 or rho = 0.6)."""
    import math

    method, exact = str(config.method), n <= 9
    pearson = method == "pearson"
    estimate: dict[str, Any] = {
        "name": "r" if pearson else "rho", "value": 0.6, "conf_level": None, "ci_lower": None,
        "ci_upper": None, "ci_method": None,
    }  # fmt: skip
    if pearson:
        estimate |= {"conf_level": 1 - config.alpha, "ci_lower": 0.1, "ci_upper": 0.9,
                     "ci_method": "fisher_z"}  # fmt: skip
        test = {"statistic_name": "t", "statistic": 0.6 * math.sqrt((n - 2) / 0.64),
                "df": n - 2, "p_value": 0.04, "p_method": "t_distribution",
                "exact_orderings": None, "p_less_than": None}  # fmt: skip
    else:
        test = {"statistic_name": "S", "statistic": (n**3 - n) * 0.4 / 6, "df": None,
                "p_value": 0.1 if exact else 0.0,
                "p_method": "exact_permutation" if exact else "edgeworth_as89",
                "exact_orderings": math.factorial(n) if exact else None,
                "p_less_than": None if exact else 0.001}  # fmt: skip
    envelope = _variables_envelope(
        "correlation", n, [config.x_name, config.y_name], "shapiro_x" if pearson else "tied_values"
    )
    return envelope | {
        "model": {"family": "correlation", "method": method, "test": "stats::cor.test",
                  "spearman_exact_max_n": 9, "cross_check": None},
        "estimate": estimate, "test": test, "r_squared": 0.36 if pearson else None,
    }  # fmt: skip


def regression_response(config, units) -> dict[str, Any]:
    """A protocol-1.0 regression response with placeholder numbers."""
    line = None
    if len(config.predictors) == 1:
        line = {"predictor": config.predictor_names[0], "conf_level": 1 - config.alpha,
                "x": [1.0, 2.0, 3.0], "estimate": [4.0, 6.0, 8.0],
                "ci_lower": [3.0, 5.5, 7.0], "ci_upper": [5.0, 6.5, 9.0]}  # fmt: skip
    names, n = list(config.predictor_names), len(units)
    p = len(names)
    df = n - p - 1
    envelope = _variables_envelope(
        "linear_regression", n, [config.response_name, *names], "shapiro_residuals"
    )
    return envelope | {
        "model": {"family": "linear_regression", "fit": "stats::lm", "intercept": True,
                  "response": config.response_name, "predictors": names,
                  "multiplicity_adjustment": "none"},
        "coefficients": [
            {"term": term, "estimate": 2.0, "standard_error": 0.5, "t": 4.0, "df": df,
             "p_value": 0.01, "conf_level": 1 - config.alpha, "ci_lower": 1.0, "ci_upper": 3.0,
             "vif": 1.5 if i and p > 1 else None}
            for i, term in enumerate(["(Intercept)", *names])
        ],
        "fit": {"r_squared": 0.5, "adjusted_r_squared": 1 - 0.5 * (n - 1) / df,
                "residual_standard_error": 1.0, "f_statistic": df / p, "df_model": p,
                "df_residual": df, "p_value": 0.02},
        "fitted_line": line,
        "influence": [
            {"name": name, "value": 0.5, "unit_id": units[0], "note": "placeholder"}
            for name in ("max_abs_studentized_residual", "max_leverage", "max_cooks_distance")
        ],
    }  # fmt: skip


def kruskal_response(levels: list[str], sizes: dict[str, int]) -> dict[str, Any]:
    """A protocol-1.0 Kruskal-Wallis response whose numbers are internally consistent:
    the groups hold consecutive ranks (no ties), with H, Dunn's z and Holm by formula."""
    import math

    from pyr_stateplot.domain.kruskal_wallis import assignments, exact_p_available, holm

    n_total = sum(sizes[lv] for lv in levels)
    # consecutive blocks are the most extreme assignment: when the exact p-value applies, it
    # counts the relabellings of the blocks that give the same H (placeholder count)
    count = assignments([sizes[lv] for lv in levels])
    exact = exact_p_available([sizes[lv] for lv in levels])
    p_exact = (math.factorial(len(levels)) if len(set(sizes.values())) == 1 else 1) / count
    start, mean_rank = 0, {}
    for lv in levels:
        mean_rank[lv] = start + (sizes[lv] + 1) / 2
        start += sizes[lv]
    h = (
        12
        / (n_total * (n_total + 1))
        * sum(sizes[lv] * (mean_rank[lv] - (n_total + 1) / 2) ** 2 for lv in levels)
    )
    k = len(levels)
    pairs = [(levels[j], levels[i]) for j in range(k) for i in range(j + 1, k)]
    variance = n_total * (n_total + 1) / 12
    z = [
        (mean_rank[b] - mean_rank[a]) / math.sqrt(variance * (1 / sizes[a] + 1 / sizes[b]))
        for a, b in pairs
    ]
    p = [math.erfc(abs(x) / math.sqrt(2)) for x in z]
    adjusted = holm(p)
    groups = []
    for lv in levels:
        low = mean_rank[lv] - (sizes[lv] - 1) / 2
        groups.append(
            {
                "group": lv, "n": sizes[lv], "median": mean_rank[lv],
                "q1": low + (sizes[lv] - 1) / 4, "q3": low + 3 * (sizes[lv] - 1) / 4,
                "minimum": low, "maximum": low + sizes[lv] - 1, "mean_rank": mean_rank[lv],
            }
        )  # fmt: skip
    return {
        "protocol_version": "1.0", "request_id": "", "analysis_id": "", "status": "completed",
        "method_id": "kruskal_wallis",
        "model": {
            "family": "kruskal_wallis", "test": "stats::kruskal.test", "posthoc": "Dunn",
            "p_adjustment": "holm", "levels": levels, "quantile_type": 7,
            "exact_max_assignments": 1e7,
        },
        "sample_information": {
            "n_total": n_total, "experimental_units": n_total, "group_count": k,
        },
        "test": {
            "statistic_name": "H", "statistic": h, "df": k - 1,
            "p_value": p_exact if exact else (math.exp(-h / 2) if k == 3 else 0.5),
            "p_method": "exact_permutation" if exact else "chi_squared_approximation",
            "tie_correction": 1.0, "tied_values": 0,
            "p_chi_squared": math.exp(-h / 2) if k == 3 else 0.5,
            "p_exact": p_exact if exact else None,
            "exact_assignments": count if exact else None,
        },
        "group_summaries": groups,
        "comparisons": [
            {
                "group_a": a, "group_b": b, "mean_rank_difference": mean_rank[b] - mean_rank[a],
                "z": zi, "p_unadjusted": pi, "p_adjusted": qi,
            }
            for (a, b), zi, pi, qi in zip(pairs, z, p, adjusted, strict=True)
        ],
        "effect_sizes": [
            {"name": "epsilon_squared", "value": h / (n_total - 1), "basis": "H / (N - 1)"}
        ],
        "diagnostics": [
            {
                "diagnostic_id": "tie_correction", "label": "Tie correction", "computed": True,
                "statistic_name": "C", "statistic": 1.0, "df": [], "p_value": None,
                "note": "0 of the values share their value with another",
            },
            {
                "diagnostic_id": "smallest_group", "label": "Smallest group size",
                "computed": True, "statistic_name": "n", "statistic": min(sizes.values()),
                "df": [], "p_value": None, "note": "Review information only",
            },
        ],
        "warnings": [],
        "environment": {
            "engine": "R", "r_version": "4.5.2", "r_version_string": "R version 4.5.2",
            "platform": "aarch64-apple-darwin20", "packages": {"stats": "4.5.2"},
        },
    }  # fmt: skip


def two_way_response(
    levels_a: list[str],
    levels_b: list[str],
    sizes: dict[tuple[str, str], int],
    sums_of_squares: str = "type_ii",
) -> dict[str, Any]:
    """A protocol-1.0 two-way ANOVA response with placeholder numbers (never checked)."""
    n = sum(sizes.values())
    cells = len(levels_a) * len(levels_b)
    df = {
        "factor_a": len(levels_a) - 1,
        "factor_b": len(levels_b) - 1,
        "interaction": (len(levels_a) - 1) * (len(levels_b) - 1),
    }
    residual_df = n - cells
    return {
        "protocol_version": "1.0",
        "request_id": "",
        "analysis_id": "",
        "status": "completed",
        "method_id": "two_way_anova",
        "model": {
            "family": "two_way_anova",
            "formula": "response ~ A + B + A:B",
            "fit": "stats::lm.fit",
            "sums_of_squares": sums_of_squares,
            "contrasts": "contr.treatment" if sums_of_squares == "type_ii" else "contr.sum",
            "levels_a": levels_a,
            "levels_b": levels_b,
            "conf_level": 0.95,
            "centring": 0.0,
        },
        "sample_information": {
            "n_total": n,
            "experimental_units": n,
            "balanced": len(set(sizes.values())) == 1,
        },
        "sums_of_squares": sums_of_squares,
        "terms": [
            {
                "term": term,
                "df": d,
                "sum_sq": 2.0 * d,
                "mean_sq": 2.0,
                "f": 2.0,
                "p_value": 0.2,
            }
            for term, d in df.items()
        ],
        "residual": {"df": residual_df, "sum_sq": float(residual_df), "mean_sq": 1.0},
        "cell_summaries": [
            {
                "level_a": a,
                "level_b": b,
                "n": sizes[(a, b)],
                "mean": float(i),
                "sd": 1.0,
                "ci_lower": i - 0.5,
                "ci_upper": i + 0.5,
                "conf_level": 0.95,
            }
            for i, (a, b) in enumerate((a, b) for a in levels_a for b in levels_b)
        ],
        "effect_sizes": [
            {
                "term": term,
                "name": "partial_eta_squared",
                "value": 2.0 * d / (2.0 * d + residual_df),
                "ci_lower": 0.0,
                "ci_upper": 0.5,
                "conf_level": 0.95,
                "basis": "placeholder",
            }
            for term, d in df.items()
        ],
        "diagnostics": [],
        "warnings": [],
        "environment": {
            "engine": "R",
            "r_version": "4.5.2",
            "r_version_string": "R version 4.5.2 (fake)",
            "platform": "fake-platform",
            "packages": {"stats": "4.5.2", "jsonlite": "2.0.0"},
        },
    }


EFFECTS_FOR = {
    "welch_t": ["cohens_d"],
    "student_t": ["cohens_d", "hedges_g"],
    "mann_whitney": ["rank_biserial"],
    "paired_t": ["cohens_dz"],
    "wilcoxon_signed_rank": ["rank_biserial"],
}


def comparison_response(
    method: str, levels: list[str], sizes: dict[str, int], paired: bool
) -> dict[str, Any]:
    """A protocol-1.0 comparison response with placeholder numbers (never checked)."""
    t_test = method in ("welch_t", "student_t", "paired_t")
    n = sum(sizes.values())
    return {
        "protocol_version": "1.0",
        "request_id": "",
        "analysis_id": "",
        "status": "completed",
        "method_id": method,
        "model": {
            "family": "two_group_comparison",
            "operation": "paired" if paired else "two_sample",
            "method": method,
            "fit": "stub",
            "levels": levels,
            "conf_level": 0.95,
            "alternative": "two_sided",
        },
        "sample_information": {
            "n_total": n,
            "experimental_units": n,
            "pairs": sizes[levels[0]] if paired else None,
        },
        "test": {
            "test_name": method,
            "statistic_name": "t" if t_test else ("V" if paired else "W"),
            "statistic": 2.5,
            "df": 10.0 if t_test else None,
            "p_value": 0.03,
            "p_value_method": "t distribution" if t_test else "exact",
        },
        "estimate": {
            "name": "mean_of_differences" if paired else "mean_difference",
            "value": 1.0,
            "ci_lower": 0.1,
            "ci_upper": 1.9,
            "conf_level": 0.95,
            "description": "placeholder",
        },
        "group_summaries": [
            {
                "group": lv,
                "n": sizes[lv],
                "mean": float(i),
                "sd": 1.0,
                "median": float(i),
                "ci_lower": i - 0.5,
                "ci_upper": i + 0.5,
                "conf_level": 0.95,
            }
            for i, lv in enumerate(levels)
        ],
        "difference_summary": (
            {"n": sizes[levels[0]], "mean": 1.0, "sd": 1.0, "median": 1.0, "zero_differences": 0}
            if paired
            else None
        ),
        "effect_sizes": [
            {
                "name": name,
                "value": 0.5,
                "ci_lower": None,
                "ci_upper": None,
                "conf_level": 0.95,
                "basis": "placeholder",
            }
            for name in EFFECTS_FOR[method]
        ],
        "diagnostics": [],
        "warnings": [],
        "environment": {
            "engine": "R",
            "r_version": "4.5.2",
            "r_version_string": "R version 4.5.2 (fake)",
            "platform": "fake-platform",
            "packages": {"stats": "4.5.2", "jsonlite": "2.0.0"},
        },
    }

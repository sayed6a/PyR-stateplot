"""Independent two-way ANOVA references for the real-R tests and the real-data check (M5).

Written without reference to the R script's model matrices:

* Type III, ``cell_means_ss``: linear hypotheses on the cell-means model. The cell means
  are independent with variances sigma^2 / n_ij, so SS(H) = (C m)' (C D C')^-1 (C m) with
  D = diag(1 / n_ij); C compares the unweighted marginal means, or forms the interaction
  contrasts. No model matrix or coding of factors is involved.
* Type II, ``nested_ss``: nested additive models fitted by ordinary least squares (NumPy
  ``lstsq``) on indicator columns built here; the interaction is the additive model's
  residual SS minus the within-cell SS.
* ``balanced_ss`` gives the textbook closed forms for a balanced design.

The p-values and intervals use SciPy: ``f`` for the F tests, ``ncf`` with ``brentq`` for
the partial eta squared interval, ``levene(center="median")`` for Brown-Forsythe,
``shapiro`` for the residuals and ``t`` for the cell means.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import product

import numpy as np
from scipy import optimize, stats


@dataclass(frozen=True)
class Cells:
    levels_a: tuple[str, ...]
    levels_b: tuple[str, ...]
    values: dict[tuple[str, str], list[float]]

    @property
    def keys(self) -> list[tuple[str, str]]:
        return list(product(self.levels_a, self.levels_b))

    @property
    def n(self) -> int:
        return sum(len(v) for v in self.values.values())

    def rows(self) -> tuple[list[str], list[str], list[float]]:
        a, b, y = [], [], []
        for key in self.keys:
            for v in self.values[key]:
                a.append(key[0])
                b.append(key[1])
                y.append(v)
        return a, b, y


def residual_ss(cells: Cells) -> float:
    return math.fsum(math.fsum((v - np.mean(vs)) ** 2 for v in vs) for vs in cells.values.values())


def _indicators(labels: list[str], levels: tuple[str, ...]) -> np.ndarray:
    """Columns for every level but the first (reference) level."""
    return np.array([[1.0 if x == lv else 0.0 for lv in levels[1:]] for x in labels])


def _rss(x: np.ndarray, y: np.ndarray) -> float:
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    r = y - x @ beta
    return float(r @ r)


def nested_ss(cells: Cells) -> dict[str, float]:
    """Type II by nested least-squares fits (each main effect adjusted for the other)."""
    a, b, y_list = cells.rows()
    y = np.array(y_list) - np.mean(y_list)
    one = np.ones((len(y), 1))
    xa = _indicators(a, cells.levels_a)
    xb = _indicators(b, cells.levels_b)
    additive = _rss(np.hstack([one, xa, xb]), y)
    full = residual_ss(cells)
    return {
        "factor_a": _rss(np.hstack([one, xb]), y) - additive,
        "factor_b": _rss(np.hstack([one, xa]), y) - additive,
        "interaction": additive - full,
    }


def _contrasts(k: int) -> np.ndarray:
    """k - 1 independent contrasts among k means (successive differences)."""
    c = np.zeros((k - 1, k))
    for i in range(k - 1):
        c[i, i], c[i, i + 1] = 1.0, -1.0
    return c


def cell_means_ss(cells: Cells) -> dict[str, float]:
    """Type III by linear hypotheses on the cell means (unweighted marginal means)."""
    ka, kb = len(cells.levels_a), len(cells.levels_b)
    means = np.array([np.mean(cells.values[k]) for k in cells.keys])
    d = np.diag([1.0 / len(cells.values[k]) for k in cells.keys])
    ca, cb = _contrasts(ka), _contrasts(kb)
    hypotheses = {
        "factor_a": np.kron(ca, np.ones((1, kb)) / kb),
        "factor_b": np.kron(np.ones((1, ka)) / ka, cb),
        "interaction": np.kron(ca, cb),
    }
    out = {}
    for term, c in hypotheses.items():
        cm = c @ means
        out[term] = float(cm @ np.linalg.solve(c @ d @ c.T, cm))
    return out


def balanced_ss(cells: Cells) -> dict[str, float]:
    """Textbook sums of squares for equal cell sizes (Type II and III coincide)."""
    ka, kb = len(cells.levels_a), len(cells.levels_b)
    r = len(cells.values[cells.keys[0]])
    assert all(len(v) == r for v in cells.values.values())
    m = {k: float(np.mean(v)) for k, v in cells.values.items()}
    grand = float(np.mean(list(m.values())))
    ma = {la: np.mean([m[(la, lb)] for lb in cells.levels_b]) for la in cells.levels_a}
    mb = {lb: np.mean([m[(la, lb)] for la in cells.levels_a]) for lb in cells.levels_b}
    return {
        "factor_a": kb * r * sum((ma[la] - grand) ** 2 for la in cells.levels_a),
        "factor_b": ka * r * sum((mb[lb] - grand) ** 2 for lb in cells.levels_b),
        "interaction": r
        * sum((m[(la, lb)] - ma[la] - mb[lb] + grand) ** 2 for la, lb in cells.keys),
    }


def degrees(cells: Cells) -> dict[str, int]:
    ka, kb = len(cells.levels_a), len(cells.levels_b)
    return {"factor_a": ka - 1, "factor_b": kb - 1, "interaction": (ka - 1) * (kb - 1)}


def partial_eta_interval(f: float, df1: int, df2: int, conf: float) -> tuple[float, float]:
    """Invert the noncentral F in its noncentrality, then lambda / (lambda + df1 + df2 + 1)."""
    tail = (1 - conf) / 2

    def bound(prob: float) -> float:
        if stats.f.cdf(f, df1, df2) < prob:
            return 0.0
        hi = max(1.0, f * df1)
        while stats.ncf.cdf(f, df1, df2, hi) > prob:
            hi *= 2
        return optimize.brentq(
            lambda lam: stats.ncf.cdf(f, df1, df2, lam) - prob, 0.0, hi, xtol=1e-12, rtol=1e-14
        )

    lower, upper = bound(1 - tail), bound(tail)
    return lower / (lower + df1 + df2 + 1), upper / (upper + df1 + df2 + 1)


def reference(cells: Cells, sums_of_squares: str, alpha: float = 0.05) -> dict:
    """Everything the R result reports, computed independently."""
    ss = nested_ss(cells) if sums_of_squares == "type_ii" else cell_means_ss(cells)
    df = degrees(cells)
    df_res = cells.n - len(cells.keys)
    rss = residual_ss(cells)
    ms_res = rss / df_res
    terms = {}
    for term in ("factor_a", "factor_b", "interaction"):
        f = ss[term] / df[term] / ms_res
        terms[term] = {
            "df": df[term],
            "sum_sq": ss[term],
            "f": f,
            "p": float(stats.f.sf(f, df[term], df_res)),
            "eta": ss[term] / (ss[term] + rss),
            "eta_ci": partial_eta_interval(f, df[term], df_res, 1 - alpha),
        }
    groups = [cells.values[k] for k in cells.keys]
    bf = stats.levene(*groups, center="median")
    residuals = [v - np.mean(vs) for vs in groups for v in vs]
    sw = stats.shapiro(residuals)
    cell_rows = []
    for k in cells.keys:
        v = cells.values[k]
        mean, sd = float(np.mean(v)), float(np.std(v, ddof=1))
        half = stats.t.ppf(1 - alpha / 2, len(v) - 1) * sd / math.sqrt(len(v))
        cell_rows.append((k, len(v), mean, sd, mean - half, mean + half))
    sds = [float(np.std(v, ddof=1)) for v in groups]
    return {
        "terms": terms,
        "residual": (df_res, rss, ms_res),
        "cells": cell_rows,
        "brown_forsythe": (float(bf.statistic), float(bf.pvalue)),
        "shapiro": (float(sw.statistic), float(sw.pvalue)),
        "sd_ratio": max(sds) / min(sds),
    }

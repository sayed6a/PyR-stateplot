"""Independent reference for Dunnett's comparisons with a control (ADR-022).

Written separately from ``one_way_anova.R`` and deliberately formulated differently:

* the R script integrates the exceedance probability P(max |T_i| >= t) over z in [0, inf)
  (using symmetry) and over S with its own log density, split at the integrand's peak;
* this module integrates the coverage probability P(max |T_i| < t) directly, over the
  whole real line in z and over S with SciPy's chi distribution, using SciPy ``quad``,
  and finds the critical value with ``brentq``.

With independent groups the statistics T_i = (mean_i - mean_0) / (s sqrt(1/n_i + 1/n_0))
are multivariate t with correlations lambda_i lambda_j, lambda_i = sqrt(n_i / (n_i + n_0)),
so given Z = z and S = s the events |T_i| < t are independent normal probabilities.

One-sided ("greater"; "less" negates the statistics first): this module integrates the
coverage P(max_i T_i < u) = E[prod_i Phi((u S - lambda_i Z) / r_i)]; the R script integrates
the exceedance 1 - prod_i (1 - q_i) through log1p, with q_i the complementary probability.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass

import numpy as np
from scipy import integrate, optimize, special, stats


def _coverage(t: float, lam: np.ndarray, df: int) -> float:
    """P(max_i |T_i| < t)."""
    r = np.sqrt(1.0 - lam**2)
    chi = stats.chi(df)
    root_df = math.sqrt(df)

    def inner(s: float) -> float:
        def given_z(z: float) -> float:
            upper = special.ndtr((t * s - lam * z) / r)
            lower = special.ndtr((-t * s - lam * z) / r)
            return float(np.prod(upper - lower)) * math.exp(-z * z / 2) / math.sqrt(2 * math.pi)

        value, _error = integrate.quad(
            given_z, -math.inf, math.inf, epsabs=1e-14, epsrel=1e-12, limit=400
        )
        return value

    def outer(s: float) -> float:
        return inner(s) * chi.pdf(s * root_df) * root_df

    total = 0.0
    for low, high in ((0.0, 1.0), (1.0, math.inf)):
        total += integrate.quad(outer, low, high, epsabs=1e-14, epsrel=1e-12, limit=400)[0]
    return total


def _coverage_one_sided(u: float, lam: np.ndarray, df: int) -> float:
    """P(max_i T_i < u)."""
    r = np.sqrt(1.0 - lam**2)
    chi = stats.chi(df)
    root_df = math.sqrt(df)

    def outer(s: float) -> float:
        def given_z(z: float) -> float:
            below = special.ndtr((u * s - lam * z) / r)
            return float(np.prod(below)) * math.exp(-z * z / 2) / math.sqrt(2 * math.pi)

        inner, _error = integrate.quad(
            given_z, -math.inf, math.inf, epsabs=1e-14, epsrel=1e-12, limit=400
        )
        return inner * chi.pdf(s * root_df) * root_df

    total = 0.0
    for low, high in ((0.0, 1.0), (1.0, math.inf)):
        total += integrate.quad(outer, low, high, epsabs=1e-14, epsrel=1e-12, limit=400)[0]
    return total


@dataclass(frozen=True)
class DunnettReference:
    control: str
    treatments: tuple[str, ...]
    estimates: tuple[float, ...]
    standard_errors: tuple[float, ...]
    statistics: tuple[float, ...]
    p_values: tuple[float, ...]
    critical_value: float
    df: int
    ms_within: float


def dunnett_reference(
    groups: dict[str, list[float]], alpha: float = 0.05, alternative: str = "two_sided"
) -> DunnettReference:
    """The first group is the control. One-sided p-values are for the stated direction."""
    names = list(groups)
    control, treatments = names[0], names[1:]
    n = {g: len(v) for g, v in groups.items()}
    means = {g: statistics.fmean(v) for g, v in groups.items()}
    df = sum(n.values()) - len(names)
    ms_within = sum((x - means[g]) ** 2 for g, v in groups.items() for x in v) / df
    lam = np.array([math.sqrt(n[g] / (n[g] + n[control])) for g in treatments])
    se = [math.sqrt(ms_within * (1 / n[g] + 1 / n[control])) for g in treatments]
    estimates = [means[g] - means[control] for g in treatments]
    t_values = [e / s for e, s in zip(estimates, se, strict=True)]
    d = len(treatments)
    if alternative != "two_sided":
        sign = 1.0 if alternative == "greater" else -1.0
        oriented = [sign * t for t in t_values]
        if d == 1:
            p = [float(stats.t.sf(oriented[0], df))]
            critical = float(stats.t.ppf(1 - alpha, df))
        else:
            p = [1.0 - _coverage_one_sided(t, lam, df) for t in oriented]
            critical = optimize.brentq(
                lambda c: _coverage_one_sided(c, lam, df) - (1 - alpha),
                float(stats.t.ppf(1 - alpha, df)),
                float(stats.t.ppf(1 - alpha / d, df)),
                xtol=1e-13,
                rtol=1e-14,
            )
    elif d == 1:  # the pooled two-sample t-test
        p = [2 * stats.t.sf(abs(t_values[0]), df)]
        critical = float(stats.t.ppf(1 - alpha / 2, df))
    else:
        p = [1.0 - _coverage(abs(t), lam, df) for t in t_values]
        low = float(stats.t.ppf(1 - alpha / 2, df))
        high = float(stats.t.ppf(1 - alpha / (2 * d), df))
        critical = optimize.brentq(
            lambda c: _coverage(c, lam, df) - (1 - alpha), low, high, xtol=1e-13, rtol=1e-14
        )
    return DunnettReference(
        control,
        tuple(treatments),
        tuple(estimates),
        tuple(se),
        tuple(t_values),
        tuple(float(x) for x in p),
        float(critical),
        df,
        ms_within,
    )

"""Published-reference check of Dunnett's comparisons and the Kruskal-Wallis test (M5
slice 3, ADR-022), run through the app.

The worked examples come from two papers the owner obtained through their own access
(`docs/research/open_access_sources.json`, ids ``dunnett-1955`` and
``kruskal-wallis-1952``; read with the owner's permission on 2026-12-13):

* Dunnett (1955), section II: (a) breaking strength of fabric, a standard and three
  processes, 3 each; (b) blood counts, controls and two drugs, 6, 4 and 5 animals. Both
  the two-sided limits and the one-sided ones ((a) lower limits, (b) upper limits).
* Kruskal and Wallis (1952), section 2: 2.1 bottle-cap output of three machines (no
  ties); 2.2 birth weights of pigs in eight litters (Snedecor), 56 pigs with ties. Each
  also prints the classical one-way ANOVA F, checked here as well. And Table 6.1, the exact
  ("true") probabilities of H for three groups of up to five: every row whose groups all
  have at least two units, run on the ranks themselves arranged to give the tabled H.

The papers are copyrighted and their catalogue entries say not to copy their tables into
the repository, so the example data are NOT stored here. Give a folder holding
``fabric.csv``, ``blood.csv``, ``caps.csv``, ``pigs.csv`` and ``kw_table_6_1.csv``
transcribed from the papers (kept in the git-ignored ``validation_data/``);
the SHA-256 of each file used is recorded with the results. The transcriptions were
checked against every printed sum, mean, variance and rank sum before the app was run.

The comparison rules were written down before the app was run (``RULES`` below): printed
figures are compared at their printed precision; the paper's table values for Dunnett's
critical value are compared within stated bounds because Dunnett says his two-sided
tables are conservative, and approximate for unequal group sizes.

    uv run python scripts/validation/published_dunnett_kruskal.py FOLDER
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import itertools
import json
import math
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from real_data_designs import import_with_roles  # noqa: E402  (same folder)

from pyr_stateplot.bootstrap import services  # noqa: E402
from pyr_stateplot.domain.analysis import (  # noqa: E402
    Alternative,
    PostHocMethod,
    VarianceModel,
)
from pyr_stateplot.domain.dataset import ColumnRole  # noqa: E402
from pyr_stateplot.domain.experiment import DatasetMapping  # noqa: E402

RECORD = REPO / "docs" / "research" / "real_data_validation" / "published_dunnett_kruskal.json"

RULES = {
    "printed": "equal at the printed precision: |ours - printed| <= half a unit of the "
    "printed last digit (plus 1e-9 for binary rounding)",
    "dunnett_fabric_critical": "2.94 - 0.10 <= ours <= 2.94 (Dunnett: his two-sided "
    "tables are 'somewhat larger than necessary')",
    "dunnett_fabric_limits": "each limit within 1.0 of the printed limit (printed with the "
    "allowance rounded to whole pounds), and our interval inside the printed one widened "
    "by 0.5",
    "dunnett_blood_critical": "|ours - 2.50| <= 0.10 (equal-n table used for unequal n, "
    "stated as approximate)",
    "dunnett_blood_limits": "each limit within 0.10 of the printed limit",
    # one-sided rules, fixed before the one-sided run (2026-12-13 12:40 UTC); the paper says
    # its one-sided Tables 1a/1b were computed without the two-sided tables' approximation
    "dunnett_fabric_one_sided_critical": "equal to the printed 2.42 at 2 decimals (Table 1a, "
    "equal n, computed without approximation)",
    "dunnett_fabric_one_sided_allowance": "ours (estimate - lower limit) rounded to whole lb "
    "equal to the printed allowance 9",
    "dunnett_fabric_one_sided_limits": "lower limit within 0.52 of the printed limit (0.5 for "
    "the allowance rounded to whole lb, 0.018 for t printed to 2 decimals x SE 3.56); no "
    "upper limit (null)",
    "dunnett_blood_one_sided_critical": "|ours - 2.11| <= 0.05 (equal-n table used for "
    "unequal n, stated as approximate)",
    "dunnett_one_sided_table_entry": "the app on three equal groups of 5 (df 12, p = 2): "
    "critical value equal to the printed 2.11 at 2 decimals",
    "dunnett_blood_one_sided_allowance": "ours (upper limit - estimate) within 0.05 of the "
    "printed allowance",
    "dunnett_blood_one_sided_limits": "upper limit within 0.06 of the printed limit; no "
    "lower limit (null)",
    "kw_exact": "the caps' exact p equal to the printed 0.049 at 3 decimals, by the exact "
    "method; the pigs (too many assignments) by the chi-squared approximation",
    "kw_table_6_1": "data = the ranks 1..N assigned to three groups so that H is the "
    "achievable H closest to the tabled H, within 0.00015 (else the row fails); our exact "
    "p equal to the tabled probability at 3 decimals",
    "not_compared": "Kruskal and Wallis's improved small-sample approximations (0.044 and "
    "0.045 for the caps; 0.006 and 0.005 for the pigs); Table 6.1 rows with a group of one "
    "(the app refuses groups of one)",
}


# Written AFTER the first run, to explain the failures it found. They do not change any
# rule or any pass/fail outcome: a failure stays a failure in the record.
EXPLANATIONS = {
    "Dunnett (b) blood limits Drug A": "the printed lower limit -0.25 contradicts the "
    "paper's own arithmetic on the same line, 8.90 - 8.25 - 1.90 = -1.25 (a misprint); "
    "ours, -1.256, is within 0.10 of -1.25, and the upper limit agrees",
    "KW 2.2 pigs H": "the paper divides its rounded intermediates, 18.464 / 0.9945 = "
    "18.5661; ours, 18.56541, comes from the unrounded ones, and both printed "
    "intermediates (H before correction 18.464, correction 0.9945) agree at their "
    "printed precision",
    "KW 2.1 caps classical ANOVA F": "UNEXPLAINED: the printed F(2, 9) = 4.2284 does not "
    "follow from the printed data; ours (4.21982) equals SciPy f_oneway on the same "
    "values, the digits were re-read on a high-resolution render of the scan, and no "
    "change of one or two values that keeps the printed ranks gives 4.2284; the printed "
    "p (0.051) agrees",
    "KW 2.2 pigs classical ANOVA F": "UNEXPLAINED: the paper quotes F(7, 48) = 2.987 from "
    "Snedecor (not computed in the paper; Snedecor not available here); ours (2.99128) "
    "equals SciPy f_oneway on the transcribed data, whose rank sums and ties all match "
    "the paper; the printed p (0.011) agrees",
}


TABLE_6_1_NOTE = (
    "the printed table disagrees with exact enumeration here: the app equals an independent "
    "enumeration of every assignment in exact fractions (recorded with this check); the "
    "table otherwise rounds (99 of 112 rows match when rounded, 47 when truncated). Cause "
    "not determined; whether the paper has a published correction was not checked"
)
# Checked after the run: no other three group sizes up to five fit these printed blocks.
NO_OTHER_SIZES_FIT = {"4,2,2", "4,3,2", "4,3,3", "5,3,3"}


def explanation(key: str, check: dict) -> str:
    if key.startswith("KW Table 6.1"):
        sizes = key.split("sizes ")[1].split(" ")[0]
        block = (
            "; no other group sizes up to five fit this block either"
            if sizes in NO_OTHER_SIZES_FIT
            else ""
        )
        if check.get("note") == "no assignment gives H":
            return (
                "the printed H cannot occur for these sizes (no assignment of ranks gives it "
                f"within 0.00015; nearest {check['ours']:.4f}); " + TABLE_6_1_NOTE + block
            )
        if check.get("app_equals_independent"):
            return TABLE_6_1_NOTE + block
        return "UNEXPLAINED: the app differs from the independent enumeration"
    return EXPLANATIONS.get(key, "UNEXPLAINED")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def printed(ours: float, text: str) -> dict:
    decimals = len(text.split(".")[1]) if "." in text else 0
    allowed = 0.5 * 10.0**-decimals + 1e-9
    return {
        "ours": ours,
        "printed": text,
        "rule": f"printed precision ({decimals} decimals)",
        "passed": abs(ours - float(text)) <= allowed,
    }


def within(ours: float, low: float, high: float, rule: str) -> dict:
    return {"ours": ours, "rule": rule, "passed": low <= ours <= high}


def experiment(session, path: Path, name: str, unit: str, group: str, outcome: str,
               reference: str, unit_type: str):  # fmt: skip
    experiments = services.create_experiment_service()
    version = import_with_roles(
        session, path, name,
        {unit: ColumnRole.EXPERIMENTAL_UNIT_ID, group: ColumnRole.GROUP,
         outcome: ColumnRole.OUTCOME},
    )  # fmt: skip
    ids = {c.name: c.column_id for c in version.columns}
    proposal = experiments.propose_design(
        session, version.dataset_version_id, ids[unit], ids[group],
        name=name, reference_level=reference, unit_type=unit_type,
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        version.dataset_version_id, ids[unit], ((group, ids[group]),), (ids[outcome],)
    )
    info = experiments.create_experiment(session, design, mapping)
    experiments.validate(session, info.experiment_id, version.dataset_version_id)
    return info.experiment_id, version.dataset_version_id


def dunnett_checks(run, label: str, means: dict[str, str], sd_text: str, ms_text: str,
                   se_text: str | None) -> dict:  # fmt: skip
    r = run.result
    checks = {f"{label} status": {"ours": str(run.execution.status), "passed":
                                  str(run.execution.status) == "completed"}}  # fmt: skip
    for g in r.group_summaries:
        checks[f"{label} mean {g.group}"] = printed(g.mean, means[g.group])
    ms = r.test.mean_sq_within
    checks[f"{label} s^2"] = printed(ms, ms_text)
    checks[f"{label} s"] = printed(math.sqrt(ms), sd_text)
    checks[f"{label} df"] = {"ours": r.comparisons[0].df,
                             "passed": r.comparisons[0].df == r.test.df_denominator}  # fmt: skip
    if se_text is not None:
        n = r.group_summaries[0].n
        checks[f"{label} SE of a difference"] = printed(math.sqrt(ms * 2 / n), se_text)
    return checks


def closest_assignments(sizes: tuple[int, int, int]) -> tuple[dict[float, tuple], list]:
    """Every achievable H (no ties) for three groups of these sizes, with one assignment of
    the ranks 1..N that gives it; and sum(R_i^2 / n_i) of every assignment as an exact
    fraction, for an enumeration independent of the app."""
    n_total = sum(sizes)
    ranks = range(1, n_total + 1)
    found: dict[float, tuple] = {}
    statistics = []
    for a in itertools.combinations(ranks, sizes[0]):
        rest = [r for r in ranks if r not in a]
        for b in itertools.combinations(rest, sizes[1]):
            c = tuple(r for r in rest if r not in b)
            s = sum(Fraction(sum(x) ** 2, n) for x, n in zip((a, b, c), sizes, strict=True))
            statistics.append(s)
            h = 12 / (n_total * (n_total + 1)) * float(s) - 3 * (n_total + 1)
            found.setdefault(round(h, 9), (a, b, c))
    return found, statistics


def independent_exact_p(sizes: tuple[int, int, int], statistics: list, group_ranks) -> float:
    observed = sum(Fraction(sum(x) ** 2, n) for x, n in zip(group_ranks, sizes, strict=True))
    return sum(1 for s in statistics if s >= observed) / len(statistics)


def table_6_1_checks(session, analyses, table: Path, tmp: Path) -> dict:
    checks: dict = {}
    rows = [line.split(",") for line in table.read_text().splitlines()[1:]]
    by_size: dict[tuple[int, int, int], tuple[dict[float, tuple], list]] = {}
    for i, (n1, n2, n3, h_text, p_text) in enumerate(rows):
        sizes = (int(n1), int(n2), int(n3))
        if sizes not in by_size:
            by_size[sizes] = closest_assignments(sizes)
        achievable, statistics = by_size[sizes]
        target = float(h_text)
        h = min(achievable, key=lambda x: abs(x - target))
        independent = independent_exact_p(sizes, statistics, achievable[h])
        label = f"KW Table 6.1 sizes {n1},{n2},{n3} H {h_text}"
        if abs(h - target) > 0.00015:
            checks[label] = {
                "ours": h,
                "printed": h_text,
                "passed": False,
                "rule": RULES["kw_table_6_1"],
                "note": "no assignment gives H",
                "independent_exact_p_at_nearest_H": independent,
            }
            continue
        path = tmp / f"table_6_1_{i:03d}.csv"
        lines = ["unit,group,rank"]
        for group, values in zip("ABC", achievable[h], strict=True):
            lines += [f"U{r:02d},{group},{r}" for r in values]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        exp, ver = experiment(session, path, f"Table 6.1 row {i + 1}", "unit", "group",
                              "rank", "A", "unit")  # fmt: skip
        run = analyses.run(session, analyses.plan_kruskal_wallis(session, exp, ver))
        test = run.result.test
        check = printed(test.p_exact if test.p_exact is not None else -1.0, p_text)
        checks[label] = check | {
            "H used": h, "assignments": test.exact_assignments, "method": test.p_method,
            "independent_exact_p": independent,
            "app_equals_independent": test.p_exact == independent,
            "rule": RULES["kw_table_6_1"],
            "passed": check["passed"] and test.p_method == "exact_permutation",
        }  # fmt: skip
    return checks


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1])
    files = {
        name: folder / f"{name}.csv" for name in ("fabric", "blood", "caps", "pigs", "kw_table_6_1")
    }
    projects = services.create_project_service()
    analyses = services.create_analysis_service()
    checks: dict = {}
    record: dict = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "sources": {
            "dunnett-1955": "Dunnett CW (1955) JASA 50(272):1096-1121, section II, examples "
            "(a) and (b)",
            "kruskal-wallis-1952": "Kruskal WH, Wallis WA (1952) JASA 47(260):583-621, "
            "sections 2.1 (Table 2.1) and 2.2 (Table 2.2)",
        },
        "data_files_sha256": {name: sha256(p) for name, p in files.items()},
        "rules": RULES,
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "Published checks"
        projects.create_project(root, "Published checks")
        session = projects.open_project(root)
        try:
            # Dunnett (a): fabric
            exp, ver = experiment(session, files["fabric"], "Fabric", "unit", "process",
                                  "strength", "Standard", "specimen")  # fmt: skip
            fabric = analyses.run(session, analyses.plan_one_way_anova(
                session, exp, ver, variance_model=VarianceModel.EQUAL,
                posthoc=PostHocMethod.DUNNETT))  # fmt: skip
            checks |= dunnett_checks(
                fabric,
                "Dunnett (a) fabric",
                {"Standard": "50", "Process 1": "61", "Process 2": "52", "Process 3": "45"},
                "4.36",
                "19",
                "3.56",
            )
            crit = fabric.result.model["dunnett"]["critical_value"]
            checks["Dunnett (a) fabric two-sided critical value"] = within(
                crit, 2.94 - 0.10, 2.94, RULES["dunnett_fabric_critical"]
            )
            printed_limits = {"Process 1": (0, 22), "Process 2": (-9, 13),
                              "Process 3": (-16, 6)}  # fmt: skip
            expected_difference = {"Process 1": 11, "Process 2": 2, "Process 3": -5}
            for c in fabric.result.comparisons:
                lo, hi = printed_limits[c.group_b]
                checks[f"Dunnett (a) fabric difference {c.group_b}"] = {
                    "ours": c.estimate, "printed": expected_difference[c.group_b],
                    "passed": abs(c.estimate - expected_difference[c.group_b]) < 1e-9,
                }  # fmt: skip
                checks[f"Dunnett (a) fabric limits {c.group_b}"] = {
                    "ours": [c.ci_lower, c.ci_upper], "printed": [lo, hi],
                    "rule": RULES["dunnett_fabric_limits"],
                    "passed": abs(c.ci_lower - lo) <= 1.0 and abs(c.ci_upper - hi) <= 1.0
                    and lo - 0.5 <= c.ci_lower and c.ci_upper <= hi + 0.5,
                }  # fmt: skip

            # Dunnett (b): blood counts
            exp, ver = experiment(session, files["blood"], "Blood counts", "unit", "group",
                                  "count", "Controls", "animal")  # fmt: skip
            blood = analyses.run(session, analyses.plan_one_way_anova(
                session, exp, ver, variance_model=VarianceModel.EQUAL,
                posthoc=PostHocMethod.DUNNETT))  # fmt: skip
            checks |= dunnett_checks(
                blood,
                "Dunnett (b) blood",
                {"Controls": "8.25", "Drug A": "8.90", "Drug B": "10.88"},
                "1.175",
                "1.3805",
                None,
            )
            for g, total in (("Controls", "49.50"), ("Drug A", "35.60"), ("Drug B", "54.39")):
                s = next(x for x in blood.result.group_summaries if x.group == g)
                checks[f"Dunnett (b) blood sum {g}"] = printed(s.mean * s.n, total)
            crit = blood.result.model["dunnett"]["critical_value"]
            checks["Dunnett (b) blood two-sided critical value"] = within(
                crit, 2.50 - 0.10, 2.50 + 0.10, RULES["dunnett_blood_critical"]
            )
            printed_limits = {"Drug A": (-0.25, 2.55), "Drug B": (0.85, 4.41)}
            for c in blood.result.comparisons:
                lo, hi = printed_limits[c.group_b]
                checks[f"Dunnett (b) blood limits {c.group_b}"] = {
                    "ours": [c.ci_lower, c.ci_upper], "printed": [lo, hi],
                    "rule": RULES["dunnett_blood_limits"],
                    "passed": abs(c.ci_lower - lo) <= 0.10 and abs(c.ci_upper - hi) <= 0.10,
                }  # fmt: skip

            # One-sided: (a) lower limits ("exceeds the standard by at least"), (b) upper
            # limits ("raises the blood count by at most")
            def one_sided(experiment_id, version_id, alternative):
                return analyses.run(session, analyses.plan_one_way_anova(
                    session, experiment_id, version_id, variance_model=VarianceModel.EQUAL,
                    posthoc=PostHocMethod.DUNNETT, alternative=alternative))  # fmt: skip

            exp, ver = fabric.configuration.experiment_id, fabric.configuration.dataset_version_id
            fabric_1 = one_sided(exp, ver, Alternative.GREATER)
            checks["Dunnett (a) fabric one-sided status"] = {
                "ours": str(fabric_1.execution.status),
                "passed": str(fabric_1.execution.status) == "completed",
            }
            crit = fabric_1.result.model["dunnett"]["critical_value"]
            checks["Dunnett (a) fabric one-sided critical value"] = printed(crit, "2.42") | {
                "rule": RULES["dunnett_fabric_one_sided_critical"]
            }
            printed_lower = {"Process 1": 2, "Process 2": -7, "Process 3": -14}
            for c in fabric_1.result.comparisons:
                allowance = c.estimate - c.ci_lower
                checks[f"Dunnett (a) fabric one-sided allowance {c.group_b}"] = {
                    "ours": allowance, "printed": 9,
                    "rule": RULES["dunnett_fabric_one_sided_allowance"],
                    "passed": round(allowance) == 9,
                }  # fmt: skip
                checks[f"Dunnett (a) fabric one-sided lower limit {c.group_b}"] = {
                    "ours": [c.ci_lower, c.ci_upper], "printed": [printed_lower[c.group_b], None],
                    "rule": RULES["dunnett_fabric_one_sided_limits"],
                    "passed": c.ci_upper is None
                    and abs(c.ci_lower - printed_lower[c.group_b]) <= 0.52,
                }  # fmt: skip

            exp, ver = blood.configuration.experiment_id, blood.configuration.dataset_version_id
            blood_1 = one_sided(exp, ver, Alternative.LESS)
            checks["Dunnett (b) blood one-sided status"] = {
                "ours": str(blood_1.execution.status),
                "passed": str(blood_1.execution.status) == "completed",
            }
            crit = blood_1.result.model["dunnett"]["critical_value"]
            checks["Dunnett (b) blood one-sided critical value"] = within(
                crit, 2.11 - 0.05, 2.11 + 0.05, RULES["dunnett_blood_one_sided_critical"]
            )
            printed_upper = {"Drug A": ("1.60", 2.25), "Drug B": ("1.50", 4.13)}
            for c in blood_1.result.comparisons:
                allowance_text, upper = printed_upper[c.group_b]
                allowance = c.ci_upper - c.estimate
                checks[f"Dunnett (b) blood one-sided allowance {c.group_b}"] = {
                    "ours": allowance, "printed": allowance_text,
                    "rule": RULES["dunnett_blood_one_sided_allowance"],
                    "passed": abs(allowance - float(allowance_text)) <= 0.05,
                }  # fmt: skip
                checks[f"Dunnett (b) blood one-sided upper limit {c.group_b}"] = {
                    "ours": [c.ci_lower, c.ci_upper], "printed": [None, upper],
                    "rule": RULES["dunnett_blood_one_sided_limits"],
                    "passed": c.ci_lower is None and abs(c.ci_upper - upper) <= 0.06,
                }  # fmt: skip

            # The Table 1a entry used in (b), p = 2 and df 12, for the equal n it was made for:
            # synthetic values (the critical value depends only on the group sizes and df)
            equal = Path(tmp) / "equal_five.csv"
            equal.write_text("unit,group,value\n" + "".join(
                f"u{i},{g},{(7 * i) % 11 + 0.5 * k}\n"
                for k, g in enumerate(("Control", "A", "B")) for i in range(k * 5, k * 5 + 5)
            ))  # fmt: skip
            exp, ver = experiment(session, equal, "Equal fives", "unit", "group", "value",
                                  "Control", "unit")  # fmt: skip
            table = one_sided(exp, ver, Alternative.GREATER)
            checks["Dunnett Table 1a entry p = 2, df 12"] = printed(
                table.result.model["dunnett"]["critical_value"], "2.11"
            ) | {"rule": RULES["dunnett_one_sided_table_entry"]}

            record["dunnett_runs"] = {
                "fabric": fabric.result.to_dict(), "blood": blood.result.to_dict(),
                "fabric_one_sided_greater": fabric_1.result.to_dict(),
                "blood_one_sided_less": blood_1.result.to_dict(),
                "table_1a_equal_fives": table.result.to_dict(),
            }  # fmt: skip

            # Kruskal-Wallis 2.1: bottle caps, and the classical F the paper prints
            exp, ver = experiment(session, files["caps"], "Bottle caps", "unit", "machine",
                                  "output", "Standard", "day")  # fmt: skip
            caps = analyses.run(session, analyses.plan_kruskal_wallis(session, exp, ver))
            caps_f = analyses.run(session, analyses.plan_one_way_anova(
                session, exp, ver, variance_model=VarianceModel.EQUAL))  # fmt: skip
            # Kruskal-Wallis 2.2: pigs, and the classical F
            exp, ver = experiment(session, files["pigs"], "Pig birth weights", "unit",
                                  "litter", "weight", "Litter 1", "pig")  # fmt: skip
            pigs = analyses.run(session, analyses.plan_kruskal_wallis(session, exp, ver))
            pigs_f = analyses.run(session, analyses.plan_one_way_anova(
                session, exp, ver, variance_model=VarianceModel.EQUAL))  # fmt: skip
            checks |= table_6_1_checks(session, analyses, files["kw_table_6_1"], Path(tmp))
        finally:
            session.close()

    for label, run, rank_sums, h, p in (
        ("KW 2.1 caps", caps, {"Standard": 24, "Modification 1": 14, "Modification 2": 40},
         "5.656", "0.059"),
        ("KW 2.2 pigs", pigs, {"Litter 1": 317, "Litter 2": 216.5, "Litter 3": 414,
                               "Litter 4": 277.5, "Litter 5": 105.5, "Litter 6": 122,
                               "Litter 7": 71.5, "Litter 8": 72}, "18.566", "0.010"),
    ):  # fmt: skip
        t = run.result.test
        checks[f"{label} status"] = {
            "ours": str(run.execution.status),
            "passed": str(run.execution.status) == "completed",
        }
        for g in run.result.group_summaries:
            ours = g.mean_rank * g.n
            checks[f"{label} rank sum {g.group}"] = {
                "ours": ours, "printed": rank_sums[g.group],
                "passed": abs(ours - rank_sums[g.group]) < 1e-9,
            }  # fmt: skip
        checks[f"{label} H"] = printed(t.statistic, h)
        checks[f"{label} chi-squared p"] = printed(t.p_chi_squared, p)
        checks[f"{label} df"] = {"ours": t.df, "passed": t.df == len(rank_sums) - 1}
    ct, pt_ = caps.result.test, pigs.result.test
    checks["KW 2.1 caps exact p"] = printed(ct.p_exact if ct.p_exact is not None else -1, "0.049")
    checks["KW 2.1 caps exact p"] |= {"method": ct.p_method, "assignments": ct.exact_assignments,
                                      "rule": RULES["kw_exact"]}  # fmt: skip
    checks["KW 2.1 caps exact p"]["passed"] &= ct.p_method == "exact_permutation"
    checks["KW 2.2 pigs p method (too many assignments)"] = {
        "ours": pt_.p_method, "rule": RULES["kw_exact"],
        "passed": pt_.p_method == "chi_squared_approximation" and pt_.p_exact is None,
    }  # fmt: skip
    checks["KW 2.1 caps tie correction (no ties)"] = {
        "ours": caps.result.test.tie_correction,
        "passed": caps.result.test.tie_correction == 1.0,
    }
    pt = pigs.result.test
    checks["KW 2.2 pigs tie correction"] = printed(pt.tie_correction, "0.9945")
    checks["KW 2.2 pigs sum T"] = {
        "ours": (1 - pt.tie_correction) * (56**3 - 56), "printed": 960,
        "passed": abs((1 - pt.tie_correction) * (56**3 - 56) - 960) < 1e-6,
    }  # fmt: skip
    checks["KW 2.2 pigs H before the tie correction"] = printed(
        pt.statistic * pt.tie_correction, "18.464"
    )
    for label, run, df1, df2, f, p in (
        ("KW 2.1 caps classical ANOVA", caps_f, 2, 9, "4.2284", "0.051"),
        ("KW 2.2 pigs classical ANOVA", pigs_f, 7, 48, "2.987", "0.011"),
    ):
        t = run.result.test
        checks[f"{label} df"] = {
            "ours": [t.df_numerator, t.df_denominator],
            "passed": (t.df_numerator, t.df_denominator) == (df1, df2),
        }
        checks[f"{label} F"] = printed(t.statistic, f)
        checks[f"{label} p"] = printed(t.p_value, p)
    record["kruskal_runs"] = {"caps": caps.result.to_dict(), "pigs": pigs.result.to_dict()}

    record["checks"] = checks
    failed = [k for k, v in checks.items() if not v["passed"]]
    record["summary"] = {
        "checks": len(checks),
        "passed": len(checks) - len(failed),
        "failed": failed,
        "explanations_written_after_the_run": {k: explanation(k, checks[k]) for k in failed},
    }  # fmt: skip
    RECORD.write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8")
    for k, v in checks.items():
        print("PASS" if v["passed"] else "FAIL", k, v.get("ours"), v.get("printed", ""))
    print(f"{len(checks) - len(failed)} of {len(checks)} checks passed")
    for k in failed:
        print("  failed:", k, "--", explanation(k, checks[k]))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

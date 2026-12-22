"""The guided rules (ADR-024): every combination has one answer, each rule gives the stated
method, and nothing about the measured values can reach them."""

from __future__ import annotations

import dataclasses
import itertools
import json
import re
from pathlib import Path

import pytest

from pyr_stateplot.domain.dataset import MeasurementLevel
from pyr_stateplot.domain.experiment import DesignType
from pyr_stateplot.domain.guidance import (
    AIM_LABELS,
    FEATURE_LABELS,
    METHODS,
    OUTCOME_LABELS,
    RULES,
    RULES_VERSION,
    Aim,
    Answers,
    DesignFacts,
    Feature,
    GroupCount,
    Method,
    OutcomeKind,
    advise,
    outcome_kind_for,
    smallest_p_mann_whitney,
    smallest_p_signed_rank,
)

ROOT = Path(__file__).resolve().parents[2]
Q, ORD = OutcomeKind.QUANTITY, OutcomeKind.ORDERED


def facts(kind: DesignType = DesignType.INDEPENDENT_GROUPS, levels: int = 2, **changes):
    one_factor = kind in (DesignType.INDEPENDENT_GROUPS, DesignType.PAIRED)
    base = DesignFacts("Design", kind, "response", levels if one_factor else 0, "ctrl", 20, "unit")
    return dataclasses.replace(base, **changes)


TWO, THREE = facts(), facts(levels=3)
PAIRED = facts(DesignType.PAIRED)
CROSSED = facts(DesignType.TWO_FACTOR)
MEASURED = facts(DesignType.MEASURED_VARIABLES, control=None, variables=2)
ONE_VARIABLE = facts(DesignType.MEASURED_VARIABLES, control=None)
REPEATED = facts(DesignType.REPEATED_MEASURES, levels=5, control=None)
M = Method
CASES = [
    ("G01", CROSSED, Aim.DESCRIBE, None, M.DESCRIPTIVES, []),
    ("G03", TWO, Aim.COMPARE, None, None, [M.DESCRIPTIVES]),
    ("G04", TWO, Aim.COMPARE, OutcomeKind.TIME_TO_EVENT, None, []),
    ("G04", TWO, Aim.DESCRIBE, OutcomeKind.TIME_TO_EVENT, None, []),
    ("G05", THREE, Aim.COMPARE, OutcomeKind.COUNT_OR_CATEGORY, None, [M.DESCRIPTIVES]),
    ("G06", TWO, Aim.ASSOCIATION, Q, None, [M.DESCRIPTIVES]),
    ("G06", CROSSED, Aim.PREDICT, Q, None, [M.DESCRIPTIVES]),
    ("G07", MEASURED, Aim.COMPARE, Q, None, [M.DESCRIPTIVES]),
    ("G08", ONE_VARIABLE, Aim.ASSOCIATION, Q, None, [M.DESCRIPTIVES]),
    ("G08", ONE_VARIABLE, Aim.PREDICT, Q, None, [M.DESCRIPTIVES]),
    ("G01", ONE_VARIABLE, Aim.DESCRIBE, Q, M.DESCRIPTIVES, []),
    ("G10", TWO, Aim.COMPARE, Q, M.WELCH_T, [M.STUDENT_T, M.MANN_WHITNEY]),
    ("G10", TWO, Aim.COMPARE_WITH_CONTROL, Q, M.WELCH_T, [M.STUDENT_T, M.MANN_WHITNEY]),
    ("G11", TWO, Aim.COMPARE, ORD, M.MANN_WHITNEY, [M.WELCH_T]),
    ("G12", THREE, Aim.COMPARE, Q, M.WELCH_ANOVA, [M.CLASSICAL_ANOVA, M.KRUSKAL_WALLIS]),
    ("G13", THREE, Aim.COMPARE, ORD, M.KRUSKAL_WALLIS, [M.WELCH_ANOVA]),
    ("G14", THREE, Aim.COMPARE_WITH_CONTROL, Q, M.DUNNETT, [M.WELCH_ANOVA]),
    ("G15", THREE, Aim.COMPARE_WITH_CONTROL, ORD, None, [M.KRUSKAL_WALLIS]),
    ("G20", PAIRED, Aim.COMPARE, Q, M.PAIRED_T, [M.WILCOXON]),
    ("G21", PAIRED, Aim.COMPARE, ORD, None, [M.WILCOXON]),
    ("G30", CROSSED, Aim.COMPARE, Q, M.TWO_WAY_ANOVA, []),
    ("G31", CROSSED, Aim.COMPARE, ORD, None, [M.DESCRIPTIVES]),
    ("G32", CROSSED, Aim.COMPARE_WITH_CONTROL, Q, None, [M.TWO_WAY_ANOVA]),
    ("G32", CROSSED, Aim.COMPARE_WITH_CONTROL, ORD, None, []),
    ("G40", MEASURED, Aim.ASSOCIATION, Q, M.PEARSON, [M.SPEARMAN]),
    ("G41", MEASURED, Aim.ASSOCIATION, ORD, M.SPEARMAN, []),
    ("G42", MEASURED, Aim.PREDICT, Q, M.REGRESSION, [M.SPEARMAN]),
    ("G43", MEASURED, Aim.PREDICT, ORD, None, [M.SPEARMAN]),
]


@pytest.mark.parametrize(("rule", "design", "aim", "outcome", "method", "others"), CASES)
def test_each_rule_gives_the_stated_methods(rule, design, aim, outcome, method, others):
    advice = advise(design, Answers(aim, outcome))
    assert advice.rule_id == rule and advice.rules_version == RULES_VERSION
    assert (advice.recommended.method if advice.recommended else None) is method
    assert [s.method for s in advice.alternatives] == others
    if method is None:
        assert advice.next_step  # a refusal always says what to do instead


@pytest.mark.parametrize("feature", list(Feature))
def test_structure_the_tests_would_ignore_stops_every_test(feature):
    for design, aim in itertools.product((TWO, THREE, PAIRED, CROSSED, MEASURED), Aim):
        advice = advise(design, Answers(aim, Q, frozenset({feature})))
        assert {s.method for s in advice.suggestions} == {Method.DESCRIPTIVES}
        assert any("independent units" in c for c in advice.cautions)


def test_every_combination_has_an_answer_and_at_most_one_recommendation():
    designs = (
        TWO, THREE, facts(levels=9, control=None), PAIRED, CROSSED, MEASURED, ONE_VARIABLE,
        REPEATED,
    )  # fmt: skip
    used = set()
    features = [frozenset(), frozenset({Feature.BLOCKED}), frozenset(Feature)]
    for design, aim, outcome, extra, nominal in itertools.product(
        designs, Aim, (None, *OutcomeKind), features, (False, True)
    ):
        advice = advise(dataclasses.replace(design, nominal=nominal), Answers(aim, outcome, extra))
        used.add(advice.rule_id)
        offered = [s.method for s in advice.suggestions]
        assert len(offered) == len(set(offered))
        assert [s.recommended for s in advice.suggestions].count(True) <= 1
        assert advice.recommended or advice.next_step
        if nominal:
            assert Method.DESCRIPTIVES not in offered
    assert used == {r.rule_id for r in RULES}


def test_a_repeated_measures_design_is_sent_to_a_summary_measure_before_any_test():
    for aim, outcome in itertools.product(Aim, (None, *OutcomeKind)):
        advice = advise(REPEATED, Answers(aim, outcome))
        if aim is Aim.DESCRIBE:  # described at each time (ADR-030, slice 3)
            if outcome is OutcomeKind.TIME_TO_EVENT:
                assert advice.rule_id == "G04"  # survival analysis is not available
            else:
                assert advice.rule_id == "G01"
                assert advice.recommended.method is Method.DESCRIPTIVES
            continue
        assert advice.rule_id == "G00" and advice.recommended is None, (aim, outcome)
        assert [s.method for s in advice.suggestions] in ([Method.DESCRIPTIVES], [])
        assert "summary measure" in advice.next_step


def test_the_rules_cannot_see_values_tests_or_p_values():
    """The inputs hold the design, answers and counts only (rasch-2011, zimmerman-2004)."""
    names = {f.name for c in (DesignFacts, GroupCount, Answers) for f in dataclasses.fields(c)}
    assert names == {
        "name", "design_type", "outcome", "levels", "control", "independent_units", "unit_kind",
        "counts", "declared_outcome", "nominal", "problems", "variables",
        "label", "with_value", "missing", "difference", "aim", "features",
    }  # fmt: skip


def test_the_adr_lists_the_same_rules_and_the_sources_are_catalogued():
    adr = ROOT / "docs/architecture/ADR-024-descriptive-statistics-and-guided-rules.md"
    text = adr.read_text(encoding="utf-8")
    assert re.findall(r"^\| `(G\d\d)` \|", text, re.M) == [r.rule_id for r in RULES]
    assert f"### The rules (version {RULES_VERSION})" in text
    catalogue = (ROOT / "docs/research/open_access_sources.json").read_text(encoding="utf-8")
    json.loads(catalogue)
    for info in METHODS.values():
        for source in info.sources:
            assert f'"{source}"' in catalogue


def test_every_choice_has_a_label():
    assert set(METHODS) == set(Method) and set(AIM_LABELS) == set(Aim)
    assert set(OUTCOME_LABELS) == set(OutcomeKind) and set(FEATURE_LABELS) == set(Feature)


def test_only_declared_levels_answer_for_the_user():
    level = MeasurementLevel
    assert outcome_kind_for([level.RATIO, level.INTERVAL]) is Q
    assert outcome_kind_for([level.RATIO, level.ORDINAL]) is ORD
    assert outcome_kind_for([level.ORDINAL, level.NOMINAL]) is OutcomeKind.COUNT_OR_CATEGORY
    assert outcome_kind_for([level.RATIO, None]) is None and outcome_kind_for([]) is None


def test_cautions_come_from_the_counts():
    def cautions(design, aim=Aim.COMPARE, outcome=Q):
        return " ".join(advise(design, Answers(aim, outcome)).cautions)

    small = facts(counts=(GroupCount("ctrl", 3, 0), GroupCount("trt", 3, 0)))
    assert "cannot give a p-value below 0.1" in cautions(small)  # 2 / C(6, 3)
    enough = facts(counts=(GroupCount("ctrl", 4, 0), GroupCount("trt", 4, 0)))
    assert cautions(enough) == ""  # 2 / C(8, 4) = 0.029
    lacking = facts(counts=(GroupCount("ctrl", 9, 1), GroupCount("trt", 1, 0)))
    text = cautions(lacking)
    assert "1 value(s) are missing" in text and "until every unit has a value" in text
    assert "needed in: trt." in text
    assert "state how many" in cautions(lacking, Aim.DESCRIBE)
    assert "need a control" in cautions(facts(levels=3, control=None), Aim.COMPARE_WITH_CONTROL)
    assert "need a control" not in cautions(THREE, Aim.COMPARE_WITH_CONTROL)
    pairs = (GroupCount("a", 6, 0), GroupCount("b", 5, 1), GroupCount("b − a", 5, 1, True))
    text = cautions(facts(DesignType.PAIRED, counts=pairs))
    assert "1 value(s) are missing" in text and "leave them out" in text
    assert "Wilcoxon signed-rank test cannot give a p-value below 0.062" in text
    assert "No analysis can run yet: not validated." in cautions(facts(problems=("not validated",)))


def test_smallest_rank_p_values_match_scipy():
    from scipy import stats

    for n1, n2 in ((2, 3), (3, 3), (4, 4), (3, 7)):
        exact = stats.mannwhitneyu(range(n1), range(50, 50 + n2), method="exact").pvalue
        assert smallest_p_mann_whitney(n1, n2) == pytest.approx(exact, rel=1e-12)
    for n in (1, 4, 5, 6, 9):
        exact = stats.wilcoxon([float(i) for i in range(1, n + 1)], method="exact").pvalue
        assert smallest_p_signed_rank(n) == pytest.approx(exact, rel=1e-12)

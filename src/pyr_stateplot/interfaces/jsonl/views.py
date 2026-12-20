"""JSON descriptions of project records, for display. Nothing is calculated here."""

from __future__ import annotations

from typing import Any

from pyr_stateplot.domain.analysis import AnalysisRun, comparisons_heading
from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.experiment import ExperimentInfo, MappingInfo, StoredValidation
from pyr_stateplot.domain.reporting import EFFECT_LABELS, limits_text, show_number
from pyr_stateplot.domain.result_tables import family_tables

Json = dict[str, Any]


def dataset_view(version: DatasetVersionInfo) -> Json:
    return {
        "dataset_version_id": version.dataset_version_id,
        "name": version.dataset_name,
        "version": version.version_number,
        "row_count": version.row_count,
        "sha256": version.sha256,
        "source_name": version.raw_file.original_name if version.raw_file else None,
        "columns": [
            {
                "column_id": c.column_id,
                "name": c.name,
                "type": str(c.data_type),
                "role": str(c.role) if c.role else None,
                "unit": c.unit,
            }
            for c in version.columns
        ],
    }


def experiment_view(
    info: ExperimentInfo, mappings: list[tuple[MappingInfo, StoredValidation | None]]
) -> Json:
    design = info.design
    return {
        "experiment_id": info.experiment_id,
        "name": design.name,
        "design_type": str(design.design_type),
        "pairing": None if design.pairing is None else str(design.pairing),
        "unit_type": design.unit_type,
        "units": len(design.units),
        "independent_units": design.independent_units,
        "independent_unit_kind": design.independent_unit_kind,
        "factors": [
            {
                "name": f.name,
                "kind": str(f.kind),
                "levels": list(f.levels),
                "reference_level": f.reference_level,
            }
            for f in design.factors
        ],
        "mappings": [
            {
                "dataset_version_id": m.mapping.dataset_version_id,
                "validation": None if v is None else str(v.validation.status),
            }
            for m, v in mappings
        ],
    }


def run_summary(run: AnalysisRun) -> Json:
    return {
        "analysis_id": run.analysis_id,
        "revision": run.revision,
        "name": run.name,
        "created_at": run.created_at,
        "status": str(run.execution.status),
        "failure_kind": str(run.execution.failure_kind) if run.execution.failure_kind else None,
        "message": run.execution.message,
        "review_status": str(run.review_status),
        "has_result": run.result is not None,
    }


def _table(title: str, headers: list[str], rows: list[list[str]]) -> Json:
    return {"title": title, "headers": headers, "rows": rows}


def _interval(low: float | None, high: float | None) -> str:
    return "not given" if low is None else f"{show_number(low)} to {show_number(high)}"


def run_view(run: AnalysisRun) -> Json:
    """The run with its tables as display text, beside the stored result at full precision."""
    view = run_summary(run) | {"result": None, "result_id": None, "tables": [], "warnings": []}
    view["engine"] = run.execution.runtime.get("version_string") or run.execution.engine
    result, welch = run.result, run.configuration.welch
    if result is None:
        return view
    view["result"] = result.to_dict()
    view["result_id"] = run.result_id
    view["warnings"] = list(result.warnings)
    tables = family_tables(run)
    if tables is not None:
        view["tables"] = [
            _table(t.title, list(t.headers), [[text for text, _ in row] for row in t.rows])
            for t in tables
        ]
        return view
    test = result.test
    view["tables"] = [
        _table(
            "Welch's ANOVA (equal variances not assumed)"
            if welch
            else "One-way ANOVA (equal variances assumed)",
            ["Statistic", "df1", "df2", "p", "Units", "Groups"],
            [
                [
                    f"F = {show_number(test.statistic)}",
                    str(test.df_numerator),
                    show_number(test.df_denominator),
                    show_number(test.p_value, p_value=True),
                    str(result.experimental_units),
                    str(result.group_count),
                ]
            ],
        ),
        _table(
            "Overall effect size",
            ["Effect size", "Value", "Interval", "Basis"],
            [
                [
                    EFFECT_LABELS.get(e.name, e.name),
                    show_number(e.value),
                    _interval(e.ci_lower, e.ci_upper),
                    e.basis,
                ]
                for e in result.effect_sizes
            ],
        ),
        _table(
            "Groups (experimental units)",
            ["Group", "n", "Mean", "SD"],
            [
                [g.group, str(g.n), show_number(g.mean), show_number(g.sd)]
                for g in result.group_summaries
            ],
        ),
        _table(
            comparisons_heading(run.configuration),  # type: ignore[arg-type]
            ["Comparison", "Difference", "Family-wise CI", "Adjusted p"],
            [
                [
                    f"{c.group_b} − {c.group_a}",
                    show_number(c.estimate),
                    limits_text(c.ci_lower, c.ci_upper, show_number),
                    show_number(c.p_adjusted, p_value=True),
                ]
                for c in result.comparisons
            ],
        ),
        _table(
            "Diagnostics (for review only)",
            ["Diagnostic", "Statistic", "p", "Note"],
            [
                [
                    d.label,
                    f"{d.statistic_name} = {show_number(d.statistic)}"
                    if d.computed
                    else "not computed",
                    show_number(d.p_value, p_value=True),
                    d.note,
                ]
                for d in result.diagnostics
            ],
        ),
    ]
    return view

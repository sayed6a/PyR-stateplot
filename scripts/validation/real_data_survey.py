"""Real-data survey: read the catalogued datasets whose terms allow it, recommend analyses,
assign each to PyR stateplot's tools and load them into a local validation project.

    uv run python scripts/validation/real_data_survey.py

Owner approval: 2026-11-16 ("read each dataset if available ... loaded to PyR stateplot").
Rules followed (CLAUDE.md sections 4 and 8):

* Licences/terms are checked at the source before anything is fetched; excluded or
  unresolved sources are not downloaded.
* Data are kept only in the git-ignored ``validation_data/`` folder; nothing external
  enters the repository. The tracked record holds provenance, licences, checksums,
  profiles and results, not the data.
* Source files are never edited. Files prepared for import (explicit unit identifiers
  added, NIST certified-value headers removed) are written separately and every
  preparation step is recorded.
* Analyses run only where the available tool (one-way ANOVA with Tukey HSD on
  independent units) matches the data. Other datasets are imported and, where a design
  applies, checked by the design validator; their recommended methods are recorded as
  pending tools.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
from scipy import stats

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from pyr_stateplot.bootstrap.services import (  # noqa: E402
    create_analysis_service,
    create_dataset_service,
    create_experiment_service,
    create_project_service,
)
from pyr_stateplot.domain.dataset import (  # noqa: E402
    ColumnRole,
    DataType,
    ImportOptions,
    ImportRequest,
    MeasurementLevel,
    SourceFormat,
)
from pyr_stateplot.domain.errors import DatasetImportError  # noqa: E402
from pyr_stateplot.domain.experiment import DatasetMapping  # noqa: E402

WORK = REPO / "validation_data"
SOURCES = WORK / "sources"
PREPARED = WORK / "prepared"
PROJECT_ROOT = WORK / "projects" / "Real-data validation"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "survey.json"
TODAY = dt.date.today().isoformat()
AGENT = "curl"  # generic on purpose: no project or owner details go to outside sites

NIST_BASE = "https://www.itl.nist.gov/div898/strd/anova/"
NIST_SETS = [
    "SiRstv", "SmLs01", "SmLs02", "SmLs03", "AtmWtAg", "SmLs04", "SmLs05", "SmLs06",
    "SmLs07", "SmLs08", "SmLs09",
]  # fmt: skip
NIST_DIFFICULTY = {
    "SiRstv": "lower", "SmLs01": "lower", "SmLs02": "lower", "SmLs03": "lower",
    "AtmWtAg": "average", "SmLs04": "average", "SmLs05": "average", "SmLs06": "average",
    "SmLs07": "higher", "SmLs08": "higher", "SmLs09": "higher",
}  # fmt: skip
# Declared before comparison: every certified quantity must agree to at least
# MIN_LRE significant digits (log relative error). The threshold is a provisional,
# project-chosen criterion for review, not a NIST pass mark.
MIN_LRE = 6.0
LRE_CAP = 15.0
SCRIPT = REPO / "src/pyr_stateplot/infrastructure/statistics/scripts/one_way_anova.R"
SCRIPT_SHA256 = hashlib.sha256(SCRIPT.read_bytes()).hexdigest()


# ----------------------------------------------------------------------- helpers
def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def file_record(path: Path, **extra: Any) -> dict[str, Any]:
    return {
        "path": path.relative_to(WORK).as_posix(),
        "sha256": sha256(path),
        "size_bytes": path.stat().st_size,
        **extra,
    }


def fetch(url: str, dest: Path) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        subprocess.run(  # noqa: S603 (argument list, no shell)
            ["curl", "-sSL", "--fail", "-m", "120", "-A", AGENT, "-o", str(dest), url],
            check=True,
        )
    # The file's own date, not today's: a cached file keeps the day it was downloaded.
    retrieved = dt.date.fromtimestamp(dest.stat().st_mtime).isoformat()
    return file_record(dest, url=url, retrieved_on=retrieved)


def r_export(code: str) -> None:
    rscript = shutil.which("Rscript")
    if rscript is None:
        raise SystemExit("Rscript not on PATH")
    subprocess.run([rscript, "--vanilla", "-e", code], check=True)  # noqa: S603


def lre(value: float, certified: float) -> float:
    """Log relative error (number of agreeing significant digits), capped at 15."""
    if value == certified:
        return LRE_CAP
    if certified == 0:
        return min(LRE_CAP, -math.log10(abs(value)))
    return min(LRE_CAP, -math.log10(abs(value - certified) / abs(certified)))


def exact_anova(responses: list[str], groups: list[str]) -> dict[str, float]:
    """One-way ANOVA of the stored doubles in exact rational arithmetic."""
    from fractions import Fraction

    values = [Fraction(float(x)) for x in responses]
    levels = sorted(set(groups))
    sizes = {lv: groups.count(lv) for lv in levels}
    grand = sum(values) / len(values)
    means = {
        lv: sum(v for v, g in zip(values, groups, strict=True) if g == lv) / sizes[lv]
        for lv in levels
    }
    ss_b = sum(sizes[lv] * (means[lv] - grand) ** 2 for lv in levels)
    ss_w = sum((v - means[g]) ** 2 for v, g in zip(values, groups, strict=True))
    df_b, df_w = len(levels) - 1, len(values) - len(levels)
    return {
        "ss_between": float(ss_b),
        "ss_within": float(ss_w),
        "ms_between": float(ss_b / df_b),
        "ms_within": float(ss_w / df_w),
        "f": float((ss_b / df_b) / (ss_w / df_w)),
        "r_squared": float(ss_b / (ss_b + ss_w)),
        "residual_sd": math.sqrt(float(ss_w / df_w)),
    }


def nist_compare(
    certified: dict[str, float], summary: dict[str, Any], exact: dict[str, float]
) -> dict[str, Any]:
    ss_b, ss_w = summary["ss_between"], summary["ss_within"]
    computed = {
        "df_between": summary["df"][0],
        "df_within": summary["df"][1],
        "ss_between": ss_b,
        "ss_within": ss_w,
        "ms_between": summary["ms_between"],
        "ms_within": summary["ms_within"],
        "f": summary["f"],
        "r_squared": ss_b / (ss_b + ss_w),
        "residual_sd": math.sqrt(summary["ms_within"]),
    }
    values = {
        key: {
            "pyr": computed[key],
            "certified": value,
            "lre": lre(computed[key], value),
            # What exact arithmetic on the stored 64-bit values gives, and how far that is
            # from the certified (decimal) value: the ceiling for double-precision input.
            "exact_for_stored_doubles": exact.get(key, value),
            "lre_vs_exact_stored": lre(computed[key], exact.get(key, value)),
            "representation_ceiling_lre": lre(exact.get(key, value), value),
        }
        for key, value in certified.items()
    }
    minimum = min(v["lre"] for v in values.values())
    return {
        "reference": "NIST StRD certified values",
        "min_lre_vs_exact_stored": min(v["lre_vs_exact_stored"] for v in values.values()),
        "representation_ceiling_min_lre": min(
            v["representation_ceiling_lre"] for v in values.values()
        ),
        "criterion": f"LRE >= {MIN_LRE} for every certified quantity, declared before comparison",
        "values": values,
        "min_lre": minimum,
        "meets_criterion": minimum >= MIN_LRE,
    }


def profile(frame: pd.DataFrame) -> dict[str, Any]:
    columns = []
    for name in frame.columns:
        series = frame[name]
        entry: dict[str, Any] = {
            "name": str(name),
            "dtype": str(series.dtype),
            "missing": int(series.isna().sum()),
            "distinct": int(series.nunique(dropna=True)),
        }
        if series.dtype == object and entry["distinct"] <= 12:
            entry["levels"] = sorted(map(str, series.dropna().unique()))
        columns.append(entry)
    return {"rows": int(len(frame)), "columns": columns}


# -------------------------------------------------------------- catalogue of reads
def nist_parse(path: Path) -> tuple[dict[str, float], list[tuple[str, str]], dict[str, str]]:
    lines = path.read_text(encoding="ascii").splitlines()
    certified: dict[str, float] = {}
    for line in lines:
        between = re.match(r"^Between \S+\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)", line)
        within = re.match(r"^Within \S+\s+(\d+)\s+(\S+)\s+(\S+)", line)
        if between:
            certified.update(
                df_between=float(between.group(1)),
                ss_between=float(between.group(2)),
                ms_between=float(between.group(3)),
                f=float(between.group(4)),
            )
        elif within:
            certified.update(
                df_within=float(within.group(1)),
                ss_within=float(within.group(2)),
                ms_within=float(within.group(3)),
            )
        elif "Certified R-Squared" in line:
            certified["r_squared"] = float(line.split()[-1])
        elif "Standard Deviation" in line and "Certified" not in line:
            certified["residual_sd"] = float(line.split()[-1])
    # The header states where the data are: "Data (lines 61 to 85)", 1-based.
    span = next(
        re.search(r"Data\s+\(lines (\d+) to (\d+)\)", line)
        for line in lines
        if re.search(r"Data\s+\(lines (\d+) to (\d+)\)", line)
    )
    first, last = int(span.group(1)), int(span.group(2))
    header = lines[first - 2].split()[1:]  # "Data:  Instrument  Resistance"
    rows = [tuple(line.split()) for line in lines[first - 1 : last] if line.strip()]
    if any(len(row) != 2 for row in rows) or len(rows) != last - first + 1:
        raise ValueError(f"{path.name}: unexpected data layout")
    if len(certified) != 9:
        raise ValueError(f"{path.name}: certified values incomplete: {sorted(certified)}")
    meta = {"factor": header[0], "response": header[1]}
    return certified, rows, meta  # values kept as the exact decimal text of the file


def acquire() -> list[dict[str, Any]]:
    """Fetch or export each readable dataset; returns one record per dataset."""
    records: list[dict[str, Any]] = []

    # NIST StRD ANOVA (SRD 140): certified one-way ANOVA results.
    for name in NIST_SETS:
        raw = fetch(NIST_BASE + f"{name}.dat", SOURCES / "nist-strd-anova" / f"{name}.dat")
        certified, rows, meta = nist_parse(SOURCES / "nist-strd-anova" / f"{name}.dat")
        prepared = PREPARED / "nist" / f"{name}.csv"
        prepared.parent.mkdir(parents=True, exist_ok=True)
        with prepared.open("w", encoding="utf-8", newline="") as handle:
            handle.write("observation_id,treatment,response\n")
            for i, (treatment, response) in enumerate(rows, start=1):
                handle.write(f"obs{i:05d},T{treatment},{response}\n")
        records.append(
            {
                "id": f"nist-strd-anova/{name}",
                "catalog_id": "nist-strd-anova",
                "files": [raw],
                "prepared": file_record(
                    prepared,
                    steps=[
                        "removed the NIST header and certified-value block",
                        "added observation_id (one row per measurement, as published)",
                        f"treatment codes prefixed with 'T' (column {meta['factor']})",
                        f"response {meta['response']} copied as the exact decimal text",
                    ],
                ),
                "certified": certified,
                "difficulty": NIST_DIFFICULTY[name],
            }
        )

    # palmerpenguins v0.1.0 (CC0-1.0).
    base = "https://raw.githubusercontent.com/allisonhorst/palmerpenguins/v0.1.0/inst/extdata/"
    records.append(
        {
            "id": "palmerpenguins",
            "catalog_id": "palmerpenguins",
            "files": [
                fetch(base + "penguins_raw.csv", SOURCES / "palmerpenguins" / "penguins_raw.csv"),
                fetch(base + "penguins.csv", SOURCES / "palmerpenguins" / "penguins.csv"),
            ],
        }
    )

    # UCI datasets (CC BY 4.0): original archives, plus UCI's CSV export for concrete.
    uci = {
        "uci-iris": "https://archive.ics.uci.edu/static/public/53/iris.zip",
        "uci-wine-quality": "https://archive.ics.uci.edu/static/public/186/wine+quality.zip",
        "uci-bike-sharing": "https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip",
        "uci-concrete-strength": "https://archive.ics.uci.edu/static/public/165/concrete+compressive+strength.zip",
    }  # fmt: skip
    for dataset_id, url in uci.items():
        archive = SOURCES / dataset_id / url.rsplit("/", 1)[1]
        files = [fetch(url, archive)]
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.namelist():
                if member.endswith("/") or member.startswith("__MACOSX"):
                    continue
                target = SOURCES / dataset_id / "extracted" / Path(member).name
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(bundle.read(member))
                files.append(file_record(target, from_archive=archive.name, member=member))
        if dataset_id == "uci-concrete-strength":
            files.append(
                fetch(
                    "https://archive.ics.uci.edu/static/public/165/data.csv",
                    SOURCES / dataset_id / "uci_data.csv",
                )
            )
        records.append({"id": dataset_id, "catalog_id": dataset_id, "files": files})

    # Datasets shipped with the installed R packages (read locally; not redistributed).
    exports = {
        "r-plantgrowth": (
            "PlantGrowth",
            "d <- datasets::PlantGrowth; d <- data.frame(plant_id = sprintf('P%02d', "
            "seq_len(nrow(d))), d)",
        ),
        "r-insectsprays": (
            "InsectSprays",
            "d <- datasets::InsectSprays; d <- data.frame(plot_id = sprintf('S%02d', "
            "seq_len(nrow(d))), d)",
        ),
        "r-chickweight": (
            "ChickWeight",
            "d <- as.data.frame(datasets::ChickWeight); d$Chick <- as.character(d$Chick)",
        ),
        "orange-tree-growth": (
            "Orange",
            "d <- as.data.frame(datasets::Orange); d$Tree <- as.character(d$Tree)",
        ),
        "sleepstudy-lme4": ("sleepstudy", "d <- lme4::sleepstudy"),
        "rats-tumor-survival": ("rats", "d <- survival::rats"),
        "pbc-survival": ("pbc", "d <- survival::pbc"),
        # added 2026-12-12 with the owner's approval, as Student's (1908) published example
        "r-sleep": (
            "sleep",
            "d <- datasets::sleep; d$ID <- as.character(d$ID); d$group <- as.character(d$group)",
        ),
    }
    for dataset_id, (name, code) in exports.items():
        target = SOURCES / dataset_id / f"{name}.csv"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            r_export(
                f"{code}; utils::write.csv(d, '{target.as_posix()}', row.names = FALSE, na = '')"
            )
        records.append(
            {
                "id": dataset_id,
                "catalog_id": dataset_id,
                "files": [
                    file_record(
                        target,
                        exported_with="R 4.5.2 utils::write.csv (row.names = FALSE, na = '')",
                        steps=["identifier column added: one row per plant/plot as documented"]
                        if dataset_id in ("r-plantgrowth", "r-insectsprays")
                        else ["factor identifiers written as text"],
                    )
                ],
            }
        )
    return records


# ------------------------------------------------------------------- PyR loading
@dataclasses.dataclass
class Loader:
    projects: Any = None
    datasets: Any = None
    experiments: Any = None
    analyses: Any = None
    session: Any = None
    import_notes: dict[str, Any] = dataclasses.field(default_factory=dict)

    def open(self) -> None:
        self.projects = create_project_service()
        self.datasets = create_dataset_service()
        self.experiments = create_experiment_service()
        self.analyses = create_analysis_service()
        if not PROJECT_ROOT.exists():
            PROJECT_ROOT.parent.mkdir(parents=True, exist_ok=True)
            self.projects.create_project(
                PROJECT_ROOT,
                "Real-data validation",
                "Catalogued real datasets read on 2026-11-16 (owner-approved); local only",
            )
        if self.projects.inspect_project(PROJECT_ROOT).pending_migrations:
            self.projects.migrate_project(PROJECT_ROOT)  # keeps a backup of the database
        self.session = self.projects.open_project(PROJECT_ROOT)

    def close(self) -> None:
        if self.session is not None:
            self.session.close()

    def load(
        self,
        path: Path,
        name: str,
        *,
        delimiter: str = ",",
        roles: dict[str, ColumnRole] | None = None,
        types: dict[str, DataType] | None = None,
        levels: dict[str, MeasurementLevel] | None = None,
        missing_tokens: tuple[str, ...] = (),
    ) -> Any:
        existing = {v.dataset_name: v for v in self.datasets.list_datasets(self.session)}
        if name in existing:
            return existing[name]
        options = ImportOptions(
            SourceFormat.DELIMITED, delimiter=delimiter, missing_tokens=missing_tokens
        )
        preview = self.datasets.preview_import(self.session, path, options)
        if preview.has_errors:
            raise RuntimeError(f"{name}: {[i.message for i in preview.issues]}")
        specs = []
        for spec in preview.suggested_specs():
            # Every column, as when the recorded results were made (blank ones included).
            changes: dict[str, Any] = {"include": True}
            if roles and spec.name in roles:
                changes["role"] = roles[spec.name]
            if types and spec.name in types:
                changes["data_type"] = types[spec.name]
            if levels and spec.name in levels:
                changes["measurement_level"] = levels[spec.name]
            specs.append(dataclasses.replace(spec, **changes))
        request = ImportRequest(path, preview.options, tuple(specs), name, None, preview.sha256)
        try:
            return self.datasets.import_dataset(self.session, request)
        except DatasetImportError as exc:
            # As a user would: read the refusal, re-declare the columns it names, retry.
            redeclared = {}
            for issue in exc.issues:
                if issue.code == "type_mismatch" and issue.column:
                    hint = issue.user_action or ""
                    redeclared[issue.column] = (
                        DataType.FLOAT64 if "have decimals" in hint else DataType.STRING
                    )
            self.import_notes[name] = {
                "first_attempt": "refused",
                "issues": [i.to_dict() for i in exc.issues],
                "redeclared_types": {k: str(v) for k, v in redeclared.items()},
            }
            if not redeclared:
                raise
            specs = [
                dataclasses.replace(s, data_type=redeclared[s.name]) if s.name in redeclared else s
                for s in specs
            ]
            request = dataclasses.replace(request, columns=tuple(specs))
            return self.datasets.import_dataset(self.session, request)

    def design(
        self,
        version: Any,
        unit: str,
        group: str,
        outcome: str,
        *,
        name: str,
        independence_basis: str,
        reference: str | None = None,
        unit_type: str = "experimental unit",
    ) -> dict[str, Any]:
        ids = {c.name: c.column_id for c in version.columns}
        proposal = self.experiments.propose_design(
            self.session, version.dataset_version_id, ids[unit], ids[group], name=name,
            unit_type=unit_type,
        )  # fmt: skip
        record: dict[str, Any] = {
            "proposed_units": len(proposal.design.units),
            "data_rows": proposal.row_count,
            "levels": list(proposal.design.factors[0].levels),
            "proposal_issues": [i.to_dict() for i in proposal.issues],
        }
        if proposal.has_errors:
            record["experiment"] = None
            record["note"] = "Design not created: the proposal has errors (see issues)"
            return record
        existing = [
            e for e in self.experiments.list_experiments(self.session) if e.design.name == name
        ]
        if existing:
            info = existing[0]
        else:
            factor = proposal.design.factors[0]
            design = dataclasses.replace(
                proposal.design,
                independence_confirmed=True,
                replicate_role=independence_basis,
                factors=(dataclasses.replace(factor, reference_level=reference),),
            )
            mapping = DatasetMapping(
                version.dataset_version_id, ids[unit], ((factor.name, ids[group]),), (ids[outcome],)
            )
            info = self.experiments.create_experiment(self.session, design, mapping)
        stored = self.experiments.latest_validation(
            self.session, info.experiment_id, version.dataset_version_id
        )
        record.update(
            experiment_id=info.experiment_id,
            independence_basis=independence_basis,
            validation_status=str(stored.validation.status),
            validation_issues=[i.to_dict() for i in stored.validation.issues],
        )
        return record

    def anova(self, experiment_id: str, version: Any) -> Any:
        # NIST certifies the classical F test, so the survey asks for it explicitly.
        plan = self.analyses.plan_one_way_anova(
            self.session, experiment_id, version.dataset_version_id, variance_model="equal"
        )
        if not plan.ready:
            return {"ran": False, "plan_issues": [i.to_dict() for i in plan.issues]}
        runs = self.history(version)
        current = runs[-1] if runs else None
        if current is None:
            return self.analyses.run(self.session, plan)
        if current.execution.runtime.get("script_sha256") != SCRIPT_SHA256:
            # The engine script changed since the last run: record a new revision and keep
            # the earlier one, so both appear in the project's history.
            return self.analyses.rerun(self.session, current)
        return current

    def history(self, version: Any) -> list[Any]:
        return [
            r
            for r in self.analyses.list_runs(self.session)
            if r.configuration.dataset_version_id == version.dataset_version_id
            and not r.configuration.welch
        ]


def run_summary(run: Any) -> dict[str, Any]:
    result = run.result
    out: dict[str, Any] = {
        "analysis_id": run.analysis_id,
        "revision": run.revision,
        "execution_status": str(run.execution.status),
        "review_status": str(run.review_status),
        "runtime": {
            k: run.execution.runtime.get(k)
            for k in ("version", "packages", "lock_status", "script_sha256")
        },
    }
    if result is not None:
        test = result.test
        out.update(
            units=result.experimental_units,
            groups=[
                {"group": g.group, "n": g.n, "mean": g.mean, "sd": g.sd}
                for g in result.group_summaries
            ],
            f=test.statistic,
            df=[test.df_numerator, test.df_denominator],
            p=test.p_value,
            ss_between=test.sum_sq_between,
            ss_within=test.sum_sq_within,
            ms_between=test.mean_sq_between,
            ms_within=test.mean_sq_within,
            tukey=[
                {
                    "comparison": f"{c.group_b} - {c.group_a}",
                    "estimate": c.estimate,
                    "ci": [c.ci_lower, c.ci_upper],
                    "p_adjusted": c.p_adjusted,
                }
                for c in result.comparisons
            ],
            diagnostics={d.diagnostic_id: [d.statistic, d.p_value] for d in result.diagnostics},
            warnings=list(result.warnings),
        )
    else:
        out["failure"] = {"kind": str(run.execution.failure_kind), "message": run.execution.message}
    return out


# ---------------------------------------------------------------------- analysis
def main() -> int:
    records = {r["id"]: r for r in acquire()}
    loader = Loader()
    loader.open()
    try:
        # NIST: one-way ANOVA against certified values.
        for name in NIST_SETS:
            record = records[f"nist-strd-anova/{name}"]
            path = PREPARED / "nist" / f"{name}.csv"
            frame = pd.read_csv(path, dtype={"response": str})
            record["profile"] = profile(frame)
            version = loader.load(
                path,
                f"NIST StRD {name}",
                roles={
                    "observation_id": ColumnRole.EXPERIMENTAL_UNIT_ID,
                    "treatment": ColumnRole.GROUP,
                    "response": ColumnRole.OUTCOME,
                },
                types={"response": DataType.FLOAT64},
            )
            design = loader.design(
                version, "observation_id", "treatment", "response",
                name=f"NIST StRD {name}",
                independence_basis="replicate measurement treated as independent by the "
                "certified one-way model (NIST StRD)",
                unit_type="measurement",
            )  # fmt: skip
            record["pyr"] = {"dataset_version_id": version.dataset_version_id, "design": design}
            loader.anova(design["experiment_id"], version)
            exact = exact_anova(frame["response"].tolist(), frame["treatment"].tolist())
            revisions = []
            for run in loader.history(version):
                summary = run_summary(run)
                comparison = nist_compare(record["certified"], summary, exact)
                revisions.append({"analysis": summary, "comparison": comparison})
            record["pyr"]["revisions"] = revisions

        # PlantGrowth: one-way ANOVA with Tukey; SciPy as an independent implementation.
        record = records["r-plantgrowth"]
        path = SOURCES / "r-plantgrowth" / "PlantGrowth.csv"
        frame = pd.read_csv(path)
        record["profile"] = profile(frame)
        version = loader.load(
            path, "PlantGrowth (R datasets)",
            roles={"plant_id": ColumnRole.EXPERIMENTAL_UNIT_ID, "group": ColumnRole.GROUP,
                   "weight": ColumnRole.OUTCOME},
            levels={"weight": MeasurementLevel.RATIO},
        )  # fmt: skip
        design = loader.design(
            version, "plant_id", "group", "weight", name="PlantGrowth",
            independence_basis="one plant per row, plants assigned to one of three conditions "
            "(R documentation; Dobson 1983)", reference="ctrl", unit_type="plant",
        )  # fmt: skip
        run = loader.anova(design["experiment_id"], version)
        summary = run_summary(run)
        samples = [
            frame.loc[frame.group == g, "weight"].to_numpy() for g in ("ctrl", "trt1", "trt2")
        ]
        scipy_f = stats.f_oneway(*samples)
        scipy_t = stats.tukey_hsd(*samples)
        record["pyr"] = {
            "dataset_version_id": version.dataset_version_id,
            "design": design,
            "analysis": summary,
        }
        record["comparison"] = {
            "reference": "SciPy f_oneway and tukey_hsd (independent implementation); no published "
            "numerical reference was accessed (Dobson 1983 not available here)",
            "f_scipy": scipy_f.statistic,
            "p_scipy": scipy_f.pvalue,
            "f_rel_diff": abs(summary["f"] - scipy_f.statistic) / scipy_f.statistic,
            "p_rel_diff": abs(summary["p"] - scipy_f.pvalue) / scipy_f.pvalue,
            "tukey_p_scipy": {
                "trt1 - ctrl": scipy_t.pvalue[1, 0],
                "trt2 - ctrl": scipy_t.pvalue[2, 0],
                "trt2 - trt1": scipy_t.pvalue[2, 1],
            },
        }

        # The recommended analysis for these data: Welch's F with Games-Howell.
        welch_runs = [
            r
            for r in loader.analyses.list_runs(loader.session)
            if r.configuration.dataset_version_id == version.dataset_version_id
            and r.configuration.welch
            and r.execution.runtime.get("script_sha256") == SCRIPT_SHA256
        ]
        welch_run = (
            welch_runs[-1]
            if welch_runs
            else loader.analyses.run(
                loader.session,
                loader.analyses.plan_one_way_anova(
                    loader.session,
                    design["experiment_id"],
                    version.dataset_version_id,
                    variance_model="welch",
                ),
            )
        )
        record["pyr"]["welch_analysis"] = run_summary(welch_run)
        record["pyr"]["draft_text"] = loader.analyses.manuscript_text(
            loader.session, welch_run
        ).as_text()

        # Datasets whose structure fits the design validator; ANOVA not the recommended method.
        record = records["r-insectsprays"]
        path = SOURCES / "r-insectsprays" / "InsectSprays.csv"
        record["profile"] = profile(pd.read_csv(path))
        version = loader.load(
            path, "InsectSprays (R datasets)",
            roles={"plot_id": ColumnRole.EXPERIMENTAL_UNIT_ID, "spray": ColumnRole.GROUP,
                   "count": ColumnRole.OUTCOME},
        )  # fmt: skip
        design = loader.design(
            version, "plot_id", "spray", "count", name="InsectSprays",
            independence_basis="one experimental plot per row (Beall 1942, R documentation)",
            unit_type="plot",
        )  # fmt: skip
        plan = loader.analyses.plan_one_way_anova(
            loader.session, design["experiment_id"], version.dataset_version_id
        )
        record["pyr"] = {
            "dataset_version_id": version.dataset_version_id,
            "design": design,
            "anova_not_run": "count outcome with variance increasing with the mean; the "
            "recommended analyses (count GLM, or a documented variance-stabilising transformation "
            "as in Beall 1942) are not yet available",
            "anova_plan_ready": plan.ready,
        }

        record = records["uci-iris"]
        raw = SOURCES / "uci-iris" / "extracted" / "iris.data"
        frame = pd.read_csv(
            raw, header=None,
            names=["sepal_length_cm", "sepal_width_cm", "petal_length_cm", "petal_width_cm",
                   "class"],
        ).dropna(how="all")  # fmt: skip
        prepared = PREPARED / "uci-iris.csv"
        frame.insert(0, "plant_id", [f"I{i:03d}" for i in range(1, len(frame) + 1)])
        frame.to_csv(prepared, index=False)
        record["prepared"] = file_record(
            prepared,
            steps=["column names from iris.names added (the source file has no header)",
                   "blank trailing line ignored", "plant_id added: one plant per row"],
        )  # fmt: skip
        record["profile"] = profile(frame)
        version = loader.load(
            prepared, "Iris (UCI)",
            roles={"plant_id": ColumnRole.EXPERIMENTAL_UNIT_ID, "class": ColumnRole.GROUP,
                   "sepal_length_cm": ColumnRole.OUTCOME},
        )  # fmt: skip
        record["pyr"] = {
            "dataset_version_id": version.dataset_version_id,
            "design": loader.design(
                version, "plant_id", "class", "sepal_length_cm", name="Iris species",
                independence_basis="one plant per row (UCI record)", unit_type="plant",
            ),
            "anova_not_run": "the recommended analyses are multivariate (MANOVA/discriminant "
            "analysis, PCA) and the UCI data differ from Fisher's published values",
        }  # fmt: skip

        record = records["palmerpenguins"]
        raw = SOURCES / "palmerpenguins" / "penguins_raw.csv"
        frame = pd.read_csv(raw)
        record["profile"] = profile(frame)
        record["individual_id_repeats"] = int(frame["Individual ID"].duplicated().sum())
        version = loader.load(
            raw, "Palmer penguins (raw, v0.1.0)", missing_tokens=("NA",),
            roles={"Individual ID": ColumnRole.IDENTIFIER, "Species": ColumnRole.GROUP,
                   "Body Mass (g)": ColumnRole.OUTCOME},
            types={"Body Mass (g)": DataType.FLOAT64},
        )  # fmt: skip
        ids = {c.name: c.column_id for c in version.columns}
        by_id = loader.experiments.propose_design(
            loader.session, version.dataset_version_id, ids["Individual ID"], ids["Species"],
            name="Penguin species (Individual ID)",
        )  # fmt: skip
        composite = frame["studyName"] + "/" + frame["Species"] + "/" + frame["Individual ID"]
        record["pyr"] = {
            "dataset_version_id": version.dataset_version_id,
            "proposal_by_individual_id": {
                "proposed_units": len(by_id.design.units),
                "data_rows": by_id.row_count,
                "issues": [i.to_dict() for i in by_id.issues],
            },
            "composite_identifier": {
                "columns": ["studyName", "Species", "Individual ID"],
                "unique": bool(composite.is_unique),
                "same_species_id_in_two_seasons": int(
                    (frame.groupby(["Species", "Individual ID"]).studyName.nunique() > 1).sum()
                ),
            },
            "design": None,
            "note": "No design created: Individual ID is reused across studies and species; the "
            "composite study/species/ID is unique, but whether the same bird was sampled in two "
            "seasons is not documented, so independence needs scientific review. Body mass is "
            "also missing for 2 birds, which the ANOVA would refuse.",
        }

        # Repeated-measures datasets: the design proposal must not count rows as units.
        repeated = {
            "r-chickweight": (
                "ChickWeight.csv",
                "ChickWeight (R datasets)",
                "Chick",
                "Diet",
                "weight",
            ),
            "orange-tree-growth": (
                "Orange.csv",
                "Orange (R datasets)",
                "Tree",
                "Tree",
                "circumference",
            ),
            "sleepstudy-lme4": (
                "sleepstudy.csv",
                "sleepstudy (lme4)",
                "Subject",
                "Days",
                "Reaction",
            ),
        }
        for dataset_id, (file_name, name, unit, group, outcome) in repeated.items():
            record = records[dataset_id]
            path = SOURCES / dataset_id / file_name
            record["profile"] = profile(pd.read_csv(path))
            version = loader.load(path, name, types={unit: DataType.STRING})
            entry = {"dataset_version_id": version.dataset_version_id}
            if group != unit:
                entry["design_check"] = loader.design(
                    version, unit, group, outcome, name=name,
                    independence_basis="not applicable: repeated measurements",
                )  # fmt: skip
            record["pyr"] = entry

        # Other datasets: imported (and profiled) for the methods that are still pending.
        others = {
            "rats-tumor-survival": [("rats.csv", "rats (survival)", ",")],
            "pbc-survival": [("pbc.csv", "pbc (survival)", ",")],
            "uci-wine-quality": [
                ("extracted/winequality-red.csv", "Wine quality red (UCI)", ";"),
                ("extracted/winequality-white.csv", "Wine quality white (UCI)", ";"),
            ],
            "uci-bike-sharing": [
                ("extracted/day.csv", "Bike sharing day (UCI)", ","),
                ("extracted/hour.csv", "Bike sharing hour (UCI)", ","),
            ],
            "uci-concrete-strength": [("uci_data.csv", "Concrete strength (UCI)", ",")],
        }
        for dataset_id, files in others.items():
            record = records[dataset_id]
            record["pyr"] = {"imported": []}
            record["profile"] = {}
            for file_name, name, delimiter in files:
                path = SOURCES / dataset_id / file_name
                record["profile"][file_name] = profile(pd.read_csv(path, sep=delimiter))
                version = loader.load(path, name, delimiter=delimiter)
                record["pyr"]["imported"].append(
                    {"name": name, "dataset_version_id": version.dataset_version_id,
                     "rows": version.row_count, "columns": version.column_count}
                )  # fmt: skip

        report = loader.projects.inspect_project(PROJECT_ROOT)
        summary = {
            "surveyed_on": TODAY,
            "import_notes": loader.import_notes,
            "project": str(PROJECT_ROOT.relative_to(REPO)),
            "project_integrity_issues": [i.code for i in report.issues],
            "records": list(records.values()),
        }
    finally:
        loader.close()
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    RECORD.write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {RECORD.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

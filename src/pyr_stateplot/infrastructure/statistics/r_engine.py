"""R statistics engine: runtime check, input staging, execution and response validation.

Data reach R as a staged CSV with one row per experimental unit (audit A-13: R's
arrow package is not part of the environment). The response column is written
as C99 hexadecimal doubles (``float.hex``), which R parses exactly, so R analyses
the same bits that are stored in the Parquet file. Results come back as JSON with
17 significant digits, which round-trips doubles exactly.

A process that exits with status 0 is not trusted on that basis: the output file
must exist, parse, match the schema, echo the request identifiers and be
consistent with the data that were sent.
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from importlib import resources
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pyr_stateplot.domain.analysis import (
    PROTOCOL_VERSION,
    AnalysisConfiguration,
    AnovaInput,
    EngineOutcome,
    ExecutionStatus,
    FailureKind,
    PostHocMethod,
    RuntimeCheck,
    RuntimeInfo,
    check_result_consistency,
)
from pyr_stateplot.domain.comparisons import (
    ComparisonConfiguration,
    PairedInput,
    check_comparison_consistency,
)
from pyr_stateplot.domain.correlation import (
    CorrelationConfiguration,
    check_correlation_consistency,
)
from pyr_stateplot.domain.descriptives import (
    DescriptivesConfiguration,
    DescriptivesInput,
    check_descriptives_consistency,
)
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisConfiguration, check_kw_consistency
from pyr_stateplot.domain.linear_regression import (
    RegressionConfiguration,
    check_regression_consistency,
)
from pyr_stateplot.domain.measured_variables import VariablesInput
from pyr_stateplot.domain.two_way import (
    TwoWayConfiguration,
    TwoWayInput,
    check_two_way_consistency,
)
from pyr_stateplot.infrastructure.statistics.comparison_schemas import (
    ComparisonRequest,
    ComparisonSettings,
    comparison_response_from_json,
)
from pyr_stateplot.infrastructure.statistics.descriptives_schemas import (
    DescriptivesRequest,
    DescriptivesSettings,
    descriptives_response_from_json,
)
from pyr_stateplot.infrastructure.statistics.kruskal_schemas import (
    KruskalWallisRequest,
    KruskalWallisSettings,
    kruskal_wallis_response_from_json,
)
from pyr_stateplot.infrastructure.statistics.r_process import bounded_environment, run_process
from pyr_stateplot.infrastructure.statistics.schemas import (
    AnalysisRequest,
    RequestColumns,
    RequestSettings,
    response_from_json,
)
from pyr_stateplot.infrastructure.statistics.two_way_schemas import (
    TwoWayRequest,
    TwoWaySettings,
    two_way_response_from_json,
)
from pyr_stateplot.infrastructure.statistics.variables_schemas import (
    CorrelationRequest,
    CorrelationSettings,
    RegressionRequest,
    RegressionSettings,
    correlation_response_from_json,
    regression_response_from_json,
)

SCRIPT_PACKAGE = "pyr_stateplot.infrastructure.statistics.scripts"
# What R says when it cannot get memory (Linux and macOS, then the macOS and Windows limits).
_NO_MEMORY = ("cannot allocate vector", "vector memory", "cannot allocate memory")
ONE_WAY_ANOVA_SCRIPT = "one_way_anova.R"
MIN_R_VERSION = (4, 5)  # ADR-005
REQUIRED_PACKAGES = ("jsonlite",)
TWO_GROUP_SCRIPT = "two_group.R"
TWO_WAY_SCRIPT = "two_way_anova.R"
KRUSKAL_WALLIS_SCRIPT = "kruskal_wallis.R"
CORRELATION_SCRIPT = "correlation.R"
LINEAR_REGRESSION_SCRIPT = "linear_regression.R"
DESCRIPTIVES_SCRIPT = "descriptives.R"
R_SCRIPTS = (
    ONE_WAY_ANOVA_SCRIPT, TWO_GROUP_SCRIPT, TWO_WAY_SCRIPT, KRUSKAL_WALLIS_SCRIPT,
    CORRELATION_SCRIPT, LINEAR_REGRESSION_SCRIPT, DESCRIPTIVES_SCRIPT,
)  # fmt: skip
STAGED_COLUMNS = ("unit_id", "group", "response")
STAGED_PAIR_COLUMNS = ("pair_id", "unit_first", "unit_second", "first", "second")
STAGED_TWO_WAY_COLUMNS = ("unit_id", "factor_a", "factor_b", "response")
STAGED_SERIES_COLUMNS = ("unit_id", "series", "value")
PROBE = (
    'cat("R_VERSION", paste(R.version$major, R.version$minor, sep = "."), sep = "\\t"); cat("\\n");'
    'cat("R_VERSION_STRING", R.version.string, sep = "\\t"); cat("\\n");'
    'cat("PLATFORM", R.version$platform, sep = "\\t"); cat("\\n");'
    'for (p in c("jsonlite", "mvtnorm", "stats")) { v <- if (requireNamespace(p, quietly = TRUE)) '
    'utils::packageDescription(p, fields = "Version") else "MISSING"; '
    'cat("PACKAGE", p, v, sep = "\\t");'
    ' cat("\\n") };'
    'cat("LIBPATH", .libPaths(), sep = "\\t"); cat("\\n")'
)


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split(".") if part.isdigit())


def lock_status(lockfile: Path | None, version: str, packages: dict[str, str]) -> str:
    """Compare the found R runtime with an renv lockfile (recorded, never enforced)."""
    if lockfile is None or not lockfile.is_file():
        return "no lockfile"
    try:
        lock = json.loads(lockfile.read_text(encoding="utf-8"))
        locked_r = lock["R"]["Version"]
        locked = {name: entry["Version"] for name, entry in lock.get("Packages", {}).items()}
    except (ValueError, KeyError, TypeError) as exc:
        return f"lockfile unreadable: {exc}"
    differences = [] if locked_r == version else [f"R {version} (locked {locked_r})"]
    differences += [
        f"{name} {packages.get(name, 'missing')} (locked {wanted})"
        for name, wanted in sorted(locked.items())
        if packages.get(name) != wanted
    ]
    return (
        "differs from renv.lock: " + "; ".join(differences) if differences else "matches renv.lock"
    )


def write_staged_pairs(data: PairedInput, path: Path) -> None:
    """One row per pair; values as hexadecimal doubles (exact)."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(STAGED_PAIR_COLUMNS)
        for row in zip(
            data.pair_ids, data.first_units, data.second_units, data.first, data.second, strict=True
        ):
            writer.writerow([*row[:3], float(row[3]).hex(), float(row[4]).hex()])


def write_staged_cells(data: TwoWayInput, path: Path) -> None:
    """One row per unit with both factor levels; values as hexadecimal doubles (exact)."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(STAGED_TWO_WAY_COLUMNS)
        for unit, a, b, value in zip(
            data.unit_ids, data.levels_a, data.levels_b, data.values, strict=True
        ):
            writer.writerow([unit, a, b, float(value).hex()])


def write_staged_variables(
    unit_ids: Sequence[str], columns: Sequence[tuple[str, Sequence[float]]], path: Path
) -> None:
    """One row per unit and one column per variable, named by its role in the analysis;
    values as hexadecimal doubles (exact)."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["unit_id", *(name for name, _ in columns)])
        for unit, *values in zip(unit_ids, *(v for _, v in columns), strict=True):
            writer.writerow([unit, *(float(v).hex() for v in values)])


def write_staged_series(data: DescriptivesInput, path: Path) -> None:
    """One row per unit and series, the series by number (1, 2 ...); values as hexadecimal
    doubles (exact), empty when the unit has none."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(STAGED_SERIES_COLUMNS)
        for number, series in enumerate(data.series, start=1):
            for unit, value in zip(series.unit_ids, series.values, strict=True):
                writer.writerow([unit, number, "" if value is None else float(value).hex()])


def write_staged_input(data: AnovaInput, path: Path) -> None:
    """One row per unit; decimal values as hexadecimal doubles (exact)."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(STAGED_COLUMNS)
        for unit, group, value in zip(data.unit_ids, data.groups, data.values, strict=True):
            writer.writerow([unit, group, float(value).hex()])


def missing_scripts() -> list[str]:
    """R scripts that this copy of the program lacks (an incomplete build or install)."""
    folder = resources.files(SCRIPT_PACKAGE)
    return [name for name in R_SCRIPTS if not (folder / name).is_file()]


def _exit_text(exit_code: int) -> str:
    if exit_code >= 0:
        return f"R exited with status {exit_code}"
    text = f"R was stopped by the operating system (signal {-exit_code})"
    return f"{text}; this can happen when memory runs out" if exit_code == -9 else text


def _explained(message: str) -> str:
    """R's message, with a plain sentence first when memory was the reason."""
    if any(words in message.lower() for words in _NO_MEMORY):
        return f"R ran out of memory. Close other programs, or use fewer rows. ({message})"
    return message


class REngine:
    name = "R"

    def __init__(
        self,
        rscript: Path | None | Callable[[], Path | None],
        *,
        timeout_seconds: float = 120.0,
        probe_timeout_seconds: float = 30.0,
        min_version: tuple[int, int] = MIN_R_VERSION,
        required_packages: tuple[str, ...] = REQUIRED_PACKAGES,
        lockfile: Path | None = None,
    ) -> None:
        # A callable is asked again at every refreshed check, so a new choice of R
        # (Settings) applies without a restart; a plain path stays fixed.
        self._resolve = rscript if callable(rscript) else None
        self.rscript: Path | None = None if callable(rscript) else rscript
        self.lockfile = lockfile
        self.timeout_seconds = timeout_seconds
        self.probe_timeout_seconds = probe_timeout_seconds
        self.min_version = min_version
        self.required_packages = required_packages
        self._check: RuntimeCheck | None = None

    # ----------------------------------------------------------------- runtime
    def runtime_check(self, *, refresh: bool = False) -> RuntimeCheck:
        if self._check is None or refresh:
            if self._resolve is not None:
                self.rscript = self._resolve()
            self._check = self._probe()
        return self._check

    def _probe(self) -> RuntimeCheck:
        if self.rscript is None:
            return RuntimeCheck(
                False,
                FailureKind.R_NOT_FOUND,
                "R was not found (searched PYR_STATEPLOT_RSCRIPT, Settings, PATH and the "
                "standard install locations). Choose Rscript in Settings.",
            )
        if not self.rscript.is_file():
            return RuntimeCheck(
                False, FailureKind.R_NOT_FOUND, f"Rscript not found at {self.rscript}"
            )
        with tempfile.TemporaryDirectory(prefix="pyr-stateplot-probe-") as tmp:
            try:
                completed = subprocess.run(  # noqa: S603 (argument list, no shell)
                    [str(self.rscript), "--vanilla", "-e", PROBE],
                    capture_output=True,
                    text=True,
                    timeout=self.probe_timeout_seconds,
                    cwd=tmp,
                    env=bounded_environment(Path(tmp)),
                    shell=False,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return RuntimeCheck(False, FailureKind.TIMEOUT, "Rscript did not respond in time")
            except OSError as exc:
                return RuntimeCheck(
                    False, FailureKind.R_NOT_FOUND, f"Rscript could not be started: {exc}"
                )
        if completed.returncode != 0:
            return RuntimeCheck(
                False,
                FailureKind.PROCESS_FAILED,
                f"Rscript exited with status {completed.returncode}: {completed.stderr[-500:]}",
            )
        fields: dict[str, list[str]] = {}
        packages: dict[str, str] = {}
        for line in completed.stdout.splitlines():
            parts = line.rstrip("\n").split("\t")
            if parts[0] == "PACKAGE" and len(parts) >= 3:
                packages[parts[1]] = parts[2]
            elif parts[0]:
                fields[parts[0]] = parts[1:]
        version = (fields.get("R_VERSION") or [""])[0]
        if not version:
            return RuntimeCheck(
                False, FailureKind.PROCESS_FAILED, "Could not read the R version from Rscript"
            )
        info = RuntimeInfo(
            engine="R",
            executable=str(self.rscript),
            version=version,
            version_string=(fields.get("R_VERSION_STRING") or [""])[0],
            platform=(fields.get("PLATFORM") or [""])[0],
            packages=packages,
            library_paths=tuple(p for p in fields.get("LIBPATH", []) if p),
            lock_status=lock_status(self.lockfile, version, packages),
        )
        if _version_tuple(version)[:2] < self.min_version:
            return RuntimeCheck(
                False,
                FailureKind.UNSUPPORTED_R_VERSION,
                f"R {version} is older than the supported minimum "
                f"{self.min_version[0]}.{self.min_version[1]}",
                info,
            )
        missing = [p for p in self.required_packages if packages.get(p, "MISSING") == "MISSING"]
        if missing:
            return RuntimeCheck(
                False,
                FailureKind.PACKAGE_MISSING,
                f"Required R package(s) not installed: {', '.join(missing)}",
                info,
            )
        return RuntimeCheck(
            True,
            None,
            f"R {version} with jsonlite {packages['jsonlite']} ({info.lock_status})",
            info,
        )

    # --------------------------------------------------------------- execution
    def run_one_way_anova(
        self,
        config: AnalysisConfiguration,
        data: AnovaInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None = None,
    ) -> EngineOutcome:
        if not (len(data.unit_ids) == len(data.groups) == len(data.values)) or not data.values:
            return self._refuse("The input rows are inconsistent")
        if config.posthoc == PostHocMethod.DUNNETT:
            missing = self._missing_package("mvtnorm", "Dunnett's test")
            if missing is not None:
                return missing
        input_path = workdir / "input.csv"
        output_path = workdir / "response.json"
        write_staged_input(data, input_path)
        request = AnalysisRequest(
            protocol_version=PROTOCOL_VERSION,
            request_id=request_id,
            analysis_id=analysis_id,
            operation="one_way_anova",
            input_data_path=str(input_path),
            output_path=str(output_path),
            columns=RequestColumns(unit_id="unit_id", group="group", response="response"),
            settings=RequestSettings(
                alpha=config.alpha,
                variance_model=str(config.variance_model),
                posthoc=str(config.posthoc),
                reference_level=config.reference_level,
                levels=list(config.levels),
                alternative=str(config.alternative),
            ),
        )

        def finish(raw: object) -> tuple[Any, Callable[[], tuple[Any, list[str]]]]:
            response = response_from_json(raw)

            def result() -> tuple[Any, list[str]]:
                value = response.to_result()
                return value, check_result_consistency(config, data, value)

            return response, result

        return self._execute(
            ONE_WAY_ANOVA_SCRIPT,
            request.model_dump_json(indent=2),
            input_path,
            output_path,
            finish,
            request_id=request_id,
            analysis_id=analysis_id,
            cancel=cancel,
        )

    def run_comparison(
        self,
        config: ComparisonConfiguration,
        data: AnovaInput | PairedInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None = None,
    ) -> EngineOutcome:
        paired = isinstance(data, PairedInput)
        if paired != config.paired:
            return self._refuse("The input does not suit the chosen method")
        if isinstance(data, PairedInput):
            sizes = {
                len(data.pair_ids),
                len(data.first_units),
                len(data.second_units),
                len(data.first),
                len(data.second),
            }
        else:
            sizes = {len(data.unit_ids), len(data.groups), len(data.values)}
        if len(sizes) != 1 or sizes == {0}:
            return self._refuse("The input rows are inconsistent")
        input_path = workdir / "input.csv"
        output_path = workdir / "response.json"
        if isinstance(data, PairedInput):
            write_staged_pairs(data, input_path)
        else:
            write_staged_input(data, input_path)
        request = ComparisonRequest(
            protocol_version=PROTOCOL_VERSION,
            request_id=request_id,
            analysis_id=analysis_id,
            operation="paired" if paired else "two_sample",
            input_data_path=str(input_path),
            output_path=str(output_path),
            settings=ComparisonSettings(
                method=str(config.method),  # type: ignore[arg-type]
                levels=list(config.levels),
                alpha=config.alpha,
            ),
        )

        def finish(raw: object) -> tuple[Any, Callable[[], tuple[Any, list[str]]]]:
            response = comparison_response_from_json(raw)

            def result() -> tuple[Any, list[str]]:
                value = response.to_result()
                if isinstance(data, PairedInput):  # known to the plan, not to R
                    value = dataclasses.replace(value, excluded_pairs=data.excluded_pairs)
                return value, check_comparison_consistency(config, data, value)

            return response, result

        return self._execute(
            TWO_GROUP_SCRIPT,
            request.model_dump_json(indent=2),
            input_path,
            output_path,
            finish,
            request_id=request_id,
            analysis_id=analysis_id,
            cancel=cancel,
        )

    def run_two_way_anova(
        self,
        config: TwoWayConfiguration,
        data: TwoWayInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None = None,
    ) -> EngineOutcome:
        sizes = {len(data.unit_ids), len(data.levels_a), len(data.levels_b), len(data.values)}
        if len(sizes) != 1 or sizes == {0}:
            return self._refuse("The input rows are inconsistent")
        input_path = workdir / "input.csv"
        output_path = workdir / "response.json"
        write_staged_cells(data, input_path)
        request = TwoWayRequest(
            protocol_version=PROTOCOL_VERSION,
            request_id=request_id,
            analysis_id=analysis_id,
            operation="two_way_anova",
            input_data_path=str(input_path),
            output_path=str(output_path),
            settings=TwoWaySettings(
                levels_a=list(config.levels_a),
                levels_b=list(config.levels_b),
                alpha=config.alpha,
                sums_of_squares=str(config.sums_of_squares),  # type: ignore[arg-type]
            ),
        )

        def finish(raw: object) -> tuple[Any, Callable[[], tuple[Any, list[str]]]]:
            response = two_way_response_from_json(raw)

            def result() -> tuple[Any, list[str]]:
                value = response.to_result()
                return value, check_two_way_consistency(config, data, value)

            return response, result

        return self._execute(
            TWO_WAY_SCRIPT,
            request.model_dump_json(indent=2),
            input_path,
            output_path,
            finish,
            request_id=request_id,
            analysis_id=analysis_id,
            cancel=cancel,
        )

    def run_kruskal_wallis(
        self,
        config: KruskalWallisConfiguration,
        data: AnovaInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None = None,
    ) -> EngineOutcome:
        if not (len(data.unit_ids) == len(data.groups) == len(data.values)) or not data.values:
            return self._refuse("The input rows are inconsistent")
        input_path = workdir / "input.csv"
        output_path = workdir / "response.json"
        write_staged_input(data, input_path)
        request = KruskalWallisRequest(
            protocol_version=PROTOCOL_VERSION,
            request_id=request_id,
            analysis_id=analysis_id,
            operation="kruskal_wallis",
            input_data_path=str(input_path),
            output_path=str(output_path),
            settings=KruskalWallisSettings(
                levels=list(config.levels),
                alpha=config.alpha,
                posthoc=config.posthoc,  # type: ignore[arg-type]
                p_adjustment=config.p_adjustment,  # type: ignore[arg-type]
            ),
        )

        def finish(raw: object) -> tuple[Any, Callable[[], tuple[Any, list[str]]]]:
            response = kruskal_wallis_response_from_json(raw)

            def result() -> tuple[Any, list[str]]:
                value = response.to_result()
                return value, check_kw_consistency(config, data, value)

            return response, result

        return self._execute(
            KRUSKAL_WALLIS_SCRIPT,
            request.model_dump_json(indent=2),
            input_path,
            output_path,
            finish,
            request_id=request_id,
            analysis_id=analysis_id,
            cancel=cancel,
        )

    def run_correlation(
        self,
        config: CorrelationConfiguration,
        data: VariablesInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None = None,
    ) -> EngineOutcome:
        x, y = data.values(config.x_name), data.values(config.y_name)
        if len({len(data.unit_ids), len(x), len(y)}) != 1 or not x:
            return self._refuse("The input rows are inconsistent")
        input_path = workdir / "input.csv"
        output_path = workdir / "response.json"
        write_staged_variables(data.unit_ids, [("x", x), ("y", y)], input_path)
        request = CorrelationRequest(
            protocol_version=PROTOCOL_VERSION,
            request_id=request_id,
            analysis_id=analysis_id,
            operation="correlation",
            input_data_path=str(input_path),
            output_path=str(output_path),
            settings=CorrelationSettings(
                method=str(config.method),  # type: ignore[arg-type]
                alpha=config.alpha,
                x_name=config.x_name,
                y_name=config.y_name,
            ),
        )

        def finish(raw: object) -> tuple[Any, Callable[[], tuple[Any, list[str]]]]:
            response = correlation_response_from_json(raw)

            def result() -> tuple[Any, list[str]]:
                # the units left out are known to the plan, not to R
                value = dataclasses.replace(
                    response.to_result(), excluded_units=data.excluded_units
                )
                return value, check_correlation_consistency(config, data, value)

            return response, result

        return self._execute(
            CORRELATION_SCRIPT,
            request.model_dump_json(indent=2),
            input_path,
            output_path,
            finish,
            request_id=request_id,
            analysis_id=analysis_id,
            cancel=cancel,
        )

    def run_linear_regression(
        self,
        config: RegressionConfiguration,
        data: VariablesInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None = None,
    ) -> EngineOutcome:
        response_values = data.values(config.response_name)
        predictors = [data.values(name) for name in config.predictor_names]
        sizes = {len(data.unit_ids), len(response_values), *(len(v) for v in predictors)}
        if len(sizes) != 1 or sizes == {0}:
            return self._refuse("The input rows are inconsistent")
        input_path = workdir / "input.csv"
        output_path = workdir / "response.json"
        columns = [("response", response_values)]
        columns += [(f"x{i}", values) for i, values in enumerate(predictors, start=1)]
        write_staged_variables(data.unit_ids, columns, input_path)
        request = RegressionRequest(
            protocol_version=PROTOCOL_VERSION,
            request_id=request_id,
            analysis_id=analysis_id,
            operation="linear_regression",
            input_data_path=str(input_path),
            output_path=str(output_path),
            settings=RegressionSettings(
                response=config.response_name,
                predictors=list(config.predictor_names),
                alpha=config.alpha,
            ),
        )

        def finish(raw: object) -> tuple[Any, Callable[[], tuple[Any, list[str]]]]:
            response = regression_response_from_json(raw)

            def result() -> tuple[Any, list[str]]:
                value = dataclasses.replace(
                    response.to_result(), excluded_units=data.excluded_units
                )
                return value, check_regression_consistency(config, data, value)

            return response, result

        return self._execute(
            LINEAR_REGRESSION_SCRIPT,
            request.model_dump_json(indent=2),
            input_path,
            output_path,
            finish,
            request_id=request_id,
            analysis_id=analysis_id,
            cancel=cancel,
        )

    def run_descriptives(
        self,
        config: DescriptivesConfiguration,
        data: DescriptivesInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None = None,
    ) -> EngineOutcome:
        sizes_agree = all(len(s.unit_ids) == len(s.values) for s in data.series)
        planned = [(s.label, s.kind) for s in data.series] == list(config.series)
        if not sizes_agree or not planned or not any(s.present for s in data.series):
            return self._refuse("The input series are inconsistent")
        input_path = workdir / "input.csv"
        output_path = workdir / "response.json"
        write_staged_series(data, input_path)
        request = DescriptivesRequest(
            protocol_version=PROTOCOL_VERSION,
            request_id=request_id,
            analysis_id=analysis_id,
            operation="descriptives",
            input_data_path=str(input_path),
            output_path=str(output_path),
            settings=DescriptivesSettings(
                alpha=config.alpha,
                labels=[s.label for s in data.series],
                kinds=[s.kind.value for s in data.series],
            ),
        )

        def finish(raw: object) -> tuple[Any, Callable[[], tuple[Any, list[str]]]]:
            response = descriptives_response_from_json(raw)

            def result() -> tuple[Any, list[str]]:
                value = response.to_result(data.independent_units)
                return value, check_descriptives_consistency(config, data, value)

            return response, result

        return self._execute(
            DESCRIPTIVES_SCRIPT,
            request.model_dump_json(indent=2),
            input_path,
            output_path,
            finish,
            request_id=request_id,
            analysis_id=analysis_id,
            cancel=cancel,
        )

    def _missing_package(self, package: str, purpose: str) -> EngineOutcome | None:
        """A failed outcome when a package one method needs is not installed (ADR-022)."""
        check = self.runtime_check()
        if not check.ok or check.runtime is None:
            return None  # the runtime failure is reported by _execute
        if check.runtime.packages.get(package, "MISSING") != "MISSING":
            return None
        return EngineOutcome(
            status=ExecutionStatus.FAILED,
            failure_kind=FailureKind.PACKAGE_MISSING,
            message=f"{purpose} needs the R package {package}, which is not installed",
            result=None,
            runtime=check.runtime,
            exit_code=None,
            duration_seconds=None,
        )

    def _refuse(self, message: str) -> EngineOutcome:
        """Refuse an input before R runs (the runtime failure, if any, comes first)."""
        check = self.runtime_check()
        kind, text = (
            (FailureKind.INVALID_DATASET, message)
            if check.ok
            else (check.failure_kind, check.message)
        )
        return EngineOutcome(
            status=ExecutionStatus.FAILED,
            failure_kind=kind,
            message=text,
            result=None,
            runtime=check.runtime,
            exit_code=None,
            duration_seconds=None,
        )

    def _execute(
        self,
        script_name: str,
        request_json: str,
        input_path: Path,
        output_path: Path,
        finish: Callable[[object], tuple[Any, Callable[[], tuple[Any, list[str]]]]],
        *,
        request_id: str,
        analysis_id: str,
        cancel: Callable[[], bool] | None,
    ) -> EngineOutcome:
        """Run one R script on a staged input and validate what comes back.

        ``finish`` parses the raw JSON into a response (raising ``ValidationError`` on a
        protocol mismatch) and returns a callable that builds the domain result and lists
        its inconsistencies with the input.
        """
        check = self.runtime_check()
        runtime = check.runtime

        def outcome(
            status: ExecutionStatus,
            kind: FailureKind | None,
            message: str | None,
            artifacts: dict[str, Path] | None = None,
            **extra: object,
        ) -> EngineOutcome:
            return EngineOutcome(
                status=status,
                failure_kind=kind,
                message=message,
                result=extra.get("result"),  # type: ignore[arg-type]
                runtime=extra.get("runtime", runtime),  # type: ignore[arg-type]
                exit_code=extra.get("exit_code"),  # type: ignore[arg-type]
                duration_seconds=extra.get("duration"),  # type: ignore[arg-type]
                artifacts=artifacts or {},
            )

        if not check.ok:
            return outcome(ExecutionStatus.FAILED, check.failure_kind, check.message)
        workdir = input_path.parent
        request_path = workdir / "request.json"
        artifacts = {"input": input_path}
        if not input_path.is_file():
            return outcome(
                ExecutionStatus.FAILED,
                FailureKind.INPUT_MISSING,
                "The staged input is missing",
                artifacts,
            )
        request_path.write_text(request_json, encoding="utf-8")
        artifacts["request"] = request_path

        with resources.as_file(resources.files(SCRIPT_PACKAGE) / script_name) as script:
            assert self.rscript is not None
            script_hash = hashlib.sha256(script.read_bytes()).hexdigest()
            if runtime is not None:
                runtime = dataclasses.replace(runtime, script_sha256=script_hash)
            process = run_process(
                [str(self.rscript), "--vanilla", str(script), str(request_path)],
                workdir=workdir,
                timeout_seconds=self.timeout_seconds,
                cancel=cancel,
            )
        artifacts["stdout"] = process.stdout_path
        artifacts["stderr"] = process.stderr_path
        extra: dict[str, object] = {
            "exit_code": process.exit_code,
            "duration": process.duration_seconds,
        }
        if process.cancelled:
            return outcome(
                ExecutionStatus.CANCELLED,
                FailureKind.CANCELLED,
                "Cancelled by the user",
                artifacts,
                **extra,
            )
        if process.timed_out:
            return outcome(
                ExecutionStatus.TIMED_OUT,
                FailureKind.TIMEOUT,
                f"R did not finish within {self.timeout_seconds:g} s and was stopped",
                artifacts,
                **extra,
            )
        if not output_path.is_file():
            if process.exit_code == 2:
                kind, text = FailureKind.INVALID_CONFIGURATION, "R rejected the request"
            elif process.exit_code != 0:
                kind, text = FailureKind.PROCESS_FAILED, _exit_text(process.exit_code)
            else:
                kind, text = FailureKind.OUTPUT_MISSING, "R exited without writing a result"
            tail = process.stderr_tail()
            return outcome(
                ExecutionStatus.FAILED,
                kind,
                _explained(f"{text}: {tail}" if tail else text),
                artifacts,
                **extra,
            )
        artifacts["response"] = output_path
        try:
            raw = json.loads(output_path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            return outcome(
                ExecutionStatus.FAILED,
                FailureKind.OUTPUT_MALFORMED,
                f"The result file is not valid JSON: {exc}",
                artifacts,
                **extra,
            )
        try:
            response, build = finish(raw)
        except ValidationError as exc:
            detail = "; ".join(
                f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]
            )
            return outcome(
                ExecutionStatus.FAILED,
                FailureKind.SCHEMA_INVALID,
                f"The result does not match the protocol: {detail}",
                artifacts,
                **extra,
            )
        if (response.request_id, response.analysis_id) != (request_id, analysis_id):
            return outcome(
                ExecutionStatus.FAILED,
                FailureKind.SCHEMA_INVALID,
                "The result belongs to a different request",
                artifacts,
                **extra,
            )
        reported = RuntimeInfo(
            engine="R",
            executable=str(self.rscript),
            version=response.environment.r_version,
            version_string=response.environment.r_version_string,
            platform=response.environment.platform,
            packages=dict(response.environment.packages),
            library_paths=runtime.library_paths if runtime else (),
            lock_status=runtime.lock_status if runtime else "no lockfile",
            script_sha256=script_hash,
        )
        extra["runtime"] = reported
        if response.status == "failed":
            assert response.error is not None
            return outcome(
                ExecutionStatus.FAILED,
                FailureKind.ANALYSIS_FAILED,
                _explained(response.error.message),
                artifacts,
                **extra,
            )
        if process.exit_code != 0:
            return outcome(
                ExecutionStatus.FAILED,
                FailureKind.PROCESS_FAILED,
                f"R reported success but exited with status {process.exit_code}",
                artifacts,
                **extra,
            )
        result, problems = build()
        if problems:
            return outcome(
                ExecutionStatus.FAILED,
                FailureKind.SCHEMA_INVALID,
                "The result is inconsistent with the input: " + "; ".join(problems),
                artifacts,
                **extra,
            )
        status = (
            ExecutionStatus.COMPLETED_WITH_WARNINGS
            if result.warnings
            else ExecutionStatus.COMPLETED
        )
        return outcome(status, None, None, artifacts, result=result, **extra)

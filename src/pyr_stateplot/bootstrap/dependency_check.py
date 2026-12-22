"""Runtime environment checks: Python interpreter, R (Rscript + jsonlite) and Qt.

Checks never raise for an ordinary missing or unsupported component; they return
a :class:`CheckResult` so the caller (command line or GUI) can show a clear
setup message. R is probed in a separate process with an argument list
(never ``shell=True``), ``--vanilla`` (no user profile) and a timeout, in an empty folder and
with the same short list of environment variables as an analysis.
"""

from __future__ import annotations

import dataclasses
import enum
import importlib.metadata
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pyr_stateplot.bootstrap.app_config import RSCRIPT_ENV_VAR, AppConfig
from pyr_stateplot.bootstrap.user_settings import UserSettings, load_settings, settings_path
from pyr_stateplot.infrastructure.database.migrator import load_migrations
from pyr_stateplot.infrastructure.statistics.r_engine import R_SCRIPTS, missing_scripts
from pyr_stateplot.infrastructure.statistics.r_process import NO_WINDOW, bounded_environment
from pyr_stateplot.shared.errors import ConfigurationError

MIN_PYTHON: tuple[int, int] = (3, 13)
MAX_PYTHON_EXCLUSIVE: tuple[int, int] = (3, 15)
MIN_R: tuple[int, int] = (4, 5)  # ADR-005
R_TIMEOUT_SECONDS = 30.0

_R_PROBE = (
    "v <- paste(R.version$major, R.version$minor, sep = '.');"
    "cat('R_VERSION=', v, '\\n', sep = '');"
    "j <- if (requireNamespace('jsonlite', quietly = TRUE))"
    " as.character(utils::packageVersion('jsonlite')) else 'NA';"
    "cat('JSONLITE=', j, '\\n', sep = '')"
)


class CheckStatus(enum.Enum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: CheckStatus
    summary: str
    details: dict[str, str] = field(default_factory=dict)


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.strip().split("."))


def check_python(version_info: Sequence[int] | None = None) -> CheckResult:
    """Check that the interpreter is inside the supported range [3.13, 3.15)."""
    info = tuple(sys.version_info[:3] if version_info is None else version_info[:3])
    text = ".".join(str(part) for part in info)
    if MIN_PYTHON <= info[:2] < MAX_PYTHON_EXCLUSIVE:
        return CheckResult("Python", CheckStatus.OK, f"Python {text}", {"version": text})
    return CheckResult(
        "Python",
        CheckStatus.ERROR,
        f"Python {text} is outside the supported range >=3.13,<3.15",
        {"version": text},
    )


class RscriptSource(enum.Enum):
    """Where the Rscript in use came from, in order of precedence."""

    ENVIRONMENT = "environment variable"
    SETTINGS = "Settings"
    PATH = "PATH"
    STANDARD = "standard install location"
    NONE = "not found"


@dataclass(frozen=True)
class RscriptLocation:
    path: Path | None
    source: RscriptSource
    problem: str | None = None

    def describe(self) -> str:
        if self.source is RscriptSource.ENVIRONMENT:
            return f"set by {RSCRIPT_ENV_VAR}"
        if self.source is RscriptSource.SETTINGS:
            return "chosen in Settings"
        if self.source is RscriptSource.PATH:
            return "found on PATH"
        if self.source is RscriptSource.STANDARD:
            return "found in a standard install location"
        return self.problem or "not found"


_MAC_LOCATIONS = (
    # Homebrew (Apple silicon), then the links the CRAN installer and Intel Homebrew make,
    # the CRAN framework itself, and MacPorts: the order a login shell's PATH usually has.
    "opt/homebrew/bin/Rscript",
    "usr/local/bin/Rscript",
    "Library/Frameworks/R.framework/Resources/bin/Rscript",
    "opt/local/bin/Rscript",
)
_LINUX_LOCATIONS = ("usr/bin/Rscript", "usr/local/bin/Rscript")


def _release_key(folder: Path) -> tuple[int, ...]:
    digits = folder.name.removeprefix("R-")
    try:
        return _version_tuple(digits)
    except ValueError:
        return ()


def _newest_first(folders: Sequence[Path]) -> list[Path]:
    return sorted(folders, key=lambda folder: (_release_key(folder), folder.name), reverse=True)


def standard_rscript_locations(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    root: Path = Path("/"),
) -> list[Path]:
    """Places where the R installers put Rscript, most usual first.

    Versioned folders (Windows ``R-4.5.2``, Linux ``/opt/R/4.5.2``) are listed newest
    release first. ``root`` exists so tests can point the fixed paths at a temp folder.
    """
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    if platform == "darwin":
        return [root / relative for relative in _MAC_LOCATIONS]
    if platform.startswith("win"):
        bases: list[Path] = []
        for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            if env.get(variable):
                bases.append(Path(env[variable]) / "R")
        if env.get("LOCALAPPDATA"):
            bases.append(Path(env["LOCALAPPDATA"]) / "Programs" / "R")
        found: list[Path] = []
        for base in dict.fromkeys(bases):
            releases = [p for p in base.glob("R-*") if p.is_dir()] if base.is_dir() else []
            for release in _newest_first(releases):
                found += [release / "bin" / "Rscript.exe", release / "bin" / "x64" / "Rscript.exe"]
        return found
    fixed = [root / relative for relative in _LINUX_LOCATIONS]
    opt_r = root / "opt" / "R"
    releases = [p for p in opt_r.iterdir() if p.is_dir()] if opt_r.is_dir() else []
    return fixed + [release / "bin" / "Rscript" for release in _newest_first(releases)]


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def rscript_on_path(name: str, path: str | None = None) -> str | None:
    """``shutil.which`` for the absolute folders of ``PATH`` only.

    Windows also looks in the current folder, and ``PATH`` can hold relative folders. A
    program lying next to a data file must never be started as R.
    """
    for folder in (os.environ.get("PATH", "") if path is None else path).split(os.pathsep):
        if os.path.isabs(folder):
            found = shutil.which(os.path.join(folder, name))
            if found:
                return found
    return None


def locate_rscript(
    config: AppConfig,
    *,
    which: Callable[[str], str | None] = rscript_on_path,
    settings: UserSettings | None = None,
    candidates: Sequence[Path] | None = None,
    is_executable: Callable[[Path], bool] = _is_executable,
) -> RscriptLocation:
    """Find Rscript and say where it came from.

    Precedence: ``PYR_STATEPLOT_RSCRIPT``, the path saved in Settings, ``PATH``, then the
    standard install locations. An explicit choice (environment or Settings) is returned
    even if the file is missing, so the user is told about it instead of being switched
    to a different R. An unreadable settings file stops the search for the same reason.
    """
    if config.rscript_override is not None:
        return RscriptLocation(config.rscript_override, RscriptSource.ENVIRONMENT)
    if settings is None:
        try:
            settings = load_settings(settings_path(config))
        except ConfigurationError as exc:
            return RscriptLocation(
                None, RscriptSource.NONE, f"{exc} Fix or delete {settings_path(config)}."
            )
    if settings.rscript is not None:
        return RscriptLocation(settings.rscript, RscriptSource.SETTINGS)
    found = which("Rscript")
    if found:
        return RscriptLocation(Path(found), RscriptSource.PATH)
    for candidate in standard_rscript_locations() if candidates is None else candidates:
        if is_executable(candidate):
            return RscriptLocation(candidate, RscriptSource.STANDARD)
    return RscriptLocation(None, RscriptSource.NONE)


def find_rscript(
    config: AppConfig,
    which: Callable[[str], str | None] = rscript_on_path,
    *,
    candidates: Sequence[Path] | None = None,
) -> Path | None:
    """Return the Rscript to use, or None (see :func:`locate_rscript`)."""
    return locate_rscript(config, which=which, candidates=candidates).path


def check_r(
    rscript: Path | None,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = R_TIMEOUT_SECONDS,
) -> CheckResult:
    """Probe Rscript for its version and for the jsonlite package."""
    if rscript is None:
        return CheckResult(
            "R",
            CheckStatus.WARNING,
            "R was not found. Statistics will be unavailable until R "
            f">= {MIN_R[0]}.{MIN_R[1]} is installed or its Rscript is chosen in Settings.",
        )
    if not rscript.is_file():
        return CheckResult(
            "R", CheckStatus.ERROR, f"Rscript not found at {rscript}", {"path": str(rscript)}
        )

    try:
        with tempfile.TemporaryDirectory(prefix="pyr-stateplot-check-") as folder:
            completed = run(
                [str(rscript), "--vanilla", "-e", _R_PROBE],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=folder,
                env=bounded_environment(Path(folder)),
                check=False,
                shell=False,
                creationflags=NO_WINDOW,
            )
    except subprocess.TimeoutExpired:
        return CheckResult(
            "R",
            CheckStatus.ERROR,
            f"Rscript did not respond within {timeout:g} s",
            {"path": str(rscript)},
        )
    except OSError as exc:
        return CheckResult(
            "R", CheckStatus.ERROR, f"Rscript could not be started: {exc}", {"path": str(rscript)}
        )

    if completed.returncode != 0:
        tail = (completed.stderr or "").strip().splitlines()[-3:]
        return CheckResult(
            "R",
            CheckStatus.ERROR,
            f"Rscript exited with status {completed.returncode}",
            {"path": str(rscript), "stderr": " | ".join(tail)},
        )

    values = dict(
        line.split("=", 1) for line in (completed.stdout or "").splitlines() if "=" in line
    )
    r_version = values.get("R_VERSION", "")
    jsonlite = values.get("JSONLITE", "NA")
    try:
        parsed = _version_tuple(r_version)
    except ValueError:
        return CheckResult(
            "R",
            CheckStatus.ERROR,
            "Could not read the R version from Rscript output",
            {"path": str(rscript)},
        )

    details = {"path": str(rscript), "version": r_version, "jsonlite": jsonlite}
    if parsed[:2] < MIN_R:
        return CheckResult(
            "R",
            CheckStatus.WARNING,
            f"R {r_version} is older than the supported minimum {MIN_R[0]}.{MIN_R[1]}",
            details,
        )
    if jsonlite == "NA":
        return CheckResult(
            "R",
            CheckStatus.WARNING,
            f"R {r_version} found, but the jsonlite package is missing",
            details,
        )
    return CheckResult("R", CheckStatus.OK, f"R {r_version} with jsonlite {jsonlite}", details)


def check_qt(
    find_spec: Callable[[str], object | None] = importlib.util.find_spec,
    version_of: Callable[[str], str] = importlib.metadata.version,
) -> CheckResult:
    """Check whether PySide6 is importable, without importing it."""
    if find_spec("PySide6") is None:
        return CheckResult(
            "Qt (PySide6)",
            CheckStatus.ERROR,
            "PySide6 is not installed; the desktop window cannot start",
        )
    # The project depends on PySide6-Essentials (ADR-004); the PySide6 meta-package is older.
    version = "unknown"
    for distribution in ("PySide6-Essentials", "PySide6"):
        try:
            version = version_of(distribution)
            break
        except importlib.metadata.PackageNotFoundError:
            continue
    return CheckResult("Qt (PySide6)", CheckStatus.OK, f"PySide6 {version}", {"version": version})


def check_program_files() -> CheckResult:
    """The R scripts and database migrations that must travel with the program."""
    name = "Program files"
    missing = missing_scripts()
    try:
        latest = len(load_migrations())
    except (OSError, RuntimeError) as exc:  # a gap in the numbers, or unreadable files
        return CheckResult(name, CheckStatus.ERROR, f"The database migrations are damaged: {exc}")
    if not latest:
        missing.append("database migrations")
    if missing:
        return CheckResult(
            name,
            CheckStatus.ERROR,
            f"Missing: {', '.join(missing)}. Install the program again.",
        )
    return CheckResult(
        name, CheckStatus.OK, f"{len(R_SCRIPTS)} R scripts, database version {latest}"
    )


def check_located_r(
    location: RscriptLocation,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = R_TIMEOUT_SECONDS,
) -> CheckResult:
    """Check R and say where it was found (or why the search stopped)."""
    if location.path is None and location.problem:
        return CheckResult("R", CheckStatus.ERROR, location.problem)
    result = check_r(location.path, run=run, timeout=timeout)
    if location.path is None:
        return result
    return dataclasses.replace(
        result,
        summary=f"{result.summary} ({location.describe()})",
        details={**result.details, "found by": location.source.value},
    )


def run_environment_checks(config: AppConfig) -> list[CheckResult]:
    """Run all start-up checks in a fixed order."""
    return [
        check_python(),
        check_program_files(),
        check_located_r(locate_rscript(config)),
        check_qt(),
    ]


def format_report(results: Sequence[CheckResult]) -> str:
    """Render results as plain text, one line per check plus indented details."""
    lines = []
    for result in results:
        lines.append(f"[{result.status.value.upper():7}] {result.name}: {result.summary}")
        lines.extend(f"          {key}: {value}" for key, value in sorted(result.details.items()))
    return "\n".join(lines)


def has_errors(results: Sequence[CheckResult]) -> bool:
    return any(result.status is CheckStatus.ERROR for result in results)

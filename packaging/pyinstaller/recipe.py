"""What every PyInstaller build of the application contains (M9).

Both specs take their lists from here, so the smoke test is built like the application. After
a build, compare the files in the package with the repository:

    python packaging/pyinstaller/recipe.py ".build-tools/dist/PyR stateplot.app"
"""

import hashlib
import re
import sys
import sysconfig
import tomllib
from importlib.metadata import Distribution, PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
# Development-only libraries (ADR-004) and parts the application never uses.
EXCLUDES = ["pandas", "scipy", "polars", "pytest", "tkinter", "IPython", "PyInstaller"]


def version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)["project"]["version"]


def runtime_packages() -> dict[str, Distribution]:
    """The packages that the application needs, and those that they need in turn."""
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    with (ROOT / "pyproject.toml").open("rb") as file:
        wanted = [Requirement(r) for r in tomllib.load(file)["project"]["dependencies"]]
    found: dict[str, Distribution] = {}
    while wanted:
        need = wanted.pop()
        name = canonicalize_name(need.name)
        if name in found or (need.marker and not need.marker.evaluate({"extra": ""})):
            continue
        found[name] = distribution(need.name)
        wanted += [Requirement(r) for r in found[name].requires or ()]
    return dict(sorted(found.items()))


def _licences_of(package: Distribution) -> list[tuple[str, str]]:
    """Every licence or notice that the package brings, under ``licences/<name>-<version>``."""
    target = Path("licences", f"{package.metadata['Name']}-{package.version}")
    files = []
    for file in package.files or ():
        named = re.search(r"licen[cs]e|copying|notice", file.name, re.IGNORECASE)
        if named and file.suffix not in (".py", ".pyc"):
            inside = [p for p in file.parent.parts if p != "licenses" and ".dist-info" not in p]
            files.append((str(file.locate()), target.joinpath(*inside).as_posix()))
    return files


def licence_files() -> list[tuple[str, str]]:
    """(file, folder in the package): the licences of everything that a package contains."""
    found = []
    for name, package in runtime_packages().items():
        own = _licences_of(package)
        if name in ("pyside6-essentials", "shiboken6"):  # they bring none
            qt = ROOT / "packaging/licences/qt-for-python"
            own = [(str(p), "licences/qt-for-python") for p in sorted(qt.iterdir())]
        if not own:
            raise SystemExit(f"{name} has no licence file; find its licence before building")
        found += own
    for folder in (sysconfig.get_path("stdlib"), sys.base_prefix):  # macOS and Linux, Windows
        if (python := Path(folder) / "LICENSE.txt").is_file():
            found.append((str(python), f"licences/Python-{sys.version.split()[0]}"))
            break
    else:
        raise SystemExit("The licence of Python was not found")
    # Python's own licence does not mention these libraries, which come with it.
    for path in sorted((ROOT / "packaging/licences/libraries-of-python").iterdir()):
        found.append((str(path), f"licences/Python-{sys.version.split()[0]}"))
    try:  # its start-up program becomes part of a built package
        found += _licences_of(distribution("pyinstaller"))
    except PackageNotFoundError:
        pass  # installed only where packages are built
    # NumPy brings some of its files twice, in the package and beside it.
    return list(
        {(folder, Path(source).name): (source, folder) for source, folder in found}.values()
    )


def data_files() -> list[tuple[str, str]]:
    """(file, folder in the package): everything in the package that is not Python code.

    R scripts and migrations are read with importlib.resources at run time, so PyInstaller
    cannot find them by itself.
    """
    inside = [
        (str(path), path.parent.relative_to(SRC).as_posix())
        for path in sorted((SRC / "pyr_stateplot").rglob("*"))
        if path.is_file() and path.suffix not in (".py", ".pyc") and path.name[0] != "."
    ]
    return [
        *inside,
        (str(ROOT / "LICENSE"), "."),
        (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
        # Lock files: recorded with each R run and copied into archives.
        # bootstrap/services.py looks for them in environment/ when frozen.
        (str(ROOT / "r-runtime/renv.lock"), "environment"),
        (str(ROOT / "uv.lock"), "environment"),
        *licence_files(),
    ]


def hidden_imports(collect_submodules) -> list[str]:
    """Modules that are imported by name. ``interfaces`` serves the Tauri spike only."""
    found = collect_submodules("pyr_stateplot")
    return [m for m in found if not m.startswith("pyr_stateplot.interfaces")] + [
        # Matplotlib loads its PDF and SVG writers by name when a figure is saved.
        "matplotlib.backends.backend_pdf",
        "matplotlib.backends.backend_svg",
    ]


def package_problems(package: Path) -> list[str]:
    """Data files that a built package lacks, or holds in another version."""

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    # Where PyInstaller puts data: a folder build, and the two linked folders of a macOS app.
    inside = ("", "_internal", "Contents/Resources", "Contents/Frameworks")
    problems = []
    for source, folder in data_files():
        name = Path(source).name
        shown = f"{folder}/{name}" if folder.startswith("licences") else name
        found = [p for base in inside if (p := package / base / folder / name).is_file()]
        if not found:
            problems.append(f"missing: {shown}")
        elif any(digest(p) != digest(Path(source)) for p in found):
            problems.append(f"different: {shown}")
    return problems


if __name__ == "__main__":
    built = Path(sys.argv[1])
    if not built.is_dir():
        raise SystemExit(f"No package at {built}")
    wrong = package_problems(built)
    print("\n".join(wrong) or f"OK: {len(data_files())} data files match the repository")
    raise SystemExit(1 if wrong else 0)

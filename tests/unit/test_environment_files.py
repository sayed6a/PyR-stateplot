"""Lock files are found in the checkout and in the packaged app's environment folder."""

from __future__ import annotations

import runpy
import shutil
from pathlib import Path

from pyr_stateplot import __version__
from pyr_stateplot.bootstrap import services
from pyr_stateplot.infrastructure.statistics.r_engine import R_SCRIPTS

REPOSITORY = Path(__file__).resolve().parents[2]
PACKAGING = REPOSITORY / "packaging" / "pyinstaller"


def test_development_checkout_uses_the_repository_files():
    assert services.environment_file("renv.lock", frozen=False) == (
        REPOSITORY / "r-runtime" / "renv.lock"
    )
    assert services.environment_file("uv.lock", frozen=False) == REPOSITORY / "uv.lock"
    assert services.R_LOCKFILE.is_file() and services.UV_LOCKFILE.is_file()


def test_packaged_app_uses_its_environment_folder(tmp_path):
    for name in ("renv.lock", "uv.lock"):
        assert services.environment_file(name, frozen=True, bundle=tmp_path) == (
            tmp_path / "environment" / name
        )


def test_documents_are_found_in_the_checkout_and_in_the_packaged_app(tmp_path):
    notices = "THIRD_PARTY_NOTICES.md"
    assert services.document_file(notices, frozen=False) == REPOSITORY / notices
    assert services.document_file(notices, frozen=False).is_file()
    assert services.document_file(notices, frozen=True, bundle=tmp_path) == tmp_path / notices


def recipe():
    return runpy.run_path(str(PACKAGING / "recipe.py"))


def test_packages_hold_every_file_that_is_read_at_run_time():
    """A list written by hand once left out six R scripts, and no test noticed (M9)."""
    made = {(Path(source), folder) for source, folder in recipe()["data_files"]()}
    assert all(source.is_file() for source, _ in made)
    package = REPOSITORY / "src" / "pyr_stateplot"
    data = [p for p in package.rglob("*") if p.is_file() and p.suffix not in (".py", ".pyc")]
    assert {p.name for p in data} >= set(R_SCRIPTS) and len(data) > len(R_SCRIPTS)
    for path in data:
        assert (path, path.parent.relative_to(REPOSITORY / "src").as_posix()) in made, path
    for path in (REPOSITORY / "r-runtime" / "renv.lock", REPOSITORY / "uv.lock"):
        assert (path, "environment") in made
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        assert (REPOSITORY / name, ".") in made


def test_the_app_and_its_smoke_test_are_built_from_the_same_recipe():
    for spec in ("pyr-stateplot.spec", "frozen-smoke.spec"):
        text = (PACKAGING / spec).read_text(encoding="utf-8")
        assert "recipe.data_files()" in text and "recipe.hidden_imports(" in text
        assert "excludes=recipe.EXCLUDES" in text and ".R" not in text.replace(".ROOT", "")
    assert recipe()["version"]() == __version__


def test_a_built_package_is_compared_with_the_repository(tmp_path):
    files = recipe()["data_files"]()
    for source, folder in files:
        target = tmp_path / folder / Path(source).name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    problems = recipe()["package_problems"]
    library = tmp_path / "some_library.dist-info"
    library.mkdir()
    (library / "LICENSE").write_text("another licence", encoding="utf-8")
    assert problems(tmp_path) == []
    scripts = tmp_path / "pyr_stateplot/infrastructure/statistics/scripts"
    (scripts / "two_group.R").unlink()
    (scripts / "correlation.R").write_text("stop()", encoding="utf-8")
    (tmp_path / "LICENSE").unlink()  # the one of the library does not stand in for it
    assert sorted(problems(tmp_path)) == [
        "different: correlation.R", "missing: LICENSE", "missing: two_group.R",
    ]  # fmt: skip

"""The user guide, the notices and the citation say what is true of this version (M9 slice 4)."""

from __future__ import annotations

import importlib.util
import json
import re
import runpy
import ssl
from pathlib import Path

import pytest

from pyr_stateplot import __version__
from pyr_stateplot.domain.graph_model import GRAPH_TYPE_LABELS
from pyr_stateplot.domain.report import BLOCK_LABELS

REPOSITORY = Path(__file__).resolve().parents[2]
PRESENTATION = REPOSITORY / "src/pyr_stateplot/presentation"
GUIDE = PRESENTATION / "help/user-guide.md"
CATALOGUE = PRESENTATION / "locale/pyr-stateplot.pot"
# Sentences of the guide that are in bold because they matter, not names in the window.
EMPHASIS = {
    "bold", "R", "Left:", "Middle:", "Right:", "not encrypted",
    "An experimental unit is what was assigned to a condition on its own.",
    "Decide the method before you look at the results.",
    "A completed run is not a reviewed result.",
    "They have not yet had an independent scientific review.",
}  # fmt: skip


def recipe():
    return runpy.run_path(str(REPOSITORY / "packaging/pyinstaller/recipe.py"))


def names_in_the_window() -> set[str]:
    texts = re.findall(r'^msgid "(.+)"$', CATALOGUE.read_text(encoding="utf-8"), re.MULTILINE)
    names = {text.replace("&", "").rstrip("…") for text in texts}
    names |= {re.sub(r"<[^>]+>", "", name).removesuffix("{entries}") for name in names}
    names |= {re.sub(r" \(.*\)$", "", name) for name in names}  # "Run Again (new revision)"
    return names | set(GRAPH_TYPE_LABELS.values()) | set(BLOCK_LABELS.values())


def unknown_names(guide: str) -> list[str]:
    known = names_in_the_window()
    bold = re.findall(r"\*\*(.+?)\*\*", guide)
    parts = [p for b in bold if b not in EMPHASIS for p in b.split(" › ")]
    assert len(parts) > 50
    return [p for p in parts if p not in known]


def test_the_guide_uses_the_names_that_the_window_shows():
    guide = GUIDE.read_text(encoding="utf-8")
    assert unknown_names(guide) == []
    assert unknown_names(guide + "\n**File › Print Everything**") == ["Print Everything"]


def test_the_guide_names_every_analysis_and_graph():
    guide = GUIDE.read_text(encoding="utf-8")
    for label in GRAPH_TYPE_LABELS.values():
        assert f"**{label}**" in guide
    menu = (PRESENTATION / "qt/main_window.py").read_text(encoding="utf-8")
    start = menu.index('tr("&Analysis")')
    commands = re.findall(r'QAction\(tr\("([^"]+)"\)', menu[start : menu.index('tr("&Graph")')])
    assert len(commands) == 9
    for command in commands:
        name = re.sub(r" \(.*\)$", "", command.replace("&", "").rstrip("…"))
        assert f"**{name}**" in guide or f"› {name}**" in guide, name


def test_the_keys_of_the_guide_exist():
    guide = GUIDE.read_text(encoding="utf-8")
    code = "".join(p.read_text(encoding="utf-8") for p in (PRESENTATION / "qt").glob("*.py"))
    for key in ("F6", "Shift+F6"):
        assert key in guide and f'QKeySequence("{key}")' in code
    assert "Ctrl+1 to Ctrl+6" in guide and code.count('f"Ctrl+{index + 1}"') == 1


def test_the_notices_list_every_part_with_its_version():
    notices = (REPOSITORY / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| ([^|]+) \| ([^|]+) \| [^|]+ \| [^|]+ \|$", notices, re.MULTILINE))
    packages = recipe()["runtime_packages"]()
    assert {"matplotlib", "pyarrow", "pyside6-essentials"} <= set(packages)
    assert {"contourpy", "pydantic-core", "et-xmlfile"} <= set(packages)  # needed by other parts
    for package in packages.values():
        assert rows.get(package.metadata["Name"]) == package.version
    qt = packages["pyside6-essentials"].version
    files = REPOSITORY / "packaging/licences/qt-for-python"
    assert f"Qt {qt}" in notices
    assert qt in (files / "NOTICE.md").read_text(encoding="utf-8")


def test_a_package_contains_the_licence_of_each_part():
    made = recipe()
    folders = {folder for _, folder in made["licence_files"]()}
    for name, package in made["runtime_packages"]().items():
        own = f"licences/{package.metadata['Name']}-{package.version}"
        qt = name in ("pyside6-essentials", "shiboken6")
        assert ("licences/qt-for-python" if qt else own) in folders
    targets = [(folder, Path(source).name) for source, folder in made["licence_files"]()]
    assert len(set(targets)) == len(targets)
    assert set(made["licence_files"]()) <= set(made["data_files"]())  # what the build takes
    assert ("licences/qt-for-python", "LGPL-3.0.txt") in targets
    python = {name for folder, name in targets if folder.startswith("licences/Python-")}
    assert python == {
        "LICENSE.txt", "OpenSSL-LICENSE.txt", "Python-INCLUDED-SOFTWARE.txt", "ncurses-COPYING.txt",
        "HACL-BLAKE2-SQLite.txt",
    }  # fmt: skip


def test_a_part_without_a_licence_stops_the_build():
    made = recipe()
    made["licence_files"].__globals__["_licences_of"] = lambda _package: []
    with pytest.raises(SystemExit, match="has no licence file"):
        made["licence_files"]()


def test_the_notices_cover_the_code_inside_qt():
    qt = recipe()["runtime_packages"]()["pyside6-essentials"].version
    text = (REPOSITORY / "packaging/licences/qt-for-python/THIRD_PARTY_IN_QT.txt").read_text(
        encoding="utf-8"
    )
    assert text.startswith(f"Code by others inside Qt {qt} and Qt for Python {qt}\n")
    for piece in ("Freetype 2 ", "HarfBuzz-NG", "PCRE2 ", "LibPNG", "WebP", "Python 3.7.0"):
        assert re.search(f"^=+\n{re.escape(piece)}", text, re.MULTILINE), piece
    notices = (REPOSITORY / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for credit in ("The FreeType Project (www.freetype.org)", "the Independent JPEG Group"):
        assert credit in notices


def test_the_licences_of_the_libraries_of_python_are_theirs():
    folder = REPOSITORY / "packaging/licences/libraries-of-python"
    openssl = (folder / "OpenSSL-LICENSE.txt").read_text(encoding="utf-8")
    assert "Apache License" in openssl and "END OF TERMS AND CONDITIONS" in openssl
    assert ssl.OPENSSL_VERSION_INFO[0] == 3  # earlier versions had another licence
    ncurses = (folder / "ncurses-COPYING.txt").read_text(encoding="utf-8")
    assert "Thomas E. Dickey" in ncurses and "distribute with modifications" in ncurses
    included = (folder / "Python-INCLUDED-SOFTWARE.txt").read_text(encoding="utf-8")
    for library in ("expat", "libmpdec", "mimalloc", "libffi"):
        assert re.search(f"^{library}\n-+\n", included, re.MULTILINE), library
    others = (folder / "HACL-BLAKE2-SQLite.txt").read_text(encoding="utf-8")
    assert "HACL* Contributors\n\nPermission is hereby granted" in others
    assert "CC0 Public Domain Dedication" in others and "SQLite has been dedicated" in others
    notices = (REPOSITORY / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for named in (
        "| OpenSSL |",
        "| ncurses |",
        "`Python-INCLUDED-SOFTWARE.txt`",
        "`HACL-BLAKE2-SQLite.txt`",
    ):
        assert named in notices, named


def test_licences_are_collected_from_the_sources_of_qt(tmp_path):
    script = runpy.run_path(str(REPOSITORY / "scripts/collect_qt_licences.py"))
    for archive in script["ARCHIVES"]:
        (tmp_path / archive / "LICENSES").mkdir(parents=True)
    (tmp_path / "qtbase/LICENSES/Zlib.txt").write_text("the standard text", encoding="utf-8")

    def piece(name, **more):
        folder = tmp_path / "qtbase/src" / name
        folder.mkdir(parents=True)
        (folder / "LICENSE").write_text(f"licence of {name}", encoding="utf-8")
        entry = {"Name": name, "QDocModule": "qtgui", "LicenseId": "Own", "Copyright": ["A", "B"]}
        (folder / "qt_attribution.json").write_text(json.dumps([entry | more]), encoding="utf-8")

    piece("own", LicenseFile="LICENSE")
    piece("shared", LicenseId="Zlib")
    piece("tool", LicenseFile="LICENSE", QtParts=["tools"])
    piece("database", LicenseFile="LICENSE", QDocModule="qtsql")
    text = script["document"]("1.2.3", tmp_path)
    assert "Licence: Own\n\nA\nB\n\nlicence of own" in text
    assert "Standard text: Zlib\n\nthe standard text" in text
    assert "licence of tool" not in text and "licence of database" not in text
    piece("bare")
    with pytest.raises(SystemExit, match="bare .* has no licence text"):
        script["document"]("1.2.3", tmp_path)


def test_the_citation_names_this_version():
    text = (REPOSITORY / "CITATION.cff").read_text(encoding="utf-8")
    top = dict(re.findall(r"^([a-z-]+): *(.*)$", text, re.MULTILINE))
    assert {"cff-version", "message", "title", "authors"} <= set(top)  # required by the format
    assert top["cff-version"] == "1.2.0" and top["license"] == "GPL-3.0-or-later"
    assert top["version"].strip('"') == __version__
    # The author chose to give this address (2026-12-20); no other may appear.
    assert re.findall(r"[\w.+-]+@[\w.-]+", text) == ["ab.syed62@gmail.com"]
    assert re.search(r"^doi:", text, re.MULTILINE) is None or re.search(
        r'^doi: "10\.\d{4,}/\S+"$', text, re.MULTILINE
    )  # only a registered DOI, never a made-up one
    notes = (REPOSITORY / "docs/release/RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert notes.startswith(f"# PyR stateplot {__version__}")


@pytest.mark.parametrize(
    "name",
    ["README.md", "docs/development/WORKING_ON_THE_PROJECT.md", "docs/release/LICENCE_CHECKLIST.md",
     "docs/release/RELEASE_NOTES.md", "THIRD_PARTY_NOTICES.md"],
)  # fmt: skip
def test_links_lead_to_files(name):
    page = REPOSITORY / name
    links = re.findall(r"\]\(([^)#]+)\)", page.read_text(encoding="utf-8"))
    for link in links:
        if not link.startswith("https://"):
            assert (page.parent / link).exists(), link


@pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed")
def test_the_guide_has_no_links_that_the_window_would_not_open():
    links = re.findall(r"\]\(([^)]+)\)", GUIDE.read_text(encoding="utf-8"))
    assert all(link.startswith("https://") for link in links)

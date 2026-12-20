"""Write the licences of the code by others inside Qt (docs/release/LICENCE_CHECKLIST.md).

    uv run python -I scripts/collect_qt_licences.py 6.12.0 <folder>

The folder holds the unpacked source archives of Qt and Qt for Python as ``qtbase``, ``qtsvg``,
``qtimageformats`` and ``pyside-setup``. Qt describes every piece of outside code in files named
``qt_attribution.json``. A piece without a licence text stops the script.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "packaging/licences/qt-for-python"
NAME = "THIRD_PARTY_IN_QT.txt"
ARCHIVES = ("qtbase", "qtsvg", "qtimageformats", "pyside-setup")
# The parts of Qt that the program contains. Qt's tests, build tools, database and Wayland
# parts are not in a package for macOS or Windows.
MODULES = {"qtcore", "qtdbus", "qtgui", "qtnetwork", "qtsvg", "qtwidgets", "qtimageformats",
           "QtForPython"}  # fmt: skip
LINE = "=" * 80


def lines_of(value: str | list[str]) -> str:
    return value if isinstance(value, str) else "\n".join(value)


def pieces(sources: Path) -> list[tuple[Path, dict]]:
    """(folder, description) of the outside code in the parts of Qt that the program contains."""
    found = []
    for archive in ARCHIVES:
        if not (sources / archive).is_dir():
            raise SystemExit(f"{archive} is missing in {sources}")
        for file in sorted((sources / archive).rglob("qt_attribution.json")):
            if {"tests", "examples"} & set(file.relative_to(sources).parts):
                continue
            entries = json.loads(file.read_text(encoding="utf-8"), strict=False)
            for entry in entries if isinstance(entries, list) else [entries]:
                used = "libs" in entry.get("QtParts", ["libs"])
                if entry["QDocModule"] in MODULES and used:
                    found.append((file.parent, entry))
    return sorted(found, key=lambda piece: piece[1]["Name"].lower())


def standard_text(sources: Path, licence: str) -> str | None:
    for archive in ARCHIVES:
        file = sources / archive / "LICENSES" / f"{licence}.txt"
        if file.is_file():
            return file.read_text(encoding="utf-8")
    return None


def document(version: str, sources: Path) -> str:
    parts = [
        f"Code by others inside Qt {version} and Qt for Python {version}\n\n"
        "Collected from Qt's own source archives by scripts/collect_qt_licences.py.\n"
        "Some pieces are used on one operating system only. Standard licence texts that\n"
        "several pieces share follow at the end."
    ]
    standard: dict[str, str] = {}
    for folder, entry in pieces(sources):
        names = entry.get("LicenseFiles") or [entry.get("LicenseFile")]
        texts = [(folder / name).read_text(encoding="utf-8").strip("\n") for name in names if name]
        licences = re.split(r" (?:AND|OR|WITH) ", entry.get("LicenseId", ""))
        shared = {name: standard_text(sources, name) for name in licences if name}
        if not texts and (not shared or None in shared.values()):
            raise SystemExit(f"{entry['Name']} ({folder}) has no licence text")
        standard |= {name: text for name, text in shared.items() if text}
        if "CopyrightFile" in entry:
            owner = (folder / entry["CopyrightFile"]).read_text(encoding="utf-8").strip("\n")
        else:
            owner = lines_of(entry["Copyright"])
        head = [f"{entry['Name']} {entry.get('Version', '')}".strip(), entry.get("QtUsage", "")]
        head.append(f"Licence: {entry.get('LicenseId') or entry['License']}")
        parts.append("\n\n".join([*(h for h in head if h), owner, *texts]))
    for name, text in sorted(standard.items()):
        parts.append(f"Standard text: {name}\n\n" + text.strip("\n"))
    return f"\n\n{LINE}\n".join(parts) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    (TARGET / NAME).write_text(document(sys.argv[1], Path(sys.argv[2])), encoding="utf-8")
    print(f"{NAME}: {len(pieces(Path(sys.argv[2])))} pieces")

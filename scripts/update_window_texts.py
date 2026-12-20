"""Write the list of the window's texts for translators (ADR-028).

    uv run python scripts/update_window_texts.py          write the catalogue
    uv run python scripts/update_window_texts.py --check  only say whether it is up to date

Every text is a plain string in a call of ``tr`` or ``trn``. The list is in the usual gettext
format (.pot) and names the files, without line numbers, so it changes only with the texts.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

PRESENTATION = Path(__file__).resolve().parents[1] / "src/pyr_stateplot/presentation"
CATALOGUE = PRESENTATION / "locale/pyr-stateplot.pot"
HEADER = """\
# The texts of the window of PyR stateplot. Written by scripts/update_window_texts.py.
# Keep every {name} in a translation; & marks the key of a menu item.
msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"
"Content-Transfer-Encoding: 8bit\\n"
"Plural-Forms: nplurals=2; plural=(n != 1);\\n"
"""


def texts_in(path: Path) -> list[tuple[str, str | None]]:
    """(text, plural form) of every call; refuses a text that is put together in the call."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        wanted = {"tr": 1, "trn": 2}.get(node.func.id)
        if wanted is None:
            continue
        values = [a.value if isinstance(a, ast.Constant) else None for a in node.args[:wanted]]
        if len(values) < wanted or not all(isinstance(v, str) and v for v in values):
            raise SystemExit(f"{path.name}:{node.lineno}: the text must be a plain string")
        found.append((values[0], values[1] if wanted == 2 else None))
    return found


def collect() -> dict[tuple[str, str | None], list[str]]:
    texts: dict[tuple[str, str | None], list[str]] = {}
    for path in sorted(PRESENTATION.rglob("*.py")):
        for key in texts_in(path):
            files = texts.setdefault(key, [])
            if path.name not in files:
                files.append(path.name)
    return texts


def quoted(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def catalogue() -> str:
    parts = [HEADER]
    for (text, plural), files in sorted(collect().items(), key=lambda kv: (kv[1], kv[0][0])):
        lines = [f"#: {' '.join(files)}"]
        if "{" in text:
            lines.append("#, python-brace-format")
        lines.append(f"msgid {quoted(text)}")
        if plural is None:
            lines.append('msgstr ""')
        else:
            lines += [f"msgid_plural {quoted(plural)}", 'msgstr[0] ""', 'msgstr[1] ""']
        parts.append("\n".join(lines) + "\n")
    return "\n".join(parts)


def main() -> int:
    new = catalogue()
    old = CATALOGUE.read_text(encoding="utf-8") if CATALOGUE.is_file() else ""
    if "--check" in sys.argv[1:]:
        print("up to date" if new == old else "out of date: run this script without --check")
        return int(new != old)
    CATALOGUE.parent.mkdir(exist_ok=True)
    CATALOGUE.write_text(new, encoding="utf-8")
    print(f"{len(collect())} texts in {CATALOGUE.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

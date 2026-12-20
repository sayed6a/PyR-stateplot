"""The window's texts are kept in a catalogue, apart from the code (section 17.5, ADR-028)."""

from __future__ import annotations

import ast
import importlib.util
import re
import struct
from pathlib import Path

import pytest

from pyr_stateplot.presentation import texts

ROOT = Path(__file__).resolve().parents[2]
PRESENTATION = ROOT / "src/pyr_stateplot/presentation"


def script():
    spec = importlib.util.spec_from_file_location(
        "update_window_texts", ROOT / "scripts/update_window_texts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_mo(path: Path, entries: dict[str, str]) -> None:
    """A compiled gettext file, as the usual tools write it."""
    header = (
        "Content-Type: text/plain; charset=UTF-8\n"
        "Plural-Forms: nplurals=3; plural=(n==1 ? 0 : n<5 ? 1 : 2);\n"
    )
    entries = {"": header, **entries}
    pairs = sorted((k.encode(), v.encode()) for k, v in entries.items())
    keys, values, at = [], [], 28 + 16 * len(pairs)
    for part, table in ((0, keys), (1, values)):
        for pair in pairs:
            table.append((len(pair[part]), at))
            at += len(pair[part]) + 1
    head = struct.pack("<7I", 0x950412DE, 0, len(pairs), 28, 28 + 8 * len(pairs), 0, at)
    body = b"".join(struct.pack("<2I", *row) for row in (*keys, *values))
    data = b"".join(p[part] + b"\0" for part in (0, 1) for p in pairs)
    path.parent.mkdir(parents=True)
    path.write_bytes(head + body + data)


def test_without_a_translation_the_english_text_is_shown():
    assert texts.tr("Save Graph") == "Save Graph"
    assert texts.tr("{count} changed cell(s)", count=3) == "3 changed cell(s)"
    assert texts.tr("{not a field}") == "{not a field}"  # only filled in when values are given
    assert [texts.trn("{count} page", "{count} pages", n) for n in (0, 1, 2)] == [
        "0 pages", "1 page", "2 pages",
    ]  # fmt: skip


def test_a_translation_needs_no_change_in_the_code(tmp_path, monkeypatch):
    write_mo(
        tmp_path / "xx/LC_MESSAGES/pyr-stateplot.mo",
        {
            "Save Graph": "Запис",
            "{name}, revision {revision}": "{revision} – {name}",
            "{count} page\0{count} pages": "{count} one\0{count} few\0{count} many",
            "Use Revision {latest}": "{wrong}",
            "Page {number}": "{number:x!}",
        },
    )
    monkeypatch.setattr(texts, "_texts", texts.load(tmp_path, ["xx"]))
    assert texts.tr("Save Graph") == "Запис"
    assert texts.tr("{name}, revision {revision}", name="A", revision=2) == "2 – A"
    forms = [texts.trn("{count} page", "{count} pages", n) for n in (1, 3, 7)]
    assert forms == ["1 one", "3 few", "7 many"]
    assert texts.tr("Not translated yet") == "Not translated yet"
    # A mistake in a translation never stops the window.
    assert texts.tr("Use Revision {latest}", latest=4) == "Use Revision 4"
    assert texts.tr("Page {number}", number=1) == "Page 1"


def test_a_value_is_never_read_as_a_placeholder():
    assert texts.tr("Opened project {name}", name="{secret}") == "Opened project {secret}"


def test_the_catalogue_is_up_to_date():
    tool = script()
    assert tool.CATALOGUE.read_text(encoding="utf-8") == tool.catalogue(), (
        "run: uv run python scripts/update_window_texts.py"
    )


def test_every_placeholder_gets_its_value():
    """``tr("{a}", b=1)`` would only fail when that text is shown."""
    problems = []
    for path in sorted(PRESENTATION.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or getattr(node.func, "id", "") not in ("tr", "trn"):
                continue
            plural = node.func.id == "trn"
            given = {k.arg for k in node.keywords} | ({"count"} if plural else set())
            for argument in node.args[: 2 if plural else 1]:
                if not node.keywords and not plural:
                    continue
                wanted = set(re.findall(r"\{(\w+)", argument.value))
                if wanted != given:
                    problems.append(f"{path.name}:{node.lineno}: {wanted ^ given}")
    assert problems == []


# Texts of the window that stay outside the catalogue, each for a reason.
OUTSIDE = {
    # Scientific terms stored with the design and used in the methods text.
    ("design_view.py", "experimental unit"),
    ("design_view.py", "independent experimental unit"),
    # Names for the stylesheet.
    ("inspector.py", "inspectorKind"),
    ("inspector.py", "inspectorTitle"),
    ("inspector.py", "inspectorLabel"),
    ("inspector.py", "inspectorValue"),
}
NOT_SHOWN = {"setObjectName", "setStyleSheet", "getLogger", "QKeySequence"}
WITHOUT_TEXTS = {"theme.py", "icons.py", "plain_text.py", "keyboard.py", "texts.py"}


def loose_texts(source: str):
    """(line, text) of what reads like a text of the window and is not in ``tr``."""

    def look(node, shown):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in ("tr", "trn"):
                for keyword in node.keywords:
                    yield from look(keyword.value, True)
                return
            if name in NOT_SHOWN or ast.unparse(node.func).startswith(("_log.", "logger.")):
                return
        if isinstance(node, (ast.Compare, ast.Assert)):
            return
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return  # a description of the code
        for field, value in ast.iter_fields(node):
            if field in ("annotation", "returns"):
                continue
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, ast.AST):
                    yield from look(child, shown)
        if isinstance(node, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        else:
            return
        words = re.sub(r"<[^>]*>?|&\w+;", " ", text)
        if re.search(r"[A-Z][a-z]|[A-Za-z][,;:.]? +[(A-Za-z]", words):
            yield node.lineno, text

    yield from look(ast.parse(source), True)


def test_new_texts_go_into_the_catalogue():
    found = {
        (path.name, text): line
        for path in sorted(PRESENTATION.rglob("*.py"))
        if path.name not in WITHOUT_TEXTS
        for line, text in loose_texts(path.read_text(encoding="utf-8"))
    }
    assert {k: v for k, v in found.items() if k not in OUTSIDE} == {}
    assert OUTSIDE <= set(found)  # no exception that is no longer needed


@pytest.mark.parametrize(
    "code, caught",
    [
        ('QLabel("Save now")', True),
        ('QLabel(f"{n} rows left")', True),
        ('QLabel(tr("Save now"))', False),
        ('QLabel(tr("{a} of it", a="Half"))', True),
        ('x.setObjectName("Some name")', False),
        ('"""A description of the code."""', False),
    ],
)
def test_the_search_for_loose_texts_works(code, caught):
    assert bool(list(loose_texts(code))) is caught


def test_the_catalogue_refuses_a_text_made_in_the_call(tmp_path):
    source = tmp_path / "view.py"
    source.write_text('tr(f"{n} rows")\n')
    with pytest.raises(SystemExit, match=r"view.py:1: the text must be a plain string"):
        script().texts_in(source)

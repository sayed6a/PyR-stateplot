"""Hostile files and folders, processes, the network and the log (PRD v1.0 section 18).

Archives have their own hostile cases in test_archive.py. docs/testing/SECURITY_REVIEW.md says
which test stands for which requirement.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import logging
import os
import sqlite3
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import pytest
from openpyxl import Workbook

from pyr_stateplot.bootstrap import dependency_check
from pyr_stateplot.domain.dataset import ImportOptions, SourceFormat
from pyr_stateplot.domain.errors import (
    DamagedRecordError,
    DatasetImportError,
    ProjectError,
    ProjectIntegrityError,
    RecoveryError,
    RenderError,
)
from pyr_stateplot.infrastructure.importers import xlsx_importer
from pyr_stateplot.infrastructure.rendering import matplotlib_renderer
from pyr_stateplot.shared.logging_config import failure_text
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.projects import create_valid_project, make_service, raw_connection
from tests.integration.test_graphics import GraphProject
from tests.integration.test_recovery import interrupt

REPOSITORY = Path(__file__).resolve().parents[2]
PACKAGE = REPOSITORY / "src" / "pyr_stateplot"
PLANTED = (
    "CREATE TRIGGER planted AFTER INSERT ON provenance_events "
    "BEGIN UPDATE projects SET description = 'changed'; END"
)


def change_database(root, sql):
    conn = raw_connection(root)
    try:
        conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------- a project folder from someone else
@pytest.mark.parametrize(
    ("sql", "named"),
    [
        (PLANTED, "trigger planted added"),
        ("DROP TRIGGER analysis_results_no_update", "trigger analysis_results_no_update missing"),
        ("CREATE VIEW extra AS SELECT 1", "view extra added"),
    ],
)
def test_a_folder_with_changed_rules_is_not_opened(tmp_path, sql, named):
    root = create_valid_project(tmp_path)
    change_database(root, sql)
    service = make_service()
    report = service.inspect_project(root)
    assert [i.code for i in report.errors()] == ["schema_altered"]
    assert named in report.errors()[0].message
    for attempt in (service.open_project, service.migrate_project, service.rebuild_manifest):
        with pytest.raises(ProjectIntegrityError):
            attempt(root)


def test_a_rule_with_a_changed_body_is_found(tmp_path):
    root = create_valid_project(tmp_path)
    conn = raw_connection(root)
    sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'analysis_results_no_update'"
    ).fetchone()[0]
    conn.close()
    change_database(root, "DROP TRIGGER analysis_results_no_update")
    change_database(root, sql.replace("BEFORE UPDATE", "BEFORE DELETE", 1))
    [issue] = make_service().inspect_project(root).errors()
    assert "analysis_results_no_update changed" in issue.message


def test_an_added_table_is_only_a_warning(tmp_path):
    """It cannot act by itself, and refusing it could lock people out of their own work."""
    root = create_valid_project(tmp_path)
    change_database(root, "CREATE TABLE notes (text TEXT)")
    report = make_service().inspect_project(root)
    assert report.ok and [i.code for i in report.warnings()] == ["schema_differs"]
    make_service().open_project(root).close()


def test_repairs_do_not_run_a_planted_rule(tmp_path):
    root = create_valid_project(tmp_path)
    change_database(root, PLANTED)
    service = make_service()
    with pytest.raises(RecoveryError) as restored:
        service.restore_files(root, tmp_path)
    assert restored.value.code == "schema_altered"
    interrupt(root, "journal")
    with pytest.raises(RecoveryError) as recovered:
        service.recover_database(root)
    assert recovered.value.code == "schema_altered"
    conn = raw_connection(root)
    assert conn.execute("SELECT count(*) FROM projects WHERE description='changed'").fetchone() == (
        0,
    )
    conn.close()


@pytest.mark.parametrize(
    "stored", ["{}", "{", "[]", "[" * 100_000], ids=["empty", "cut off", "list", "very deep"]
)
def test_a_damaged_record_is_one_clear_error(tmp_path, data_files, stored):
    project = GraphProject(tmp_path, data_files)
    figure = project.figure()
    graph = project.graphs.list(project.session)[0]
    conn = sqlite3.connect(project.session.root / "project.sqlite")
    conn.execute("UPDATE graphs SET configuration_json = ?", (stored,))
    conn.execute("UPDATE figures SET page_configuration_json = ?", (stored,))
    conn.commit()
    conn.close()
    session = project.session
    for read in (
        lambda: project.graphs.list(session),
        lambda: project.graphs.get(session, graph.graph_id),
        lambda: project.figures.get(session, figure.figure_id),
    ):
        with pytest.raises(DamagedRecordError, match="cannot be read") as caught:
            read()
        assert isinstance(caught.value, ProjectError) and caught.value.user_action
    session.close()


def test_a_huge_size_in_a_stored_graph_is_not_drawn(tmp_path, data_files):
    project = GraphProject(tmp_path, data_files)
    spec = project.spec()
    huge = dataclasses.replace(spec, style=dataclasses.replace(spec.style, width_mm=1e7))
    preview = project.graphs.preview(project.session, huge)
    assert preview.png is None
    assert any("Width and height" in i.message for i in preview.resolved.result.issues)
    project.session.close()


# --------------------------------------------------------------------------- Excel files
SHEET = "xl/worksheets/sheet1.xml"
NAMESPACE = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def workbook(path, sheet=None):
    """A real workbook whose sheet is replaced by ``sheet``."""
    book = Workbook()
    book.active.append(["a", "b"])
    book.active.append([1, 2])
    plain = path.with_name("plain.xlsx")
    book.save(plain)
    with zipfile.ZipFile(plain) as source, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for name in source.namelist():
            content = source.read(name)
            out.writestr(name, sheet if name == SHEET and sheet is not None else content)
    return path


def sheet_xml(cell, declarations=""):
    return (
        f'<?xml version="1.0"?>{declarations}<worksheet xmlns="{NAMESPACE}"><sheetData>'
        f'<row r="1"><c r="A1" t="inlineStr"><is><t>{cell}</t></is></c></row>'
        "</sheetData></worksheet>"
    )


def read(path):
    return xlsx_importer.read_xlsx(path, ImportOptions(SourceFormat.XLSX, has_header=False))


def refused(path):
    with pytest.raises(DatasetImportError) as caught:
        read(path)
    assert caught.value.user_action
    return caught.value.issues[0]


def test_text_that_multiplies_itself_is_refused(tmp_path):
    entities = '<!ENTITY a0 "lollollollol">' + "".join(
        f'<!ENTITY a{n} "{f"&a{n - 1};" * 10}">' for n in range(1, 10)
    )
    issue = refused(workbook(tmp_path / "x.xlsx", sheet_xml("&a9;", f"<!DOCTYPE w [{entities}]>")))
    assert issue.code == "unreadable_workbook" and "amplification" in issue.message


def test_a_workbook_cannot_read_another_file(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("do not read")
    declaration = f'<!DOCTYPE w [<!ENTITY e SYSTEM "{secret.as_uri()}">]>'
    issue = refused(workbook(tmp_path / "x.xlsx", sheet_xml("&e;", declaration)))
    assert issue.code == "unreadable_workbook" and "do not read" not in issue.message


def test_a_small_file_that_unpacks_to_a_large_one_is_refused_unread(tmp_path, monkeypatch):
    path = workbook(tmp_path / "x.xlsx", sheet_xml("x" * 60_000_000))
    assert path.stat().st_size < 100_000
    monkeypatch.setattr(xlsx_importer, "load_workbook", lambda *_a, **_k: pytest.fail("read"))
    assert refused(path).code == "workbook_too_large"
    with pytest.raises(DatasetImportError):
        xlsx_importer.sheet_names(path)


def test_the_unpacked_size_is_limited(tmp_path, monkeypatch):
    path = workbook(tmp_path / "x.xlsx")
    with zipfile.ZipFile(path) as archive:
        total = sum(i.file_size for i in archive.infolist())
    monkeypatch.setattr(xlsx_importer, "MAX_UNPACKED_BYTES", total)
    assert read(path).columns[0].to_pylist() == ["a", "1"]
    monkeypatch.setattr(xlsx_importer, "MAX_UNPACKED_BYTES", total - 1)
    assert refused(path).code == "workbook_too_large"


def test_repetitive_but_real_data_are_accepted(tmp_path):
    """The same small number in every cell compresses as well as real data ever do."""
    letters = [chr(ord("A") + n) for n in range(20)]
    rows = "".join(
        f'<row r="{r}">' + "".join(f'<c r="{c}{r}" t="n"><v>0</v></c>' for c in letters) + "</row>"
        for r in range(1, 100_001)
    )
    sheet = f'<worksheet xmlns="{NAMESPACE}"><sheetData>{rows}</sheetData></worksheet>'
    path = workbook(tmp_path / "zeros.xlsx", sheet)
    with zipfile.ZipFile(path) as archive:
        part = max(archive.infolist(), key=lambda i: i.file_size)
    assert part.file_size > xlsx_importer._RATIO_FROM_BYTES
    assert part.file_size < xlsx_importer.MAX_RATIO / 4 * part.compress_size
    xlsx_importer._check_size(path)


def test_a_sheet_damaged_in_the_middle_is_explained(tmp_path):
    cut = sheet_xml("text").replace("</row>", "</row><row")
    assert refused(workbook(tmp_path / "x.xlsx", cut)).code == "unreadable_workbook"


@pytest.mark.parametrize("rows", [0, 20_000], ids=["while loading", "while reading"])
def test_a_damaged_workbook_is_not_kept_open(tmp_path, monkeypatch, rows):
    """Windows would not let the user move or delete it."""
    filler = "".join(f'<row r="{n}"><c r="A{n}"><v>1</v></c></row>' for n in range(2, rows + 2))
    cut = sheet_xml("text").replace("</row>", f"</row>{filler}<row")
    if rows:  # without a stated size, openpyxl reads the whole sheet while loading
        cut = cut.replace("<sheetData>", '<dimension ref="A1:A9"/><sheetData>')
    path = workbook(tmp_path / "x.xlsx", cut)
    handles, loaded = [], []
    original = xlsx_importer.load_workbook

    def watched(handle, **options):
        handles.append(handle)
        loaded.append(original(handle, **options))
        return loaded[-1]

    monkeypatch.setattr(xlsx_importer, "load_workbook", watched)
    assert refused(path).code == "unreadable_workbook"
    assert handles and all(handle.closed for handle in handles)
    assert len(loaded) == (2 if rows else 0)  # each case fails where its name says


# --------------------------------------------------------------------------------- images
def blank_png(path, width, height):
    """One bit for each pixel, all the same: a very small file."""

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    packer, row = zlib.compressobj(9), bytes(1 + (width + 7) // 8)
    data = b"".join(packer.compress(row) for _ in range(height)) + packer.flush()
    header = struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", data) + chunk(b"IEND", b"")
    )
    return path


def test_a_small_image_file_with_a_huge_picture_is_refused_unread(tmp_path, monkeypatch):
    renderer = matplotlib_renderer.MatplotlibRenderer()
    assert renderer.image_size(blank_png(tmp_path / "ok.png", 300, 200)) == (300, 200)
    monkeypatch.setattr(matplotlib_renderer, "imread", lambda _path: pytest.fail("decoded"))
    for name, width, height in (("above.png", 10_000, 8_001), ("far above.png", 40_000, 20_000)):
        path = blank_png(tmp_path / name, width, height)
        assert path.stat().st_size < 200_000
        with pytest.raises(RenderError, match="pixels"):
            renderer.image_size(path)


# ------------------------------------------------------------------------------ R process
def test_the_start_up_check_gives_r_no_secrets_and_an_empty_folder(monkeypatch):
    monkeypatch.setenv("MY_ACCESS_TOKEN", "secret")
    seen = {}

    def run(args, **kwargs):
        seen.update(kwargs, files=os.listdir(kwargs["cwd"]))
        return subprocess.CompletedProcess(args, 0, "R_VERSION=4.5.2\nJSONLITE=2.0.0\n", "")

    result = dependency_check.check_r(Path(sys.executable), run=run)
    assert result.status is dependency_check.CheckStatus.OK
    assert "MY_ACCESS_TOKEN" not in seen["env"] and "PATH" in seen["env"]
    assert seen["files"] == [] and seen["shell"] is False
    assert not Path(seen["cwd"]).exists()  # removed afterwards


def test_r_is_never_taken_from_the_current_folder(tmp_path, monkeypatch):
    name = "Rscript.exe" if sys.platform == "win32" else "Rscript"
    for folder in ("beside the data", "installed"):
        program = tmp_path / folder / name
        program.parent.mkdir()
        program.write_text("#!/bin/sh\n")
        program.chmod(0o755)
    monkeypatch.chdir(tmp_path / "beside the data")
    find = dependency_check.rscript_on_path
    relative = os.pathsep.join(["", ".", os.path.join("..", "beside the data")])
    assert find("Rscript", relative) is None
    found = find("Rscript", os.pathsep.join([relative, str(tmp_path / "installed")]))
    assert Path(found).parent == tmp_path / "installed"
    monkeypatch.setenv("PATH", relative)
    assert find("Rscript") is None


# -------------------------------------------------------------------------------- network
NETWORK_MODULES = {
    "aiohttp", "ftplib", "http", "httpx", "imaplib", "poplib", "requests", "smtplib", "ssl",
    "urllib", "urllib3", "webbrowser", "xmlrpc", "PySide6.QtNetwork", "PySide6.QtWebEngineCore",
}  # fmt: skip


def test_no_module_of_the_application_uses_the_network():
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            elif isinstance(node, ast.Attribute) and ast.unparse(node.value) == "socket":
                names = [f"socket.{node.attr}"] if node.attr != "gethostname" else []
            found += [
                f"{path.name}: {name}"
                for name in names
                if name.startswith("socket.")
                or any(name == m or name.startswith(m + ".") for m in NETWORK_MODULES)
            ]
    assert found == []


WATCHED_RUN = """
import json, sys
seen = {"network": [], "programs": []}
def hook(event, args):
    if event.startswith(("socket.connect", "socket.getaddrinfo", "socket.bind", "urllib.")):
        seen["network"].append(event)
    elif event in ("subprocess.Popen", "os.exec", "os.posix_spawn", "os.system"):
        program = args[0]
        if program is None:  # Windows: the program is the start of the command line
            line = args[1]
            program = line[1:].split('"')[0] if line.startswith('"') else line.split()[0]
        seen["programs"].append([event, str(program)])
import pytest
sys.addaudithook(hook)
code = pytest.main(["-q", "-p", "no:cacheprovider", sys.argv[1]])
print("SEEN" + json.dumps({"code": int(code), **seen}))
"""


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_the_whole_workflow_works_offline_and_starts_only_r():
    """PRD section 20 from import to report and archive. On macOS the system also blocks the
    network for the process and for the R processes it starts."""
    command = [
        sys.executable, "-c", WATCHED_RUN, "tests/integration/test_acceptance_scenario.py",
    ]  # fmt: skip
    if sys.platform == "darwin":
        profile = "(version 1)(allow default)(deny network*)"
        command = ["/usr/bin/sandbox-exec", "-p", profile, *command]
    done = subprocess.run(command, cwd=REPOSITORY, capture_output=True, text=True, timeout=300)
    [line] = [x for x in done.stdout.splitlines() if x.startswith("SEEN")]
    seen = json.loads(line.removeprefix("SEEN"))
    assert seen["code"] == 0, done.stdout[-2000:]
    assert seen["network"] == []
    assert seen["programs"], "the analyses must have started R"
    started = {name for _event, name in seen["programs"]}
    # Python's own ``platform`` module asks these two for the description of the computer.
    assert REAL_RSCRIPT in started and started <= {REAL_RSCRIPT, "uname", "file"}


# ------------------------------------------------------------------------------------ log
def test_the_log_names_the_error_without_its_message():
    def fail():
        raise DatasetImportError("Patient Jane Doe has the value 7.31")

    with pytest.raises(DatasetImportError) as caught:
        fail()
    text = failure_text(caught.value)
    assert "Jane" not in text and "7.31" not in text
    assert "DatasetImportError" in text and "test_security.py:" in text
    assert failure_text(KeyError("Jane")) == "KeyError [unexpected]"


def test_nothing_logs_the_text_of_an_error():
    """Every log call that mentions a caught error goes through ``failure_text``."""
    found = []
    for path in sorted((PACKAGE / "presentation").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and ast.unparse(node.func).startswith(
                ("_log.", "logger.", "logging.")
            ):
                found += [f"{path.name}: {ast.unparse(a)}" for a in node.args if _raw(a)]
                assert not node.keywords, path.name  # exc_info would write the message
                assert not ast.unparse(node.func).endswith(".exception"), path.name
    assert found == []
    assert logging.getLogger("pyr_stateplot").name == "pyr_stateplot"


def _raw(argument):
    return isinstance(argument, ast.Name) and argument.id in {"exc", "failure", "error", "e"}

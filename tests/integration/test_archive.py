"""Project archives on real projects: round trip, damage, interruption, hostile files."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import textwrap
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from pyr_stateplot.application.archive_service import ArchiveService
from pyr_stateplot.domain.archive import MANIFEST_NAME, ArchiveOptions
from pyr_stateplot.domain.errors import (
    ArchiveCancelledError,
    ArchiveError,
    IncompatibleProjectError,
    InvalidArchiveError,
    ProjectAlreadyExistsError,
    ProjectError,
    ProjectIntegrityError,
    ProjectNotFoundError,
)
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.infrastructure.storage import archive_store as module
from pyr_stateplot.infrastructure.storage.archive_store import (
    FileSystemArchiveStore,
    snapshot_database,
)
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.project_store import FileSystemProjectStore
from tests.fixtures.projects import (
    DATABASE_FILE,
    LATEST_SCHEMA_VERSION,
    TEST_MIGRATION,
    create_valid_project,
    load_migrations,
    make_service,
    raw_connection,
)
from tests.integration.test_graphics import GraphProject

SRC = Path(__file__).resolve().parents[2] / "src"


def archive_service(**kwargs):
    return ArchiveService(FileSystemArchiveStore(FileSystemProjectStore(), **kwargs))


ARCHIVES = archive_service()


@pytest.fixture
def project(tmp_path, data_files):
    """A whole project: dataset, design, analysis, graphs, figure with an image, exports."""
    home = tmp_path / "live"
    home.mkdir()
    p = GraphProject(home, data_files)
    figure = p.figure()
    picture = tmp_path / "photo.png"
    Image.new("RGB", (400, 300), "white").save(picture)
    p.figures.import_image(p.session, picture)
    p.figures.export(p.session, figure.figure_id, [ExportFormat.PDF, ExportFormat.PNG])
    p.session.save()
    p.out = tmp_path / "out"
    p.out.mkdir()
    yield p
    if not p.session.closed:
        p.session.close()


@pytest.fixture
def archive(project):
    ARCHIVES.export(project.session, project.out / "Study.zip")
    return project.out / "Study.zip"


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha256_file(p) for p in root.rglob("*") if p.is_file()}


def rows(root: Path) -> dict[str, list]:
    conn = raw_connection(root)
    try:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {n: conn.execute(f"SELECT * FROM {n} ORDER BY 1").fetchall() for n in names}
    finally:
        conn.close()


def events(root: Path, kind: str) -> list[dict]:
    conn = raw_connection(root)
    try:
        found = conn.execute(
            "SELECT event_payload_json FROM provenance_events WHERE event_type = ?", (kind,)
        ).fetchall()
    finally:
        conn.close()
    return [json.loads(r[0]) for r in found]


def rebuild(source: Path, target: Path, edit) -> Path:
    """Rewrite an archive. ``edit`` changes ``{name: bytes}``; returning True skips
    updating the manifest, so it keeps describing the original files."""
    with zipfile.ZipFile(source) as z:
        files = {i.filename: z.read(i) for i in z.infolist()}
    manifest = json.loads(files.pop(MANIFEST_NAME))
    keep = edit(files, manifest)
    if not keep:
        manifest["files"] = [
            {"path": n, "role": "x", "size_bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
            for n, b in files.items()
        ]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST_NAME, json.dumps(manifest))
        for name, data in files.items():
            z.writestr(name, data)
    return target


def refused(archive: Path, tmp_path: Path, error=InvalidArchiveError):
    """Importing fails and leaves nothing behind anywhere."""
    folder = tmp_path / "import here"
    folder.mkdir(exist_ok=True)
    before = {p for p in tmp_path.rglob("*")}
    with pytest.raises(error) as caught:
        ARCHIVES.import_archive(archive, folder / "Copy")
    assert {p for p in tmp_path.rglob("*")} == before
    return caught.value


# -------------------------------------------------------------------- round trip
def test_round_trip_in_another_place_keeps_everything(project, tmp_path):
    root = project.session.root
    saved = rows(root)
    result = ARCHIVES.export(
        project.session, project.out / "Study", ArchiveOptions(hide_local_folders=False)
    )
    assert result.path == str(project.out / "Study.zip")
    assert result.sha256 == sha256_file(Path(result.path))
    assert sorted(os.listdir(project.out)) == ["Study.zip"]
    project.session.close()
    shutil.rmtree(root.parent)  # the copy must not need the original

    elsewhere = tmp_path / "another folder é" / "deeper"
    elsewhere.mkdir(parents=True)
    copy = elsewhere / "Copy of study"
    identity = ARCHIVES.import_archive(Path(result.path), copy)
    service = make_service()
    report = service.inspect_project(copy)
    assert report.issues == [] and report.project_id == identity.project_id
    restored = rows(copy)
    extra = restored["provenance_events"][:]
    for row in saved.pop("provenance_events"):
        extra.remove(row)
    restored.pop("provenance_events")
    assert restored == saved
    assert len(extra) == 1  # only the import itself

    with service.open_project(copy) as session:
        graph = project.graphs.list(session)[0]
        assert project.graphs.resolve(session, graph.spec).result.drawing is not None
        [figure] = project.figures.list(session)
        assert project.figures.preview(session, figure)[:4] == b"\x89PNG"
        run = project.analyses.list_runs(session)[0]
        assert run.result == project.run.result
        assert project.figures.export(session, figure.figure_id, [ExportFormat.PNG])


def test_reopening_the_imported_project_in_another_process(project, archive, tmp_path):
    ARCHIVES.import_archive(archive, tmp_path / "Copy")
    code = textwrap.dedent("""
        import sys
        from pathlib import Path
        from pyr_stateplot.bootstrap.services import (
            create_dataset_service, create_graph_service, create_project_service)
        with create_project_service().open_project(Path(sys.argv[1])) as session:
            print(len(create_dataset_service().list_datasets(session)),
                  len(create_graph_service().list(session)))
    """)
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path / "Copy")],
        env={**os.environ, "PYTHONPATH": str(SRC)}, capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert done.stdout.split() == ["1", "2"]


def test_what_is_in_the_archive_and_what_is_not(project, tmp_path):
    root = project.session.root
    (root / ".env").write_text("PASSWORD=secret")
    (root / "id_rsa").write_text("PRIVATE KEY")
    (root / ".claude").mkdir()
    (root / ".claude" / "settings.local.json").write_text("{}")
    (root / "data" / "notes.tmp").write_text("scratch")
    (root / "backups").mkdir()
    (root / "backups" / "old.sqlite").write_bytes(b"old")
    (root / "link.csv").symlink_to(tmp_path / "photo.png")
    lock = tmp_path / "renv.lock"
    lock.write_text("{}")
    service = archive_service(environment_files=(lock, tmp_path / "absent.lock"))
    result = service.export(project.session, project.out / "a.zip")

    assert result.left_out == (
        ".claude/settings.local.json", ".env", "data/notes.tmp", "id_rsa", "link.csv",
    )  # fmt: skip
    with zipfile.ZipFile(result.path) as z:
        names = set(z.namelist())
        everything = b"".join(z.read(n) for n in names)
        manifest = json.loads(z.read(MANIFEST_NAME))
        for item in manifest["files"]:
            data = z.read(item["path"])
            assert (len(data), hashlib.sha256(data).hexdigest()) == (
                item["size_bytes"], item["sha256"],
            )  # fmt: skip
        environment = json.loads(z.read("environment/environment.json"))
    assert names == {MANIFEST_NAME} | {f["path"] for f in manifest["files"]}
    for private in (b"secret", b"PRIVATE KEY", b"settings.local", b".env", b"id_rsa", b"notes.tmp"):
        assert private not in everything
    assert not any("backups" in n for n in names)
    roles = {f["role"] for f in manifest["files"]}
    assert roles == {
        "project_identity", "project_database", "project_manifest", "raw_file",
        "dataset_version", "analysis_artifact", "image_asset", "export", "export_description",
        "instructions", "environment",
    }  # fmt: skip
    assert "environment/renv.lock" in names and "README.txt" in names
    assert environment["python_packages"]["pyarrow"]
    assert environment["r_used_by_analyses"]


def test_exports_can_be_left_out(project, tmp_path):
    result = ARCHIVES.export(
        project.session, project.out / "a.zip", ArchiveOptions(include_exports=False)
    )
    assert not any(f.role.startswith("export") for f in result.manifest.files)
    assert any(name.endswith(".pdf") for name in result.left_out)
    ARCHIVES.import_archive(Path(result.path), tmp_path / "Copy")
    assert make_service().inspect_project(tmp_path / "Copy").ok


def test_a_lost_or_edited_export_is_noted_but_does_not_stop_anything(project, tmp_path):
    root = project.session.root
    pdf, png = (next(root.rglob(f"figures/exports/*.{k}")) for k in ("pdf", "png"))
    pdf.unlink()
    png.write_bytes(png.read_bytes() + b"x")
    result = ARCHIVES.export(project.session, project.out / "a.zip")
    assert sorted(n.split(":")[0] for n in result.manifest.notes) == [
        "An exported file is no longer in the project",
        "An exported file was changed after its export",
    ]
    ARCHIVES.import_archive(Path(result.path), tmp_path / "Copy")


def test_local_folder_names_are_hidden_without_touching_the_project(project, tmp_path):
    root = project.session.root
    conn = raw_connection(root)
    [(source,)] = conn.execute("SELECT source_path FROM raw_files").fetchall()
    conn.execute("DROP TRIGGER analysis_executions_final")
    runtime = '{"engine": "R", "library_paths": ["/Users/somebody/Library/R", "/usr/lib/R"]}'
    conn.execute("UPDATE analysis_executions SET runtime_json = ?", (runtime,))
    trigger = next(
        line for line in (m.sql for m in load_migrations() if m.version == 4)
        if "analysis_executions_final" in line
    )  # fmt: skip
    start = trigger.index("CREATE TRIGGER analysis_executions_final")
    conn.execute(trigger[start : trigger.index("END;", start) + 4])
    conn.close()
    live = rows(root)

    hidden = ARCHIVES.export(project.session, project.out / "hidden.zip")
    ARCHIVES.import_archive(Path(hidden.path), tmp_path / "Hidden")
    data = (tmp_path / "Hidden" / DATABASE_FILE).read_bytes()
    assert b"somebody" not in data and source.encode() not in data
    copy = rows(tmp_path / "Hidden")
    assert json.loads(copy["analysis_executions"][0][7])["library_paths"] == [
        "~/Library/R", "/usr/lib/R",
    ]  # fmt: skip
    assert {r[3] for r in copy["raw_files"]} == {None}
    assert copy["analysis_results"] == live["analysis_results"]
    conn = raw_connection(tmp_path / "Hidden")  # the protection is back
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE raw_files SET source_path = 'x'")
    conn.close()

    live.pop("provenance_events")
    now = rows(root)
    now.pop("provenance_events")
    assert now == live  # the project itself still has its records

    shown = ARCHIVES.export(
        project.session, project.out / "shown.zip", ArchiveOptions(hide_local_folders=False)
    )
    ARCHIVES.import_archive(Path(shown.path), tmp_path / "Shown")
    assert rows(tmp_path / "Shown")["raw_files"] == live["raw_files"]


def test_hidden_text_does_not_stay_in_unused_parts_of_the_database(tmp_path):
    root = create_valid_project(tmp_path)
    conn = raw_connection(root)
    conn.execute("PRAGMA secure_delete = OFF")
    [(project_id,)] = conn.execute("SELECT project_id FROM projects").fetchall()
    for i in range(200):
        conn.execute(
            "INSERT INTO raw_files VALUES (?, ?, 'a.csv', ?, NULL, ?, 'text/csv', 1, ?, 'now')",
            (f"r{i}", project_id, f"/Volumes/PrivateLab/{'x' * 300}/{i}", f"p{i}", "0" * 64),
        )
    conn.close()
    copy = tmp_path / "copy.sqlite"
    snapshot_database(root, copy)
    assert b"PrivateLab" in copy.read_bytes()
    conn = module.connect(copy)
    conn.execute("PRAGMA secure_delete = OFF")
    module._hide_local_folders(conn)
    conn.close()
    assert b"PrivateLab" not in copy.read_bytes()


def test_export_and_import_are_recorded(project, archive, tmp_path):
    [exported] = events(project.session.root, "project.exported")
    assert exported["sha256"] == sha256_file(archive) and exported["archive"] == "Study.zip"
    assert str(project.out) not in json.dumps(exported)
    ARCHIVES.import_archive(archive, tmp_path / "Copy")
    [imported] = events(tmp_path / "Copy", "project.imported")
    assert imported["sha256"] == exported["sha256"]
    assert events(tmp_path / "Copy", "project.exported") == []


def test_exporting_changes_no_file_but_the_database(project):
    before = tree(project.session.root)
    ARCHIVES.export(project.session, project.out / "a.zip")
    after = tree(project.session.root)
    assert {k for k in after if after[k] != before.get(k)} == {DATABASE_FILE}
    assert after.keys() == before.keys()


def test_an_empty_project_round_trips(tmp_path):
    root = create_valid_project(tmp_path)
    with make_service().open_project(root) as session:
        result = ARCHIVES.export(session, tmp_path / "a.zip")
    ARCHIVES.import_archive(Path(result.path), tmp_path / "Copy")
    assert make_service().inspect_project(tmp_path / "Copy").issues == []


def test_unpacking_by_hand_gives_a_project_that_opens(project, archive, tmp_path):
    with zipfile.ZipFile(archive) as z:
        z.extractall(tmp_path / "by hand")
    with make_service().open_project(tmp_path / "by hand" / "project") as session:
        assert len(project.figures.list(session)) == 1


# ------------------------------------------------------------------- destinations
def test_existing_files_are_replaced_only_when_asked(project, archive):
    first = archive.read_bytes()
    with pytest.raises(ArchiveError, match="already exists") as caught:
        ARCHIVES.export(project.session, archive)
    assert caught.value.code == "archive_exists" and archive.read_bytes() == first
    ARCHIVES.export(project.session, archive, overwrite=True)
    assert archive.read_bytes() != first
    (project.out / "folder.zip").mkdir()
    with pytest.raises(ArchiveError):
        ARCHIVES.export(project.session, project.out / "folder.zip", overwrite=True)


def test_unusable_destinations(project, archive, tmp_path):
    root = project.session.root
    for bad in (root / "a.zip", root / "data" / "a.zip", Path("a.zip"), tmp_path / "no" / "a.zip"):
        with pytest.raises(ArchiveError):
            ARCHIVES.export(project.session, bad)
    with pytest.raises(ProjectAlreadyExistsError):
        ARCHIVES.import_archive(archive, root)
    (tmp_path / "empty").mkdir()
    with pytest.raises(ProjectAlreadyExistsError):  # even an empty folder is left alone
        ARCHIVES.import_archive(archive, tmp_path / "empty")
    (tmp_path / "dangling").symlink_to(tmp_path / "nowhere")
    with pytest.raises(ProjectAlreadyExistsError):
        ARCHIVES.import_archive(archive, tmp_path / "dangling")
    with pytest.raises(ProjectNotFoundError):
        ARCHIVES.import_archive(archive, tmp_path / "no" / "Copy")
    with pytest.raises(ArchiveError):
        ARCHIVES.import_archive(tmp_path / "absent.zip", tmp_path / "Copy")


def test_closed_project_is_not_exported(project):
    project.session.close()
    with pytest.raises(ProjectError, match="closed"):
        ARCHIVES.export(project.session, project.out / "a.zip")


# ------------------------------------------------------------- damage and failure
@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_a_damaged_project_is_not_archived(project, damage):
    raw = next((project.session.root / "data" / "raw").rglob("*.csv"))
    if damage == "missing":
        raw.unlink()
    else:
        raw.write_bytes(raw.read_bytes().replace(b"8", b"9", 1))
    with pytest.raises(ProjectIntegrityError):
        ARCHIVES.export(project.session, project.out / "a.zip")
    assert os.listdir(project.out) == []


@pytest.mark.parametrize("target", ["inside", "outside"])
def test_links_are_never_archived(project, tmp_path, target):
    raw = next((project.session.root / "data" / "raw").rglob("*.csv"))
    away = (project.session.root if target == "inside" else tmp_path) / "real.csv"
    shutil.move(raw, away)
    raw.symlink_to(away)
    error = ArchiveError if target == "inside" else ProjectIntegrityError
    with pytest.raises(error):
        ARCHIVES.export(project.session, project.out / "a.zip")
    assert os.listdir(project.out) == []


def test_a_file_changing_during_the_export_is_noticed(project, monkeypatch):
    original = FileSystemArchiveStore._write

    def edit_then_write(self, partial, manifest, entries, report):
        raw = next(e.source for e in entries if e.role == "raw_file")
        raw.write_bytes(raw.read_bytes()[::-1])
        return original(self, partial, manifest, entries, report)

    monkeypatch.setattr(FileSystemArchiveStore, "_write", edit_then_write)
    with pytest.raises(ArchiveError, match="changed while"):
        ARCHIVES.export(project.session, project.out / "a.zip")
    assert os.listdir(project.out) == []


def test_a_badly_written_archive_is_never_kept(project, monkeypatch):
    original = FileSystemArchiveStore._write

    def flip_a_byte(self, partial, manifest, entries, report):
        original(self, partial, manifest, entries, report)
        data = bytearray(partial.read_bytes())
        with zipfile.ZipFile(partial) as z:
            info = z.getinfo("project/" + DATABASE_FILE)
        data[info.header_offset + 300] ^= 0xFF
        partial.write_bytes(data)

    monkeypatch.setattr(FileSystemArchiveStore, "_write", flip_a_byte)
    with pytest.raises(InvalidArchiveError):
        ARCHIVES.export(project.session, project.out / "a.zip")
    assert os.listdir(project.out) == []
    assert events(project.session.root, "project.exported") == []


def test_a_full_disk_is_explained(project, monkeypatch):
    def full(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(FileSystemArchiveStore, "_write", full)
    with pytest.raises(ArchiveError, match="disk is full"):
        ARCHIVES.export(project.session, project.out / "a.zip")
    assert os.listdir(project.out) == []


@pytest.mark.parametrize("allowed", [0, 3, 8])
def test_stopping_an_export_leaves_nothing(project, allowed):
    calls = []

    def cancel():
        calls.append(1)
        return len(calls) > allowed

    with pytest.raises(ArchiveCancelledError):
        ARCHIVES.export(project.session, project.out / "a.zip", cancel=cancel)
    assert os.listdir(project.out) == []


def test_stopping_an_import_leaves_nothing(project, archive, tmp_path):
    seen = []
    with pytest.raises(ArchiveCancelledError):
        ARCHIVES.import_archive(
            archive, tmp_path / "Copy", progress=lambda *a: seen.append(a),
            cancel=lambda: len(seen) > 3,
        )  # fmt: skip
    assert seen and not [p for p in tmp_path.iterdir() if "Copy" in p.name]


def test_progress_reaches_the_end(project, tmp_path):
    seen = []
    ARCHIVES.export(
        project.session, project.out / "a.zip", progress=lambda label, f: seen.append((label, f))
    )
    assert [f for _, f in seen] == sorted(f for _, f in seen) and seen[-1][1] == 1.0
    assert {label for label, _ in seen} == {"Writing the archive", "Checking the archive"}


KILL = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    from pyr_stateplot.bootstrap.services import create_archive_service, create_project_service
    what, project, archive, copy = sys.argv[1], *map(Path, sys.argv[2:])
    count = 0
    def progress(label, fraction):
        global count
        count += 1
        if count == 4:
            print("READY", flush=True)
            time.sleep(60)
    if what == "export":
        session = create_project_service().open_project(project)
        create_archive_service().export(session, archive, overwrite=True, progress=progress)
    else:
        create_archive_service().import_archive(archive, copy, progress=progress)
""")


@pytest.mark.parametrize("what", ["export", "import"])
def test_being_killed_half_way_damages_nothing(project, archive, tmp_path, what):
    root = project.session.root
    project.session.close()
    before, finished = tree(root), archive.read_bytes()
    child = subprocess.Popen(
        [sys.executable, "-c", KILL, what, str(root), str(archive), str(tmp_path / "Copy")],
        env={**os.environ, "PYTHONPATH": str(SRC)}, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    try:
        assert child.stdout.readline().strip() == "READY"
    finally:
        child.send_signal(signal.SIGKILL)
        child.wait()
        child.stdout.close()
    after = tree(root)
    if what == "export":
        # The killed copy had the project open: its lock file stays, but the operating
        # system released the lock, so the project opens again and the file goes (ADR-016).
        assert after.pop(".pyr-stateplot.lock", None) is not None
        make_service().open_project(root).close()
        assert not (root / ".pyr-stateplot.lock").exists()
    assert after == before  # the project
    assert archive.read_bytes() == finished  # the earlier archive with that name
    assert not (tmp_path / "Copy").exists()  # no half project
    ARCHIVES.import_archive(archive, tmp_path / "Copy")  # and it can be done again
    assert make_service().inspect_project(tmp_path / "Copy").ok


def test_committed_changes_waiting_in_a_write_ahead_log_are_kept(tmp_path):
    root = create_valid_project(tmp_path)
    conn = raw_connection(root)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA wal_autocheckpoint = 0")
    conn.execute("UPDATE projects SET description = 'only in the log'")
    try:
        assert (root / (DATABASE_FILE + "-wal")).stat().st_size > 0
        shutil.copyfile(root / DATABASE_FILE, tmp_path / "plain.sqlite")
        snapshot_database(root, tmp_path / "snapshot.sqlite")
    finally:
        conn.close()

    def description(path):
        c = sqlite3.connect(path)
        try:
            return c.execute("SELECT description FROM projects").fetchone()[0]
        finally:
            c.close()

    assert description(tmp_path / "plain.sqlite") == "Synthetic prototype study"
    assert description(tmp_path / "snapshot.sqlite") == "only in the log"


def test_a_change_saved_during_the_export_does_not_mix_in(project, monkeypatch, tmp_path):
    """The archive is the project at one moment."""
    original = FileSystemArchiveStore._plan

    def save_meanwhile(self, root, staged, options, now):
        project.graphs.save(project.session, "Added meanwhile", project.spec())
        return original(self, root, staged, options, now)

    monkeypatch.setattr(FileSystemArchiveStore, "_plan", save_meanwhile)
    ARCHIVES.export(project.session, project.out / "a.zip")
    ARCHIVES.import_archive(project.out / "a.zip", tmp_path / "Copy")
    with make_service().open_project(tmp_path / "Copy") as session:
        assert sorted(g.name for g in project.graphs.list(session)) == ["Means", "Raw"]
    assert len(project.graphs.list(project.session)) == 3


# ----------------------------------------------------------- damaged archives
def test_every_single_changed_file_is_detected(project, archive, tmp_path):
    with zipfile.ZipFile(archive) as z:
        names = [n for n in z.namelist() if n != MANIFEST_NAME and z.getinfo(n).file_size]
    for name in names:

        def edit(files, _manifest, name=name):
            files[name] = files[name][:-1] + bytes([files[name][-1] ^ 1])
            return True

        error = refused(rebuild(archive, tmp_path / "bad.zip", edit), tmp_path)
        assert name in str(error)


@pytest.mark.parametrize(
    "fraction", [0.0, 0.3, 0.999], ids=["empty", "cut short", "last bytes missing"]
)
def test_an_incomplete_file_is_refused(archive, tmp_path, fraction):
    data = archive.read_bytes()
    bad = tmp_path / "bad.zip"
    bad.write_bytes(data[: int(len(data) * fraction)])
    assert "not a complete ZIP" in str(refused(bad, tmp_path))


def test_other_files_are_not_archives(tmp_path):
    plain = tmp_path / "a.zip"
    with zipfile.ZipFile(plain, "w") as z:
        z.writestr("hello.txt", "hi")
    assert "not a PyR stateplot project archive" in str(refused(plain, tmp_path))


def remove_dataset(files, _manifest):
    del files[next(n for n in files if n.endswith(".parquet"))]


def remove_unlisted(files, _manifest):
    del files[next(n for n in files if n.endswith(".parquet"))]
    return True


def add_listed(files, _manifest):
    files["project/extra.sh"] = b"#!/bin/sh"


def add_unlisted(files, _manifest):
    files["project/extra.sh"] = b"#!/bin/sh"
    return True


def add_outside(files, _manifest):
    files["other/extra.txt"] = b"x"


def no_database(files, _manifest):
    del files["project/" + DATABASE_FILE]


def corrupt_database(files, _manifest):
    data = bytearray(files["project/" + DATABASE_FILE])
    data[4096 * 3 : 4096 * 8] = b"\xff" * 4096 * 5
    files["project/" + DATABASE_FILE] = bytes(data)


def not_a_database(files, _manifest):
    files["project/" + DATABASE_FILE] = b"hello" * 1000


def leftover_journal(files, _manifest):
    files[f"project/{DATABASE_FILE}-journal"] = b"x" * 100


def other_project(_files, manifest):
    manifest["project_id"] = "00000000-0000-4000-8000-000000000000"
    return True


def altered_data(files, _manifest):
    """Data and archive description agree, but the project's own record does not."""
    name = next(n for n in files if n.endswith(".csv") and "raw" in n)
    files[name] = files[name].replace(b"8", b"9", 1)


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (remove_dataset, "missing"), (remove_unlisted, "missing from the archive"),
        (add_listed, "not part of the project"), (add_unlisted, "does not list"),
        (add_outside, "unknown file"), (no_database, "no project database"),
        (corrupt_database, ""), (not_a_database, "unreadable"), (leftover_journal, "interrupted"),
        (other_project, "another project"), (altered_data, "no longer matches"),
    ],
)  # fmt: skip
def test_wrong_contents_are_refused(archive, tmp_path, edit, message):
    assert message in str(refused(rebuild(archive, tmp_path / "bad.zip", edit), tmp_path))


def edit_database(source: Path, target: Path, sql: str) -> Path:
    def edit(files, _manifest):
        name = "project/" + DATABASE_FILE
        path = target.with_suffix(".sqlite")
        path.write_bytes(files[name])
        conn = sqlite3.connect(path, autocommit=True)
        conn.executescript(sql)
        conn.close()
        files[name] = path.read_bytes()
        path.unlink()

    return rebuild(source, target, edit)


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TRIGGER t AFTER INSERT ON provenance_events BEGIN DELETE FROM graphs; END;",
        "DROP TRIGGER analysis_results_no_update;",
        "CREATE VIEW v AS SELECT 1;",
        "ALTER TABLE graphs ADD COLUMN extra TEXT;",
    ],
)
def test_a_database_with_changed_rules_is_refused(archive, tmp_path, sql):
    error = refused(edit_database(archive, tmp_path / "bad.zip", sql), tmp_path)
    assert error.code == "schema_altered"


def test_a_database_path_outside_the_project_is_refused(archive, tmp_path):
    outside = tmp_path / "victim.txt"
    outside.write_text("untouched")
    trigger = "CREATE TRIGGER raw_files_no_update"
    sql = next(m.sql for m in load_migrations() if trigger in m.sql)
    start = sql.index(trigger)
    definition = sql[start : sql.index("END;", start) + 4]
    bad = edit_database(
        archive, tmp_path / "bad.zip",
        "DROP TRIGGER raw_files_no_update;"
        "UPDATE raw_files SET relative_path = '../../victim.txt';" + definition,
    )  # fmt: skip
    assert "'..'" in str(refused(bad, tmp_path))
    assert outside.read_text() == "untouched"


def test_an_archive_from_a_newer_version_is_explained(archive, tmp_path):
    def newer(_files, manifest):
        manifest["archive_version"] = 2
        return True

    assert "newer version" in str(refused(rebuild(archive, tmp_path / "a.zip", newer), tmp_path))
    bad = edit_database(
        archive, tmp_path / "b.zip",
        f"INSERT INTO schema_migrations VALUES ({LATEST_SCHEMA_VERSION + 1}, 'x', 'now')",
    )  # fmt: skip
    refused(bad, tmp_path, IncompatibleProjectError)


def test_an_archive_from_an_older_version_imports_and_upgrades(tmp_path):
    root = create_valid_project(tmp_path)
    with make_service().open_project(root) as session:
        ARCHIVES.export(session, tmp_path / "a.zip")
    newer = FileSystemProjectStore([*load_migrations(), TEST_MIGRATION])
    ArchiveService(FileSystemArchiveStore(newer)).import_archive(
        tmp_path / "a.zip", tmp_path / "Copy"
    )
    service = make_service(with_test_migration=True)
    assert service.inspect_project(tmp_path / "Copy").pending_migrations
    assert service.migrate_project(tmp_path / "Copy") == [TEST_MIGRATION.version]
    service.open_project(tmp_path / "Copy").close()


# ------------------------------------------------------------- hostile archives
def hostile(source: Path, target: Path, name: str, *, mode: int | None = None, data=b"pwned"):
    """The archive plus one entry its manifest lists truthfully."""

    def edit(files, _manifest):
        files[name] = data

    rebuild(source, target, edit)
    if mode is not None:
        with zipfile.ZipFile(target) as z:
            items = [(i, z.read(i)) for i in z.infolist()]
        with zipfile.ZipFile(target, "w") as z:
            for info, content in items:
                if info.filename == name:
                    info.create_system = 3
                    info.external_attr = mode << 16
                z.writestr(info, content)
    return target


@pytest.mark.parametrize(
    "name",
    [
        "../evil.txt", "../../evil.txt", "project/../../evil.txt", "/tmp/evil-pyr.txt",
        "project/../evil.txt", "C:/evil.txt", "project\\..\\..\\evil.txt", "..\\evil.txt",
        "project/./evil.txt", "project/data//evil.txt", "project/PROJECT.JSON",
        "project/project.json/evil", "project/nul", "project/evil.txt:stream", "project/data/",
    ],
)  # fmt: skip
def test_paths_that_leave_the_folder_are_refused(archive, tmp_path, name):
    error = refused(hostile(archive, tmp_path / "bad.zip", name), tmp_path)
    assert error.code == "unsafe_archive"
    with pytest.raises(InvalidArchiveError):
        ARCHIVES.inspect(tmp_path / "bad.zip")
    assert not Path("/tmp/evil-pyr.txt").exists()


@pytest.mark.parametrize("kind", [stat.S_IFLNK, stat.S_IFIFO, stat.S_IFCHR, stat.S_IFDIR])
def test_links_and_special_files_are_refused(archive, tmp_path, kind):
    bad = hostile(
        archive, tmp_path / "bad.zip", "project/data/link", mode=kind | 0o777, data=b"/etc"
    )
    assert refused(bad, tmp_path).code == "unsafe_archive"


def test_a_name_hidden_behind_a_null_byte_is_refused(archive, tmp_path):
    hostile(archive, tmp_path / "bad.zip", "project/evilXX.csv")
    data = (tmp_path / "bad.zip").read_bytes()
    (tmp_path / "bad.zip").write_bytes(data.replace(b"evilXX.csv", b"evil\x00X.csv"))
    # Refused for its name, not only because the shortened name is missing from the list.
    assert refused(tmp_path / "bad.zip", tmp_path).code == "unsafe_archive"


def test_two_entries_with_one_name_are_refused(archive, tmp_path):
    bad = tmp_path / "bad.zip"
    shutil.copyfile(archive, bad)
    with pytest.warns(UserWarning, match="Duplicate"), zipfile.ZipFile(bad, "a") as z:
        z.writestr("project/project.json", "{}")
    assert refused(bad, tmp_path).code == "unsafe_archive"


def test_encrypted_entries_are_refused(archive, tmp_path):
    data = bytearray(archive.read_bytes())
    central = data.index(b"PK\x01\x02")
    data[central + 8] |= 1
    (tmp_path / "bad.zip").write_bytes(data)
    assert "encrypted" in str(refused(tmp_path / "bad.zip", tmp_path))


def test_an_archive_that_says_it_is_small_but_is_not(archive, tmp_path):
    """A ZIP bomb must state its real size, and the stated size must fit on the disk."""

    def bomb(files, manifest):
        files["project/data/bomb.bin"] = b"\0" * 5_000_000
        manifest["files"].append(
            {"path": "project/data/bomb.bin", "role": "x", "size_bytes": 10, "sha256": "0" * 64}
        )
        return True

    assert "wrong size" in str(refused(rebuild(archive, tmp_path / "a.zip", bomb), tmp_path))


def test_an_archive_too_big_for_the_disk(archive, tmp_path, monkeypatch):
    usage = shutil.disk_usage(tmp_path)
    monkeypatch.setattr(
        module.shutil, "disk_usage", lambda _p: dataclasses.replace(usage, free=10)
        if dataclasses.is_dataclass(usage) else usage._replace(free=10),
    )  # fmt: skip
    assert "are free" in str(refused(archive, tmp_path, ArchiveError))


def test_an_oversized_description_is_refused(archive, tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MAX_MANIFEST_BYTES", 100)
    assert "too large" in str(refused(archive, tmp_path))


def test_deeply_nested_description_is_refused(tmp_path):
    with zipfile.ZipFile(tmp_path / "a.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST_NAME, "[" * 200_000)
    refused(tmp_path / "a.zip", tmp_path)


def test_inspecting_is_quick_and_writes_nothing(project, archive, tmp_path):
    before = tree(tmp_path)
    start = time.perf_counter()
    manifest = ARCHIVES.inspect(archive)
    assert time.perf_counter() - start < 2
    assert manifest.project_name == project.session.identity.name
    assert tree(tmp_path) == before

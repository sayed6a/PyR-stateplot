"""Graphs, figures, images and exports of one project folder (P5, ADR-010).

Graph and figure descriptions live in the database. Images are source files: they are
copied unchanged, checksummed and registered like other managed files. Exports can be
made again, so a missing export never stops a project from opening; each one is still
recorded with its checksum.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pyr_stateplot import __version__
from pyr_stateplot.domain.errors import (
    DuplicateGraphicNameError,
    GraphicNotFoundError,
    GraphicsError,
    PathContainmentError,
)
from pyr_stateplot.domain.figure import FigureInfo, FigureObject, PageSpec, figure_version
from pyr_stateplot.domain.graph import GraphInfo, GraphSpec
from pyr_stateplot.domain.graphics import ExportRecord, ImageAsset
from pyr_stateplot.infrastructure.database import dataset_repository as datasets
from pyr_stateplot.infrastructure.database import graphics_repository as repo
from pyr_stateplot.infrastructure.database.connection import connect, stored_records, transaction
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.file_store import copy_with_checksum, safe_file_name
from pyr_stateplot.infrastructure.storage.manifest import DATABASE_FILE, write_manifest
from pyr_stateplot.infrastructure.storage.paths import resolve_inside, to_relative
from pyr_stateplot.shared.clock import utc_now_iso
from pyr_stateplot.shared.ids import new_id

IMAGES_DIR = "figures/assets"
EXPORT_DIRS = {"graph": "graphs/exports", "figure": "figures/exports"}
EXPORT_SUFFIXES = (".pdf", ".png", ".svg", ".tiff", ".json")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


class FileSystemGraphicsStore:
    def __init__(self, root: Path, *, now: Callable[[], str] = utc_now_iso) -> None:
        self.root = Path(root)
        self.now = now

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        return connect(self.root / DATABASE_FILE, read_only=read_only)

    def _read(self, query: Callable[[sqlite3.Connection], Any]) -> Any:
        conn = self._connect(read_only=True)
        try:
            with stored_records("a graph, figure or image"):
                return query(conn)
        finally:
            conn.close()

    @staticmethod
    def _check_name(conn: sqlite3.Connection, table: str, name: str, own_id: str | None) -> str:
        name = name.strip()
        if not name:
            raise GraphicsError("The name is empty", user_action="Enter a name.")
        owner = repo.name_owner(conn, table, name)
        if owner is not None and owner != own_id:
            raise DuplicateGraphicNameError(
                f"The name {name!r} is already used", user_action="Choose another name."
            )
        return name

    # ------------------------------------------------------------------ graphs
    def save_graph(
        self, name: str, spec: GraphSpec, renderer: dict[str, Any], graph_id: str | None = None
    ) -> GraphInfo:
        conn = self._connect()
        try:
            project = datasets.project_id(conn)
            now = self.now()
            with transaction(conn):
                name = self._check_name(conn, "graphs", name, graph_id)
                event = "graph.updated" if graph_id else "graph.created"
                if graph_id is None:
                    graph_id = new_id()
                    repo.insert_graph(conn, graph_id, project, name, spec, renderer, now)
                else:
                    repo.update_graph(conn, graph_id, name, spec, renderer, now)
                datasets.record_event(
                    conn,
                    project,
                    event,
                    "graph",
                    graph_id,
                    {
                        "name": name,
                        "specification": spec.to_dict(),
                        "renderer": renderer,
                        "app_version": __version__,
                    },
                    now,
                )
            return repo.load_graph(conn, graph_id)
        finally:
            conn.close()

    def get_graph(self, graph_id: str) -> GraphInfo:
        return self._read(lambda conn: repo.load_graph(conn, graph_id))

    def list_graphs(self) -> list[GraphInfo]:
        return self._read(repo.list_graphs)

    # ----------------------------------------------------------------- figures
    def save_figure(
        self,
        name: str,
        page: PageSpec,
        objects: tuple[FigureObject, ...],
        figure_id: str | None = None,
    ) -> FigureInfo:
        conn = self._connect()
        try:
            project = datasets.project_id(conn)
            now = self.now()
            stored_page = page.to_dict(figure_version(objects))
            with transaction(conn):
                name = self._check_name(conn, "figures", name, figure_id)
                event = "figure.updated" if figure_id else "figure.created"
                if figure_id is None:
                    figure_id = new_id()
                    repo.insert_figure(conn, figure_id, project, name, stored_page, now)
                else:
                    repo.update_figure(conn, figure_id, name, stored_page, now)
                repo.replace_objects(conn, figure_id, objects)
                datasets.record_event(
                    conn,
                    project,
                    event,
                    "figure",
                    figure_id,
                    {
                        "name": name,
                        "page": stored_page,
                        "objects": len(objects),
                        "graphs": sorted({o.graph_id for o in objects if o.graph_id}),
                        "images": sorted({o.asset_id for o in objects if o.asset_id}),
                        "app_version": __version__,
                    },
                    now,
                )
            return repo.load_figure(conn, figure_id)
        finally:
            conn.close()

    def get_figure(self, figure_id: str) -> FigureInfo:
        return self._read(lambda conn: repo.load_figure(conn, figure_id))

    def list_figures(self) -> list[FigureInfo]:
        return self._read(repo.list_figures)

    # ------------------------------------------------------------------ images
    def import_image(self, source: Path, size_px: tuple[int, int]) -> ImageAsset:
        source = Path(source)
        media_type = IMAGE_TYPES.get(source.suffix.lower())
        if media_type is None:
            raise GraphicsError(
                f"{source.name} is not a PNG or JPEG image",
                user_action="Save the image as PNG and add it again.",
            )
        asset_id = new_id()
        relative = f"{IMAGES_DIR}/{asset_id}{source.suffix.lower()}"
        target = resolve_inside(self.root, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            sha256, size = copy_with_checksum(source, target)
            asset = ImageAsset(
                asset_id, safe_file_name(source.name), relative, sha256, size, media_type,
                size_px[0], size_px[1], self.now(),
            )  # fmt: skip
            conn = self._connect()
            try:
                project = datasets.project_id(conn)
                with transaction(conn):
                    repo.insert_image(conn, project, asset)
                    datasets.record_event(
                        conn,
                        project,
                        "image.imported",
                        "image_asset",
                        asset_id,
                        {"name": asset.name, "sha256": sha256, "size_bytes": size},
                        asset.created_at,
                    )
            finally:
                conn.close()
        except BaseException:
            target.unlink(missing_ok=True)  # only the copy made above
            raise
        self.rebuild_manifest()
        return asset

    def get_image(self, asset_id: str) -> ImageAsset:
        return self._read(lambda conn: repo.load_image(conn, asset_id))

    def image_path(self, asset_id: str) -> Path:
        """The stored image, after verifying its checksum."""
        asset = self.get_image(asset_id)
        path = resolve_inside(self.root, asset.relative_path)
        if not path.is_file():
            raise GraphicNotFoundError(
                f"The image file {asset.name} is missing",
                user_action="Restore the project from a backup or add the image again.",
            )
        if sha256_file(path) != asset.sha256:
            raise GraphicsError(
                f"The image {asset.name} no longer matches its recorded checksum",
                user_action="Restore the project from a backup or add the image again.",
            )
        return path

    # ----------------------------------------------------------------- exports
    def export_base(self, kind: str, name: str) -> Path:
        """A path without a suffix in the project's export folder, not used by any export."""
        stamp = self.now().replace("-", "").replace(":", "").split(".")[0]
        stem = safe_file_name(f"{name}.x", kind).removesuffix(".x").replace(" ", "_")
        number = 1
        while True:
            extra = "" if number == 1 else f"-{number}"
            base = resolve_inside(self.root, f"{EXPORT_DIRS[kind]}/{stem}_{stamp}{extra}")
            taken = [base.with_name(base.name + s) for s in EXPORT_SUFFIXES]
            if not any(path.exists() for path in taken):
                base.parent.mkdir(parents=True, exist_ok=True)
                return base
            number += 1

    def record_export(self, record: ExportRecord) -> None:
        conn = self._connect()
        try:
            project = datasets.project_id(conn)
            with transaction(conn):
                repo.insert_export(conn, project, record)
                kind = "graph" if record.graph_id else "figure"
                datasets.record_event(
                    conn,
                    project,
                    f"{kind}.exported",
                    kind,
                    record.graph_id or record.figure_id or "",
                    {
                        "export_id": record.export_id,
                        "format": str(record.format),
                        "path": record.relative_path,
                        "sha256": record.sha256,
                        "source_revision": record.source_revision,
                    },
                    record.created_at,
                )
        finally:
            conn.close()

    def list_exports(self) -> list[ExportRecord]:
        return self._read(repo.list_exports)

    def relative(self, path: Path) -> str:
        return to_relative(self.root, path)

    def absolute(self, relative: str) -> Path:
        try:
            return resolve_inside(self.root, relative)
        except PathContainmentError as exc:
            raise GraphicsError(exc.message) from exc

    def file_facts(self, path: Path) -> tuple[str, int]:
        return sha256_file(path), path.stat().st_size

    def timestamp(self) -> str:
        return self.now()

    def rebuild_manifest(self) -> None:
        def facts(conn: sqlite3.Connection) -> tuple[str, list[datasets.RegisteredFile]]:
            return datasets.project_id(conn), datasets.registered_files(conn)

        project, registered = self._read(facts)
        write_manifest(self.root, project, self.now(), registered)

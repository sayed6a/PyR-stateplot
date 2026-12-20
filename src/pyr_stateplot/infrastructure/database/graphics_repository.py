"""SQL for graphs, figures, image assets and export records."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pyr_stateplot.domain.errors import GraphicNotFoundError
from pyr_stateplot.domain.figure import FigureInfo, FigureObject, ObjectType, PageSpec
from pyr_stateplot.domain.graph import GraphInfo, GraphSpec
from pyr_stateplot.domain.graphics import ExportFormat, ExportRecord, ImageAsset


def _json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


# ------------------------------------------------------------------------ graphs
def name_owner(conn: sqlite3.Connection, table: str, name: str) -> str | None:
    column = {"graphs": "graph_id", "figures": "figure_id"}[table]
    row = conn.execute(f"SELECT {column} FROM {table} WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def insert_graph(
    conn: sqlite3.Connection,
    graph_id: str,
    project: str,
    name: str,
    spec: GraphSpec,
    renderer: dict[str, Any],
    now: str,
) -> None:
    link = spec.analysis
    conn.execute(
        "INSERT INTO graphs (graph_id, project_id, dataset_version_id, analysis_id, "
        "analysis_revision, result_id, configuration_json, name, revision, renderer_json, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
        (
            graph_id,
            project,
            spec.dataset_version_id,
            link.analysis_id if link else None,
            link.revision if link else None,
            link.result_id if link else None,
            _json(spec.to_dict()),
            name,
            _json(renderer),
            now,
            now,
        ),
    )


def update_graph(
    conn: sqlite3.Connection,
    graph_id: str,
    name: str,
    spec: GraphSpec,
    renderer: dict[str, Any],
    now: str,
) -> None:
    link = spec.analysis
    changed = conn.execute(
        "UPDATE graphs SET name = ?, dataset_version_id = ?, analysis_id = ?, "
        "analysis_revision = ?, result_id = ?, configuration_json = ?, renderer_json = ?, "
        "revision = revision + 1, updated_at = ? WHERE graph_id = ?",
        (
            name,
            spec.dataset_version_id,
            link.analysis_id if link else None,
            link.revision if link else None,
            link.result_id if link else None,
            _json(spec.to_dict()),
            _json(renderer),
            now,
            graph_id,
        ),
    ).rowcount
    if changed != 1:
        raise GraphicNotFoundError(f"No graph {graph_id!r} in this project")


_GRAPH_SQL = (
    "SELECT graph_id, name, configuration_json, revision, renderer_json, created_at, "
    "COALESCE(updated_at, created_at) FROM graphs "
)


def _graph(row: sqlite3.Row) -> GraphInfo:
    spec = GraphSpec.from_dict(json.loads(row[2]))
    return GraphInfo(row[0], row[1], spec, row[3], json.loads(row[4]), row[5], row[6])


def load_graph(conn: sqlite3.Connection, graph_id: str) -> GraphInfo:
    row = conn.execute(_GRAPH_SQL + "WHERE graph_id = ?", (graph_id,)).fetchone()
    if row is None:
        raise GraphicNotFoundError(f"No graph {graph_id!r} in this project")
    return _graph(row)


def list_graphs(conn: sqlite3.Connection) -> list[GraphInfo]:
    return [_graph(r) for r in conn.execute(_GRAPH_SQL + "ORDER BY created_at, name")]


# ----------------------------------------------------------------------- figures
def insert_figure(
    conn: sqlite3.Connection,
    figure_id: str,
    project: str,
    name: str,
    page: dict[str, object],
    now: str,
) -> None:
    conn.execute(
        "INSERT INTO figures (figure_id, project_id, name, page_configuration_json, revision, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
        (figure_id, project, name, _json(page), now, now),
    )


def update_figure(
    conn: sqlite3.Connection, figure_id: str, name: str, page: dict[str, object], now: str
) -> None:
    changed = conn.execute(
        "UPDATE figures SET name = ?, page_configuration_json = ?, revision = revision + 1, "
        "updated_at = ? WHERE figure_id = ?",
        (name, _json(page), now, figure_id),
    ).rowcount
    if changed != 1:
        raise GraphicNotFoundError(f"No figure {figure_id!r} in this project")


def replace_objects(
    conn: sqlite3.Connection, figure_id: str, objects: tuple[FigureObject, ...]
) -> None:
    """Make the figure's objects exactly ``objects``; identifiers are kept across saves."""
    keep = {o.object_id for o in objects}
    stored = [
        r[0]
        for r in conn.execute(
            "SELECT object_id FROM figure_objects WHERE figure_id = ?", (figure_id,)
        )
    ]
    for object_id in stored:
        if object_id not in keep:
            conn.execute("DELETE FROM figure_objects WHERE object_id = ?", (object_id,))
    for o in objects:
        source = None
        if o.graph_id:
            source = f"graph:{o.graph_id}"
        elif o.asset_id:
            source = f"image:{o.asset_id}"
        # The ON CONFLICT condition keeps an identifier from moving to another figure.
        conn.execute(
            "INSERT INTO figure_objects (object_id, figure_id, object_type, source_reference, "
            "x, y, width, height, rotation, z_index, properties_json, graph_id, asset_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?) "
            "ON CONFLICT (object_id) DO UPDATE SET object_type = excluded.object_type, "
            "source_reference = excluded.source_reference, x = excluded.x, y = excluded.y, "
            "width = excluded.width, height = excluded.height, z_index = excluded.z_index, "
            "properties_json = excluded.properties_json, graph_id = excluded.graph_id, "
            "asset_id = excluded.asset_id WHERE figure_objects.figure_id = excluded.figure_id",
            (
                o.object_id,
                figure_id,
                str(o.object_type),
                source,
                o.x_mm,
                o.y_mm,
                o.width_mm,
                o.height_mm,
                o.z_index,
                _json(o.properties()),
                o.graph_id,
                o.asset_id,
            ),
        )


def _objects(conn: sqlite3.Connection, figure_id: str) -> tuple[FigureObject, ...]:
    rows = conn.execute(
        "SELECT object_id, object_type, x, y, width, height, z_index, graph_id, asset_id, "
        "properties_json FROM figure_objects WHERE figure_id = ? ORDER BY z_index, object_id",
        (figure_id,),
    )
    found = []
    for r in rows:
        properties = json.loads(r[9])
        found.append(
            FigureObject(
                object_id=r[0],
                object_type=ObjectType(r[1]),
                x_mm=r[2],
                y_mm=r[3],
                width_mm=r[4],
                height_mm=r[5],
                z_index=r[6],
                graph_id=r[7],
                asset_id=r[8],
                text=properties["text"],
                font_size_pt=properties["font_size_pt"],
                bold=properties["bold"],
                **FigureObject.added_properties(properties),
            )
        )
    return tuple(found)


_FIGURE_SQL = (
    "SELECT figure_id, name, page_configuration_json, revision, created_at, "
    "COALESCE(updated_at, created_at) FROM figures "
)


def _figure(conn: sqlite3.Connection, row: sqlite3.Row) -> FigureInfo:
    page = PageSpec.from_dict(json.loads(row[2]))
    return FigureInfo(row[0], row[1], page, _objects(conn, row[0]), row[3], row[4], row[5])


def load_figure(conn: sqlite3.Connection, figure_id: str) -> FigureInfo:
    row = conn.execute(_FIGURE_SQL + "WHERE figure_id = ?", (figure_id,)).fetchone()
    if row is None:
        raise GraphicNotFoundError(f"No figure {figure_id!r} in this project")
    return _figure(conn, row)


def list_figures(conn: sqlite3.Connection) -> list[FigureInfo]:
    rows = conn.execute(_FIGURE_SQL + "ORDER BY created_at, name").fetchall()
    return [_figure(conn, r) for r in rows]


# ------------------------------------------------------------------ image assets
def insert_image(conn: sqlite3.Connection, project: str, asset: ImageAsset) -> None:
    conn.execute(
        "INSERT INTO image_assets (asset_id, project_id, name, relative_path, sha256, "
        "size_bytes, media_type, width_px, height_px, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            asset.asset_id,
            project,
            asset.name,
            asset.relative_path,
            asset.sha256,
            asset.size_bytes,
            asset.media_type,
            asset.width_px,
            asset.height_px,
            asset.created_at,
        ),
    )


def load_image(conn: sqlite3.Connection, asset_id: str) -> ImageAsset:
    row = conn.execute(
        "SELECT asset_id, name, relative_path, sha256, size_bytes, media_type, width_px, "
        "height_px, created_at FROM image_assets WHERE asset_id = ?",
        (asset_id,),
    ).fetchone()
    if row is None:
        raise GraphicNotFoundError(f"No image {asset_id!r} in this project")
    return ImageAsset(*row)


# ----------------------------------------------------------------------- exports
def insert_export(conn: sqlite3.Connection, project: str, record: ExportRecord) -> None:
    conn.execute(
        "INSERT INTO graphic_exports (export_id, project_id, graph_id, figure_id, "
        "source_revision, format, relative_path, sha256, size_bytes, width_mm, height_mm, dpi, "
        "renderer_json, metadata_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record.export_id,
            project,
            record.graph_id,
            record.figure_id,
            record.source_revision,
            str(record.format),
            record.relative_path,
            record.sha256,
            record.size_bytes,
            record.width_mm,
            record.height_mm,
            record.dpi,
            _json(record.renderer),
            _json(record.metadata),
            record.created_at,
        ),
    )


def list_exports(conn: sqlite3.Connection) -> list[ExportRecord]:
    rows = conn.execute(
        "SELECT export_id, graph_id, figure_id, source_revision, format, relative_path, sha256, "
        "size_bytes, width_mm, height_mm, dpi, renderer_json, metadata_json, created_at "
        "FROM graphic_exports ORDER BY created_at, relative_path"
    )
    return [
        ExportRecord(
            *r[:4], ExportFormat(r[4]), *r[5:11], json.loads(r[11]), json.loads(r[12]), r[13]
        )
        for r in rows
    ]

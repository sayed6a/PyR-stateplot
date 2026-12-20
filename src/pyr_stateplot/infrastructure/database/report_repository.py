"""SQL for reports, their blocks and their export records (migration 009, ADR-027)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pyr_stateplot.domain.errors import ReportNotFoundError
from pyr_stateplot.domain.graph_model import AnalysisReference
from pyr_stateplot.domain.report import (
    BlockKind,
    ReportBlock,
    ReportExport,
    ReportInfo,
    ReportSpec,
)


def _json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


def name_owner(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute("SELECT report_id FROM reports WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def insert_report(
    conn: sqlite3.Connection, report_id: str, project: str, name: str, spec: ReportSpec, now: str
) -> None:
    conn.execute(
        "INSERT INTO reports (report_id, project_id, name, configuration_json, revision, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
        (report_id, project, name, _json(spec.settings()), now, now),
    )
    _insert_blocks(conn, report_id, spec)


def update_report(
    conn: sqlite3.Connection, report_id: str, name: str, spec: ReportSpec, now: str
) -> None:
    changed = conn.execute(
        "UPDATE reports SET name = ?, configuration_json = ?, revision = revision + 1, "
        "updated_at = ? WHERE report_id = ?",
        (name, _json(spec.settings()), now, report_id),
    ).rowcount
    if changed != 1:
        raise ReportNotFoundError(f"No report {report_id!r} in this project")
    conn.execute("DELETE FROM report_blocks WHERE report_id = ?", (report_id,))
    _insert_blocks(conn, report_id, spec)


def _insert_blocks(conn: sqlite3.Connection, report_id: str, spec: ReportSpec) -> None:
    for position, block in enumerate(spec.blocks):
        link = block.analysis
        conn.execute(
            "INSERT INTO report_blocks (block_id, report_id, position, kind, analysis_id, "
            "analysis_revision, result_id, graph_id, figure_id, properties_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                block.block_id,
                report_id,
                position,
                str(block.kind),
                link.analysis_id if link else None,
                link.revision if link else None,
                link.result_id if link else None,
                block.graph_id,
                block.figure_id,
                _json(block.properties()),
            ),
        )


def _blocks(conn: sqlite3.Connection, report_id: str) -> list[ReportBlock]:
    rows = conn.execute(
        "SELECT block_id, kind, analysis_id, analysis_revision, result_id, graph_id, figure_id, "
        "properties_json FROM report_blocks WHERE report_id = ? ORDER BY position",
        (report_id,),
    )
    return [
        ReportBlock(
            block_id=r[0],
            kind=BlockKind(r[1]),
            analysis=None if r[2] is None else AnalysisReference(r[2], r[3], r[4]),
            graph_id=r[5],
            figure_id=r[6],
            **ReportBlock.from_properties(json.loads(r[7])),
        )
        for r in rows
    ]


_SQL = "SELECT report_id, name, configuration_json, revision, created_at, updated_at FROM reports "


def _report(conn: sqlite3.Connection, row: sqlite3.Row) -> ReportInfo:
    spec = ReportSpec.from_settings(json.loads(row[2]), _blocks(conn, row[0]))
    return ReportInfo(row[0], row[1], spec, row[3], row[4], row[5])


def load_report(conn: sqlite3.Connection, report_id: str) -> ReportInfo:
    row = conn.execute(_SQL + "WHERE report_id = ?", (report_id,)).fetchone()
    if row is None:
        raise ReportNotFoundError(f"No report {report_id!r} in this project")
    return _report(conn, row)


def list_reports(conn: sqlite3.Connection) -> list[ReportInfo]:
    return [_report(conn, r) for r in conn.execute(_SQL + "ORDER BY created_at, name").fetchall()]


def insert_export(conn: sqlite3.Connection, project: str, record: ReportExport) -> None:
    conn.execute(
        "INSERT INTO report_exports (export_id, project_id, report_id, source_revision, format, "
        "relative_path, sha256, size_bytes, page_count, width_mm, height_mm, renderer_json, "
        "metadata_json, created_at) VALUES (?, ?, ?, ?, 'pdf', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record.export_id,
            project,
            record.report_id,
            record.source_revision,
            record.relative_path,
            record.sha256,
            record.size_bytes,
            record.page_count,
            record.width_mm,
            record.height_mm,
            _json(record.renderer),
            _json(record.metadata),
            record.created_at,
        ),
    )


def list_exports(conn: sqlite3.Connection) -> list[ReportExport]:
    rows = conn.execute(
        "SELECT export_id, report_id, source_revision, relative_path, sha256, size_bytes, "
        "page_count, width_mm, height_mm, renderer_json, metadata_json, created_at "
        "FROM report_exports ORDER BY created_at, relative_path"
    )
    return [ReportExport(*r[:9], json.loads(r[9]), json.loads(r[10]), r[11]) for r in rows]

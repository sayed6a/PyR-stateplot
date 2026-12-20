-- Migration 009: reports made of linked blocks, and their exports (M8, ADR-027).
--   * reports: the title, authors and page size of one report, with a save counter.
--   * report_blocks: the blocks in order. A methods, results or tables block names the exact
--     stored result it shows; a graph or figure block names that graph or figure. The links
--     are foreign keys, so a block cannot point at something that does not exist.
--   * report_exports: one immutable row per exported file.
-- Only new tables: nothing that an earlier version wrote is changed.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

CREATE TABLE reports (
    report_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL CHECK (name <> ''),
    configuration_json TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    UNIQUE (project_id, name)
);

CREATE TABLE report_blocks (
    block_id TEXT PRIMARY KEY,
    report_id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 0),
    kind TEXT NOT NULL CHECK (kind <> ''),
    analysis_id TEXT,
    analysis_revision INTEGER,
    result_id TEXT,
    graph_id TEXT,
    figure_id TEXT,
    properties_json TEXT NOT NULL,
    FOREIGN KEY (report_id) REFERENCES reports(report_id),
    FOREIGN KEY (analysis_id, analysis_revision) REFERENCES analysis_revisions(analysis_id, revision),
    FOREIGN KEY (result_id) REFERENCES analysis_results(result_id),
    FOREIGN KEY (graph_id) REFERENCES graphs(graph_id),
    FOREIGN KEY (figure_id) REFERENCES figures(figure_id),
    UNIQUE (report_id, position),
    CHECK ((analysis_id IS NULL) = (analysis_revision IS NULL) AND (analysis_id IS NULL) = (result_id IS NULL))
);

CREATE TABLE report_exports (
    export_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    report_id TEXT NOT NULL,
    source_revision INTEGER NOT NULL CHECK (source_revision >= 1),
    format TEXT NOT NULL CHECK (format <> ''),
    relative_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    page_count INTEGER NOT NULL CHECK (page_count >= 1),
    width_mm REAL NOT NULL CHECK (width_mm > 0),
    height_mm REAL NOT NULL CHECK (height_mm > 0),
    renderer_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (report_id) REFERENCES reports(report_id)
);

CREATE INDEX idx_report_blocks_graph ON report_blocks(graph_id);
CREATE INDEX idx_report_blocks_figure ON report_blocks(figure_id);
CREATE INDEX idx_report_exports_report ON report_exports(report_id);

-- A block has exactly the link that its kind needs, and a result must be the result of the
-- analysis revision that the block names.
CREATE TRIGGER report_blocks_link_insert BEFORE INSERT ON report_blocks
FOR EACH ROW WHEN (NEW.kind IN ('methods', 'results', 'tables')) != (NEW.result_id IS NOT NULL) OR (NEW.kind = 'graph') != (NEW.graph_id IS NOT NULL) OR (NEW.kind = 'figure') != (NEW.figure_id IS NOT NULL) BEGIN SELECT RAISE(ABORT, 'a report block must be linked to its source'); END;

CREATE TRIGGER report_blocks_result_insert BEFORE INSERT ON report_blocks
FOR EACH ROW WHEN NEW.result_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM analysis_results WHERE result_id = NEW.result_id AND analysis_id = NEW.analysis_id AND analysis_revision = NEW.analysis_revision) BEGIN SELECT RAISE(ABORT, 'the result does not belong to this analysis revision'); END;

-- Saving a report writes its blocks again, so a stored block is never changed in place.
CREATE TRIGGER report_blocks_no_update BEFORE UPDATE ON report_blocks
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'report blocks are replaced, not changed'); END;

CREATE TRIGGER report_exports_no_update BEFORE UPDATE ON report_exports
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'export records are immutable'); END;

CREATE TRIGGER report_exports_no_delete BEFORE DELETE ON report_exports
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'export records cannot be deleted'); END;

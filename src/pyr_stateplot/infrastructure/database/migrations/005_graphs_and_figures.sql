-- Migration 005: graphs, figures, image assets and exports (P5, ADR-010).
--   * graphs gains a name, a save counter, an update time, the renderer used and result_id:
--     the exact stored result its annotations come from (audit A-10).
--   * figure_objects gains graph_id and asset_id foreign keys, so a panel cannot point at
--     a graph or image that does not exist (audit A-5). source_reference stays, unused by
--     the database rules.
--   * image_assets: images copied unchanged into the project, immutable.
--   * graphic_exports: one immutable row per exported file.
-- Trigger bodies are written on one line because the migration runner rejects
-- transaction-control keywords at the start of a line.

ALTER TABLE graphs ADD COLUMN name TEXT NOT NULL DEFAULT '';
ALTER TABLE graphs ADD COLUMN revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1);
ALTER TABLE graphs ADD COLUMN updated_at TEXT;
ALTER TABLE graphs ADD COLUMN renderer_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE graphs ADD COLUMN result_id TEXT REFERENCES analysis_results(result_id);

ALTER TABLE figures ADD COLUMN revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1);
ALTER TABLE figures ADD COLUMN updated_at TEXT;

CREATE TABLE image_assets (
    asset_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    relative_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    media_type TEXT NOT NULL,
    width_px INTEGER NOT NULL CHECK (width_px > 0),
    height_px INTEGER NOT NULL CHECK (height_px > 0),
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id)
);

ALTER TABLE figure_objects ADD COLUMN graph_id TEXT REFERENCES graphs(graph_id);
ALTER TABLE figure_objects ADD COLUMN asset_id TEXT REFERENCES image_assets(asset_id);

CREATE TABLE graphic_exports (
    export_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    graph_id TEXT,
    figure_id TEXT,
    source_revision INTEGER NOT NULL CHECK (source_revision >= 1),
    format TEXT NOT NULL CHECK (format IN ('pdf', 'png', 'svg', 'tiff')),
    relative_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    width_mm REAL NOT NULL CHECK (width_mm > 0),
    height_mm REAL NOT NULL CHECK (height_mm > 0),
    dpi INTEGER CHECK (dpi IS NULL OR dpi > 0),
    renderer_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id),
    FOREIGN KEY (graph_id) REFERENCES graphs(graph_id),
    FOREIGN KEY (figure_id) REFERENCES figures(figure_id),
    CHECK ((graph_id IS NULL) != (figure_id IS NULL))
);

CREATE UNIQUE INDEX idx_graphs_name ON graphs(project_id, name) WHERE name != '';
CREATE UNIQUE INDEX idx_figures_name ON figures(project_id, name);
CREATE INDEX idx_figure_objects_figure ON figure_objects(figure_id);
CREATE INDEX idx_figure_objects_graph ON figure_objects(graph_id);

-- A graph's result must be the result of the analysis revision it names, calculated from
-- the dataset version it draws.
CREATE TRIGGER graphs_result_insert BEFORE INSERT ON graphs
FOR EACH ROW WHEN NEW.result_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM analysis_results r JOIN analysis_revisions v ON v.analysis_id = r.analysis_id AND v.revision = r.analysis_revision WHERE r.result_id = NEW.result_id AND r.analysis_id = NEW.analysis_id AND r.analysis_revision = NEW.analysis_revision AND v.dataset_version_id = NEW.dataset_version_id) BEGIN SELECT RAISE(ABORT, 'the result does not belong to this analysis revision and dataset version'); END;

CREATE TRIGGER graphs_result_update BEFORE UPDATE ON graphs
FOR EACH ROW WHEN NEW.result_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM analysis_results r JOIN analysis_revisions v ON v.analysis_id = r.analysis_id AND v.revision = r.analysis_revision WHERE r.result_id = NEW.result_id AND r.analysis_id = NEW.analysis_id AND r.analysis_revision = NEW.analysis_revision AND v.dataset_version_id = NEW.dataset_version_id) BEGIN SELECT RAISE(ABORT, 'the result does not belong to this analysis revision and dataset version'); END;

CREATE TRIGGER figure_objects_link_insert BEFORE INSERT ON figure_objects
FOR EACH ROW WHEN (NEW.object_type = 'graph') != (NEW.graph_id IS NOT NULL) OR (NEW.object_type = 'image') != (NEW.asset_id IS NOT NULL) BEGIN SELECT RAISE(ABORT, 'a figure object must be linked to its graph or image'); END;

CREATE TRIGGER figure_objects_link_update BEFORE UPDATE ON figure_objects
FOR EACH ROW WHEN (NEW.object_type = 'graph') != (NEW.graph_id IS NOT NULL) OR (NEW.object_type = 'image') != (NEW.asset_id IS NOT NULL) BEGIN SELECT RAISE(ABORT, 'a figure object must be linked to its graph or image'); END;

CREATE TRIGGER image_assets_no_update BEFORE UPDATE ON image_assets
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'image assets are immutable'); END;

CREATE TRIGGER graphic_exports_no_update BEFORE UPDATE ON graphic_exports
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'export records are immutable'); END;

CREATE TRIGGER graphic_exports_no_delete BEFORE DELETE ON graphic_exports
FOR EACH ROW BEGIN SELECT RAISE(ABORT, 'export records cannot be deleted'); END;

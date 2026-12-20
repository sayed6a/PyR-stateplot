"""Figure use cases: arrange stored graphs, images and text on a page, and export it (P5)."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pyr_stateplot.application.graph_service import PREVIEW_DPI, GraphService, ResolvedGraph
from pyr_stateplot.application.graphics_support import export_files, raise_for_errors
from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.figure import (
    FigureInfo,
    FigureObject,
    ObjectType,
    PageSpec,
    drawing_notes,
    figure_version,
    two_panel_layout,
    validate_figure,
)
from pyr_stateplot.domain.graphics import (
    MM_PER_INCH,
    ExportFormat,
    ExportRecord,
    GraphicIssue,
    ImageAsset,
    graphic_error,
    graphic_warning,
)
from pyr_stateplot.shared.ids import new_id

IMAGE_PRINT_DPI = 300


@dataclass(frozen=True)
class ResolvedFigure:
    items: tuple[RenderItem, ...]
    issues: tuple[GraphicIssue, ...]
    graphs: dict[str, ResolvedGraph]  # by graph identifier
    names: dict[str, str]
    images: dict[str, ImageAsset]
    legend: str
    notes: tuple[str, ...] = ()


class FigureService:
    def __init__(self, graphs: GraphService) -> None:
        self._graphs = graphs

    # ------------------------------------------------------------------- create
    def create_two_panel(
        self,
        session: ProjectSession,
        name: str,
        graph_a: str,
        graph_b: str,
        *,
        title: str = "",
        page: PageSpec | None = None,
    ) -> FigureInfo:
        page = page or PageSpec()
        return self.save(
            session, name, page, two_panel_layout(page, graph_a, graph_b, title, new_id)
        )

    def import_image(self, session: ProjectSession, source: Path) -> ImageAsset:
        store = self._graphs.store(session)
        return store.import_image(source, self._graphs.renderer.image_size(Path(source)))

    # -------------------------------------------------------------------- store
    def save(
        self,
        session: ProjectSession,
        name: str,
        page: PageSpec,
        objects: Sequence[FigureObject],
        figure_id: str | None = None,
    ) -> FigureInfo:
        """Save the layout. Objects outside the page are allowed while editing."""
        objects = tuple(objects)
        raise_for_errors("figure cannot be saved", validate_figure(page, objects))
        store = self._graphs.store(session)
        for o in objects:  # a clear message instead of a database constraint error
            if o.graph_id:
                store.get_graph(o.graph_id)
            elif o.asset_id:
                store.get_image(o.asset_id)
        return store.save_figure(name, page, objects, figure_id)

    def get(self, session: ProjectSession, figure_id: str) -> FigureInfo:
        return self._graphs.store(session).get_figure(figure_id)

    def list(self, session: ProjectSession) -> list[FigureInfo]:
        return self._graphs.store(session).list_figures()

    # ------------------------------------------------------------------ resolve
    def _item(
        self,
        session: ProjectSession,
        o: FigureObject,
        graphs: dict[str, ResolvedGraph],
    ) -> RenderItem:
        place = (o.x_mm, o.y_mm, o.width_mm, o.height_mm, o.z_index)
        if o.graph_id is not None:
            if o.graph_id not in graphs:
                info = self._graphs.get(session, o.graph_id)
                graphs[o.graph_id] = self._graphs.resolve(session, info.spec)
            return RenderItem(*place, drawing=graphs[o.graph_id].result.drawing)
        if o.asset_id is not None:
            return RenderItem(*place, image=self._graphs.store(session).image_path(o.asset_id))
        if o.is_shape:
            return RenderItem(*place, shape=o)
        return RenderItem(*place, text=o.text, font_size_pt=o.font_size_pt, bold=o.bold)

    def object_preview(
        self, session: ProjectSession, o: FigureObject, *, dpi: int = PREVIEW_DPI
    ) -> bytes:
        """One object alone, drawn at its size on the page with ``bleed_mm`` around it."""
        graphs: dict[str, ResolvedGraph] = {}
        item = self._item(session, o, graphs)
        for resolved in graphs.values():
            raise_for_errors("graph cannot be drawn", resolved.result.issues)
        bleed = o.bleed_mm
        alone = dataclasses.replace(item, x_mm=bleed, y_mm=bleed, z_index=0)
        size = (o.width_mm + 2 * bleed, o.height_mm + 2 * bleed)
        return self._graphs.renderer.png([alone], *size, dpi=dpi, transparent=True)

    def resolve(
        self, session: ProjectSession, page: PageSpec, objects: Sequence[FigureObject]
    ) -> ResolvedFigure:
        store = self._graphs.store(session)
        issues = validate_figure(page, tuple(objects))
        graphs: dict[str, ResolvedGraph] = {}
        images: dict[str, ImageAsset] = {}
        names: dict[str, str] = {}
        items = []
        for o in objects:
            try:
                items.append(self._item(session, o, graphs))
                if o.asset_id is not None:
                    asset = images[o.asset_id] = store.get_image(o.asset_id)
                    # The image keeps its shape inside its frame, so the tighter side rules.
                    dpi = MM_PER_INCH * max(
                        asset.width_px / o.width_mm, asset.height_px / o.height_mm
                    )
                    if dpi < IMAGE_PRINT_DPI:
                        issues.append(
                            graphic_warning(
                                "low_resolution",
                                f"The image {asset.name} prints at {dpi:.0f} dpi; journals "
                                f"usually ask for {IMAGE_PRINT_DPI}",
                                "Make it smaller or use a larger image.",
                            )
                        )
            except ProjectError as exc:
                issues.append(graphic_error(exc.code, str(exc), exc.user_action))
        for graph_id, resolved in graphs.items():
            names[graph_id] = store.get_graph(graph_id).name
            issues += [
                dataclasses.replace(i, message=f"{names[graph_id]}: {i.message}")
                for i in resolved.result.issues
            ]
        legend = self._legend(objects, graphs)
        notes = [f"{names[g]}: {n}" for g, r in graphs.items() for n in r.result.notes]
        notes += drawing_notes(objects)
        return ResolvedFigure(
            tuple(items), tuple(issues), graphs, names, images, legend, tuple(notes)
        )

    @staticmethod
    def _legend(objects: Sequence[FigureObject], graphs: dict[str, ResolvedGraph]) -> str:
        """Each panel's legend, led by the nearest panel label at or above its corner."""
        labels = [o for o in objects if o.object_type is ObjectType.PANEL_LABEL]
        parts = []
        panels = [o for o in objects if o.graph_id in graphs]
        for o in sorted(panels, key=lambda o: (round(o.y_mm), o.x_mm)):
            near = min(
                labels,
                key=lambda a: (a.x_mm - o.x_mm) ** 2 + (a.y_mm - o.y_mm) ** 2,
                default=None,
            )
            lead = f"({near.text}) " if near is not None else ""
            parts.append(lead + graphs[o.graph_id].legend)  # type: ignore[index]
        return " ".join(parts)

    # ------------------------------------------------------------------- export
    def preview(
        self, session: ProjectSession, figure: FigureInfo, *, dpi: int = PREVIEW_DPI
    ) -> bytes:
        resolved = self.resolve(session, figure.page, figure.objects)
        raise_for_errors("figure cannot be drawn", resolved.issues)
        page = figure.page
        return self._graphs.renderer.png(resolved.items, page.width_mm, page.height_mm, dpi=dpi)

    def export(
        self,
        session: ProjectSession,
        figure_id: str,
        formats: Sequence[ExportFormat],
        *,
        dpi: int = 300,
        acknowledge_warnings: bool = False,
    ) -> list[ExportRecord]:
        """Export the saved figure. Unsaved changes are never exported."""
        store = self._graphs.store(session)
        info = store.get_figure(figure_id)
        resolved = self.resolve(session, info.page, info.objects)
        rasterised = sorted(a.name for a in resolved.images.values())
        metadata = {
            "page": info.page.to_dict(figure_version(info.objects)),
            "objects": [
                {**dataclasses.asdict(o), "object_type": str(o.object_type)} for o in info.objects
            ],
            "graphs": {
                graph_id: {"name": resolved.names[graph_id], **self._graphs.lineage(graph)}
                for graph_id, graph in resolved.graphs.items()
            },
            "images": {i: dataclasses.asdict(a) for i, a in resolved.images.items()},
            # Images stay pixels even inside PDF and SVG files.
            "raster_content_in_vector_files": rasterised,
            "legend": resolved.legend,
            "notes": list(resolved.notes),
        }
        return export_files(
            store,
            self._graphs.renderer,
            resolved.items,
            kind="figure",
            object_id=figure_id,
            name=info.name,
            revision=info.revision,
            width_mm=info.page.width_mm,
            height_mm=info.page.height_mm,
            formats=formats,
            dpi=dpi,
            issues=resolved.issues,
            acknowledge_warnings=acknowledge_warnings,
            metadata=metadata,
        )

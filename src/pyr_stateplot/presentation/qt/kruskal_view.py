"""Kruskal–Wallis run dialog (M5 slice 3, ADR-022): one method, its comparisons stated."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QFormLayout

from pyr_stateplot.application.analysis_service import AnalysisPlan
from pyr_stateplot.domain.kruskal_wallis import (
    EFFECT_DESCRIPTION,
    METHOD_DESCRIPTION,
    POSTHOC_DESCRIPTION,
)
from pyr_stateplot.presentation.qt.analysis_view import AnalysisDialog
from pyr_stateplot.presentation.texts import tr


class KruskalWallisDialog(AnalysisDialog):
    TITLE = tr("Kruskal–Wallis test")
    ALPHA_LABEL = tr("Alpha (recorded; no intervals are computed)")

    def _add_choices(self, form: QFormLayout) -> None:
        """There is one method and one comparison procedure: nothing to choose."""

    def _show_method(self) -> None:
        self.method.setText(
            tr(
                "{method_description}.<br>{posthoc_description}.<br>"
                "Effect size: {effect_description}.",
                method_description=METHOD_DESCRIPTION,
                posthoc_description=POSTHOC_DESCRIPTION,
                effect_description=EFFECT_DESCRIPTION,
            )
        )

    def _planner(self, alpha: float) -> Callable[[], AnalysisPlan]:
        return lambda: self._service.plan_kruskal_wallis(
            self._session, self._experiment_id, self._version_id, alpha=alpha
        )

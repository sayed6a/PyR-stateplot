"""Guided choice of a method (M5 slice 5, ADR-024).

Shows what the documented rules say for the stored design and the user's answers. It runs
nothing: the chosen method opens in its ordinary dialog, where everything can be changed.
"""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.domain.analysis import AnalysisMethod, PostHocMethod, VarianceModel
from pyr_stateplot.domain.experiment import DESIGN_TYPE_LABELS
from pyr_stateplot.domain.guidance import (
    AIM_LABELS,
    FEATURE_LABELS,
    OUTCOME_LABELS,
    Advice,
    Aim,
    Answers,
    DesignFacts,
    Feature,
    Method,
    OutcomeKind,
    Suggestion,
    advise,
)
from pyr_stateplot.presentation.qt.analysis_view import AnalysisDialog
from pyr_stateplot.presentation.qt.comparison_view import ComparisonDialog
from pyr_stateplot.presentation.qt.plain_text import plain_label, rich_label
from pyr_stateplot.presentation.qt.variables_view import CorrelationDialog
from pyr_stateplot.presentation.texts import tr

ROLE = Qt.ItemDataRole.UserRole
NOT_ANSWERED = tr("Choose…")
BASIS = tr(
    "This advice follows from the design and your answers only. It does not look at the "
    "measured values: choosing a test after testing its assumptions on the same data distorts "
    "the error rate. Decide before you look at any result."
)
COMPARISON_METHODS = {
    Method.WELCH_T: AnalysisMethod.WELCH_T,
    Method.STUDENT_T: AnalysisMethod.STUDENT_T,
    Method.MANN_WHITNEY: AnalysisMethod.MANN_WHITNEY,
    Method.PAIRED_T: AnalysisMethod.PAIRED_T,
    Method.WILCOXON: AnalysisMethod.WILCOXON_SIGNED_RANK,
}
ONE_WAY_TESTS = {
    Method.WELCH_ANOVA: (VarianceModel.WELCH, PostHocMethod.GAMES_HOWELL),
    Method.CLASSICAL_ANOVA: (VarianceModel.EQUAL, PostHocMethod.TUKEY_HSD),
    Method.DUNNETT: (VarianceModel.EQUAL, PostHocMethod.DUNNETT),
}
CORRELATIONS = {Method.PEARSON: AnalysisMethod.PEARSON, Method.SPEARMAN: AnalysisMethod.SPEARMAN}


def preselect(dialog: AnalysisDialog, method: Method) -> None:
    """Select the advised method in its ordinary dialog; every choice stays editable."""
    if isinstance(dialog, ComparisonDialog):
        box, wanted = dialog.method_choice, str(COMPARISON_METHODS[method])
        index = box.findData(wanted)
    elif isinstance(dialog, CorrelationDialog):
        box = dialog.method_choice
        index = box.findData(str(CORRELATIONS[method]))
    elif method in ONE_WAY_TESTS:
        box = dialog.variance_model
        test = tuple(str(part) for part in ONE_WAY_TESTS[method])
        index = next(i for i in range(box.count()) if tuple(box.itemData(i)) == test)
    else:
        return  # one method, nothing to select
    if index < 0:
        raise ValueError(tr("{method} is not offered for this design", method=method))
    box.setCurrentIndex(index)


class GuidanceDialog(QDialog):
    def __init__(self, facts: DesignFacts, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Choose a method"))
        self.resize(780, 680)
        self.facts = facts
        self.advice: Advice | None = None
        self.chosen: Method | None = None

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.design = plain_label(self._design_text())
        self.design.setWordWrap(True)
        self.aim = QComboBox()
        for aim, label in AIM_LABELS.items():
            self.aim.addItem(label, str(aim))
        start = Aim.COMPARE if facts.grouped else Aim.ASSOCIATION
        self.aim.setCurrentIndex(self.aim.findData(str(start)))
        self.outcome = QComboBox()
        self.outcome.addItem(NOT_ANSWERED, None)
        for kind, label in OUTCOME_LABELS.items():
            self.outcome.addItem(label, str(kind))
        if facts.declared_outcome is not None:
            self.outcome.setCurrentIndex(self.outcome.findData(str(facts.declared_outcome)))
            self.outcome.setToolTip(
                tr("Filled in from the measurement level declared in the dataset")
            )
        form.addRow(tr("Design"), self.design)
        form.addRow(tr("What do you want to do?"), self.aim)
        form.addRow(tr("What is the outcome?"), self.outcome)
        layout.addLayout(form)
        layout.addWidget(QLabel(tr("Tick anything that is true of your experiment:")))
        self.features: dict[Feature, QCheckBox] = {}
        for feature, label in FEATURE_LABELS.items():
            box = QCheckBox(label)
            box.toggled.connect(lambda _on: self.refresh())
            self.features[feature] = box
            layout.addWidget(box)
        self.verdict = rich_label()
        self.verdict.setWordWrap(True)
        layout.addWidget(self.verdict)
        self.methods = QListWidget()
        self.methods.setAccessibleName(tr("Methods that can answer the question"))
        self.methods.setMaximumHeight(110)
        self.methods.currentItemChanged.connect(lambda _new, _old: self._show_method())
        self.methods.itemDoubleClicked.connect(lambda _item: self.open_chosen())
        layout.addWidget(self.methods)
        self.details = rich_label()
        self.details.setWordWrap(True)
        self.details.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.details)
        scroll.setAccessibleName(tr("About the method"))
        layout.addWidget(scroll, 1)
        buttons = QDialogButtonBox()
        self.open_button = QPushButton(tr("Open this method…"))
        self.open_button.clicked.connect(self.open_chosen)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.reject)
        buttons.addButton(self.open_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(close, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)
        self.aim.currentIndexChanged.connect(lambda _i: self.refresh())
        self.outcome.currentIndexChanged.connect(lambda _i: self.refresh())
        self.refresh()

    def _design_text(self) -> str:
        facts = self.facts
        text = f"{facts.name}: {DESIGN_TYPE_LABELS[facts.design_type]}"
        if facts.levels:
            kind = tr("conditions") if facts.unit_kind == "pair" else tr("levels")
            text += f", {facts.levels} {kind}"
        counted = tr("matched pairs") if facts.unit_kind == "pair" else tr("independent units")
        return f"{text} · {facts.independent_units} {counted} · {facts.outcome}"

    def answers(self) -> Answers:
        kind = self.outcome.currentData()
        return Answers(
            Aim(self.aim.currentData()),
            None if kind is None else OutcomeKind(kind),
            frozenset(f for f, box in self.features.items() if box.isChecked()),
        )

    def refresh(self) -> None:
        self.advice = advice = advise(self.facts, self.answers())
        esc = html.escape
        if advice.recommended is not None:
            verdict = tr("<b>Recommended: {label}.</b> ", label=esc(advice.recommended.info.label))
        else:
            verdict = tr("<b>No method is recommended.</b> ")
        verdict += esc(advice.reason)
        if advice.next_step:
            verdict += f"<br>{esc(advice.next_step)}"
        self.verdict.setText(verdict)
        self.methods.blockSignals(True)
        self.methods.clear()
        for suggestion in advice.suggestions:
            mark = tr("Recommended") if suggestion.recommended else tr("Alternative")
            item = QListWidgetItem(f"{mark}: {suggestion.info.label}")
            item.setData(ROLE, str(suggestion.method))
            self.methods.addItem(item)
        if advice.recommended is not None:  # an alternative is only ever the user's own choice
            self.methods.setCurrentRow(0)
        self.methods.blockSignals(False)
        self._show_method()

    def selected(self) -> Suggestion | None:
        item = self.methods.currentItem()
        if item is None or self.advice is None:
            return None
        wanted = Method(item.data(ROLE))
        return next(s for s in self.advice.suggestions if s.method is wanted)

    def _show_method(self) -> None:
        assert self.advice is not None
        esc = html.escape
        suggestion = self.selected()
        parts = []
        if suggestion is not None:
            info = suggestion.info
            parts.append(f"<b>{esc(info.label)}</b>")
            if not suggestion.recommended:
                parts.append(esc(suggestion.reason))
            parts.append(tr("<b>Limits.</b> {limits}", limits=esc(info.limits)))
            if info.sources:
                parts.append(tr("<b>Sources.</b> {sources}", sources=esc(", ".join(info.sources))))
            else:
                parts.append(tr("<b>Sources.</b> No source is catalogued for this advice yet."))
        elif self.advice.suggestions:
            parts.append(tr("Select an alternative to read when it would suit."))
        if self.advice.cautions:
            items = "".join(f"<li>{esc(c)}</li>" for c in self.advice.cautions)
            parts.append(tr("<b>Check first</b><ul>{items}</ul>", items=items))
        parts.append(
            tr(
                "<i>{basis}</i><br>Rule {rule_id}, rule set version {rules_version}.",
                basis=esc(BASIS),
                rule_id=self.advice.rule_id,
                rules_version=self.advice.rules_version,
            )
        )
        self.details.setText("<p>" + "</p><p>".join(parts) + "</p>")
        self.open_button.setEnabled(suggestion is not None)

    def open_chosen(self) -> None:
        suggestion = self.selected()
        if suggestion is None:
            return
        self.chosen = suggestion.method
        self.accept()

"""Typed tomogram Context; no text parsing or independent scientific inference."""
from tomography_session_browser.ui.widgets.link_button import link_button
from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from dataclasses import replace

from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from tomography_session_browser.presentation.tomogram_context import ContextValue, TomogramContext, not_recorded_line, recorded_tiles
from tomography_session_browser.presentation.design_tokens import CONTEXT_LABEL_COLUMN_WIDTH, CONTROL_HEIGHT, SPACE_S
from tomography_session_browser.ui.context.fields import ContextScroll, copy_button, evidence_row, file_row, section, text_label, value_row
from tomography_session_browser.ui.dashboard.common import pill
from tomography_session_browser.ui.widgets.metadata_callout import MetadataCallout


class TomogramDetails(ContextScroll):
    parent_requested = Signal(str)
    #: (row key, 'confirm' or 'unlink') from the alignment warning card's link.
    alignment_requested = Signal(str, str)

    def __init__(self, parent: QWidget, warning_tone: Callable[[str], str]) -> None:
        super().__init__(parent, warning_tone)
        self.model: TomogramContext | None = None
        self.setObjectName('tomogramContext')

    def set_model(self, model: TomogramContext) -> None:
        if self.model == model:
            return
        self.clear()
        self.model = model
        self.setAccessibleName(f'Tomogram Context: {model.name} · {model.version}')
        identity = QWidget(self.body)
        row = QHBoxLayout(identity)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE_S)
        row.addWidget(text_label(model.version, identity, 'metaKey'), 1)
        self.copy_details = copy_button(model.to_text(), identity, label='Copy details')
        self.copy_details.setObjectName('copyTomogramContext')
        self.copy_details.setMinimumHeight(CONTROL_HEIGHT)  # a 28 px target (polish batch 6)
        row.addWidget(self.copy_details)
        self.layout_.addWidget(identity)
        self.layout_.addWidget(section('From tilt series', self.body))
        self.parent_button = link_button(parent=self.body)
        self.parent_button.setText(model.parent.label)
        self.parent_button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.parent_button.setMinimumWidth(0)
        # Its text starts on the pane's left edge, under the heading (polish batch 8, A1);
        # the row keeps a standard 28 px target.
        self.parent_button.setProperty('onTextLine', 'leading')
        self.parent_button.setMinimumHeight(CONTROL_HEIGHT)
        # A tool button centres its text in the style's margins; no wider than the
        # text, its 8 px right padding and 1 px borders, the text starts on the edge.
        self.parent_button.ensurePolished()
        self.parent_button.setMaximumWidth(self.parent_button.fontMetrics().horizontalAdvance(model.parent.label) + SPACE_S + 2)
        self.parent_button.setEnabled(model.parent.target_key is not None)
        self.parent_button.setToolTip(model.parent.label + '\n' + model.parent.explanation)
        self.parent_button.setAccessibleDescription(model.parent.explanation)
        self.parent_button.clicked.connect(lambda: self.parent_requested.emit(model.row_key))
        # Left-aligned like the rows under it, not centred in the column (D9 V3.3).
        self.layout_.addWidget(self.parent_button, alignment=Qt.AlignmentFlag.AlignLeft)
        if model.parent.target_key is None or model.parent.project_stack:
            self.layout_.addWidget(text_label(model.parent.explanation, self.body))
        self.layout_.addWidget(section('Recorded values', self.body))
        # Key and value rows for what is there; the rest named once, on one muted line (B4, D6).
        for tile in recorded_tiles(model.tiles):
            for value in tile.values:
                key = tile.label if len(tile.values) == 1 else f'{tile.label} · {value.label}'
                self.layout_.addWidget(self.recorded_row(replace(value, label=key), value))
        self.not_recorded: QLabel | None = None
        if missing := not_recorded_line(model.tiles):
            self.not_recorded = text_label(missing, self.body, 'metaValueDetail')
            self.layout_.addWidget(self.not_recorded)
        self.layout_.addWidget(section('Volume', self.body))
        for value in model.volume:
            self.layout_.addWidget(value_row(value, self.body))
        self.layout_.addWidget(section('Files', self.body))
        for file in model.files:
            self.layout_.addWidget(file_row(file, self.body))
        found = self.fold('How each value was found')
        if model.provenance:
            found.layout_.addWidget(text_label(model.provenance, found.body))
        found.layout_.addWidget(text_label(model.alignment, found.body))
        for value in (*[value for tile in model.tiles for value in tile.values], *model.other_values):
            found.layout_.addWidget(evidence_row(value, found.body))
        header = self.fold('Header geometry')
        for value in model.header:
            header.layout_.addWidget(evidence_row(value, header.body))
        if not model.header:
            header.layout_.addWidget(text_label('Absent: no reconstruction selected.', header.body))
        self.warnings(model.warnings)
        if (action := model.alignment_action) is not None:
            self.add_alignment_action(action, model.row_key)
        self.layout_.addStretch(1)
        self.verticalScrollBar().setValue(0)

    def recorded_row(self, shown: ContextValue, value: ContextValue) -> QWidget:
        """``value`` under the key ``shown.label``; a "By name" mark sits under the value."""

        row = value_row(shown, self.body)
        number = row.findChild(QLabel, 'metaValue')
        number.setAccessibleName(value.label + ': ' + value.display)
        if value.tag:
            tag = pill(value.tag, '')
            tag.setParent(row)
            tag.setToolTip(value.qualifier)
            line = QHBoxLayout()
            line.setContentsMargins(CONTEXT_LABEL_COLUMN_WIDTH + SPACE_S, 0, 0, 0)
            line.addWidget(tag, 0, Qt.AlignmentFlag.AlignLeft)
            row.layout().addLayout(line)
        return row

    def add_alignment_action(self, action, row_key: str) -> None:
        cards = [card for card in self.body.findChildren(MetadataCallout) if card.warning == action.card]
        if len(cards) != 1:
            return
        self.alignment_button = link_button(parent=cards[0])
        self.alignment_button.setText(action.label)
        self.alignment_button.setToolTip(action.card)
        self.alignment_button.clicked.connect(lambda: self.alignment_requested.emit(row_key, action.kind))
        cards[0].add_action(self.alignment_button)

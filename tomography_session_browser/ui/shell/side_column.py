"""One panel shell travels between the right dock and the existing drawer.

Context is the permanent lower panel. A viewer may lend the upper position its
Image settings widget; the viewer retains ownership when that widget is removed.
While Image settings is open it takes the column, and Context folds to one line
with "Show" (polish batch 8, A11); closing Image settings opens Context again.
The shell owns no dock, drawer, settings or focus state.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from tomography_session_browser.presentation.design_tokens import CONTROL_HEIGHT, SPACE_S
from tomography_session_browser.ui.widgets.elided_label import ElidedLabel
from tomography_session_browser.ui.widgets.link_button import link_button

#: Qt's largest widget size: no maximum.
_NO_MAXIMUM = 16777215
#: The folded line: a 28 px control with 8 px above and below.
FOLD_HEIGHT = CONTROL_HEIGHT + 2 * SPACE_S


class ContextFold(QWidget):
    """Context folded to one line under Image settings: the heading, the item and "Show"."""

    show_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("contextFold")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(FOLD_HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE_S, 0, SPACE_S, 0)
        row.setSpacing(SPACE_S)
        heading = QLabel("CONTEXT", self)
        heading.setObjectName("panelHeader")
        row.addWidget(heading)
        self.title = ElidedLabel("", mode=Qt.TextElideMode.ElideRight, parent=self)
        self.title.setObjectName("metaPlain")
        row.addWidget(self.title, 1)
        self.show_button = link_button("Show", self, tooltip="Show Context under Image settings")
        self.show_button.setAccessibleName("Show Context")
        self.show_button.setProperty("onTextLine", "true")
        self.show_button.setMinimumHeight(CONTROL_HEIGHT)
        self.show_button.clicked.connect(self.show_requested)
        row.addWidget(self.show_button)


class SideColumn(QSplitter):
    image_dismissed = Signal()

    def __init__(self, context: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Vertical, parent)
        self.setObjectName("sideColumn")
        self.setChildrenCollapsible(False)
        #: The Context panel itself.
        self.panel = context
        #: Context's place in the column: the panel, or the folded line. The
        #: chrome shows and hides this; the column chooses which of the two it holds.
        self.context = QWidget(self)
        self.context.setObjectName("contextSlot")
        slot = QVBoxLayout(self.context)
        slot.setContentsMargins(0, 0, 0, 0)
        slot.setSpacing(0)
        slot.addWidget(context)
        self.fold = ContextFold(self.context)
        self.fold.hide()
        self.fold.show_requested.connect(lambda: self.set_folded(False))
        slot.addWidget(self.fold)
        self.folded = False
        self.image_settings: QWidget | None = None
        self.addWidget(self.context)

    def set_context_title(self, title: str) -> None:
        """The item Context describes, named on the folded line."""

        self.fold.title.setText(title)

    def set_folded(self, folded: bool) -> None:
        """Context as one line (Image settings takes the column), or the whole panel."""

        folded = folded and self.image_settings is not None
        self.folded = folded
        self.panel.setVisible(not folded)
        self.fold.setVisible(folded)
        self.context.setMaximumHeight(FOLD_HEIGHT if folded else _NO_MAXIMUM)
        # The folded line cannot be dragged: no handle above it, only its own top line
        # (``QSplitter#sideColumn[folded="true"]``, which outranks the shared 5 px handle).
        if self.property("folded") != folded:
            self.setProperty("folded", folded)
            self.style().unpolish(self)
            self.style().polish(self)
            # -1 gives the handle back its style's width.
            self.setHandleWidth(0 if folded else -1)
        if self.image_settings is not None:
            self.setStretchFactor(1, 0 if folded else 1)
            total = max(sum(self.sizes()), 2 * FOLD_HEIGHT)
            # Folded: everything but the line; shown: half each, as before.
            self.setSizes([total - FOLD_HEIGHT, FOLD_HEIGHT] if folded else [total // 2, total - total // 2])

    def set_image_settings(self, panel: QWidget | None) -> QWidget | None:
        """Mount a viewer's panel and return the detached, hidden previous panel.

        Detachment never destroys the panel or its editing state. The caller
        must retain/reparent the returned widget before releasing its viewer.
        Hidden panels leave the full height to their visible sibling.
        """
        previous = self.image_settings
        if previous is panel:
            return None
        if panel is self.panel or panel is self.context:
            raise ValueError("Context cannot also be Image settings")
        if previous is not None:
            previous.hide()
            previous.setParent(None)
        self.image_settings = panel
        if panel is not None:
            self.insertWidget(0, panel)
            panel.show()
            self.setStretchFactor(0, 1)
        self.set_folded(panel is not None)
        return previous

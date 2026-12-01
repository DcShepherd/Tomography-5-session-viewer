"""A passive frame that holds a panel moved out of its dock (D9 V4.1).

The Context drawer (``PanelDrawer``) and the stacked Context under a short
list both hold the very same panel widget, so everything that fills the panel
works unchanged. This holder only holds, releases and places it: no app-wide
event filter, no Escape handling, no open or closed state for a button to
show. The drawer adds those for itself.
"""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget


class PanelHolder(QFrame):
    """``hold`` puts the panel in the frame, ``release`` gives it back and
    ``place`` sets the frame's rectangle in its parent."""

    def __init__(self, parent: QWidget, *, object_name: str, margins: tuple[int, int, int, int] = (0, 0, 0, 0),
                 hidden: bool = True) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setFrameShape(QFrame.Shape.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*margins)
        layout.setSpacing(0)
        self._panel: QWidget | None = None
        self._rect = QRect()
        if hidden:
            # A subclass with its own hide handling hides itself once ready.
            self.hide()

    @property
    def panel(self) -> QWidget | None:
        return self._panel

    @property
    def rect_in_parent(self) -> QRect:
        """The rectangle given to ``place`` last."""

        return QRect(self._rect)

    def hold(self, panel: QWidget) -> None:
        self._panel = panel
        self.layout().addWidget(panel)
        panel.show()

    def release(self) -> QWidget | None:
        panel, self._panel = self._panel, None
        if panel is not None:
            self.layout().removeWidget(panel)
        return panel

    def place(self, rect: QRect) -> None:
        self._rect = QRect(rect)
        self.setGeometry(self._rect)

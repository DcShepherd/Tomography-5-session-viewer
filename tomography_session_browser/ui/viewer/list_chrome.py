"""The chrome every review list shares (list column D1, L1b).

One heading row, one column inset and one filter-row height, so the heading,
the segments, the filter and the first row start at the same offsets from the
top of the list column in every tab. Each list builds its own heading from
this factory: it keeps its title, its accessible description and its toggle.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLayout, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from tomography_session_browser.presentation.help_content import InteractionKind, LocalBinding
from tomography_session_browser.presentation.design_tokens import LIST_HEADING_TOP, SPACE_S

#: Left and right inset of every list column's content.
LIST_COLUMN_INSET = SPACE_S


def mount_in_slot(slot: QWidget, panel: QWidget) -> None:
    """Put a tab's list ``panel`` in its ``slot``, which it was built in."""

    layout = slot.layout()
    if layout is None:
        layout = QVBoxLayout(slot)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
    layout.addWidget(panel)


@dataclass(frozen=True)
class ListBand:
    """Where the window's header rows sit, from the top of the work area.

    The list's heading row ends where the tab bar starts, with its title on
    the centre line of the scope line's first line; the band row under it is
    the tab bar's height, so the status segments stand level with the tabs.
    """

    #: The centre of the scope line's first line.
    title_centre: int
    #: The top of the tab bar.
    top: int
    #: The tab bar's height.
    height: int


class ListHeading(QWidget):
    """A list's heading row: its title and, at the end, its "Hide list" toggle.

    The toggle keeps its room while hidden, so the row has one height whether
    or not the list offers it; a list that never offers it has the same row.
    Inside the work area the row runs from the column's top to the tab bar
    (``set_band``), its title level with the scope line.
    """

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("listHeading")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(LIST_COLUMN_INSET, LIST_HEADING_TOP, LIST_COLUMN_INSET, SPACE_S)
        layout.setSpacing(SPACE_S)
        self.title = QLabel(text, self)
        self.title.setObjectName("viewerPanelHeader")
        layout.addWidget(self.title)
        layout.addStretch(1)
        self.toggle = QToolButton(self)
        self.toggle.setObjectName("viewerListToggle")
        self.toggle.setText("Hide list")
        policy = self.toggle.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.toggle.setSizePolicy(policy)
        self.toggle.setVisible(False)
        layout.addWidget(self.toggle)

    def set_band(self, band: ListBand) -> None:
        """Run from the column's top to the tab bar, the title centred on ``band.title_centre``."""

        self.setFixedHeight(band.top)
        # The content box is [0, 2 × centre], so its middle is the centre line.
        self.layout().setContentsMargins(LIST_COLUMN_INSET, 0, LIST_COLUMN_INSET,
                                         max(0, band.top - 2 * band.title_centre))


class ListBandRow(QWidget):
    """The row level with the tab bar, holding a list's status segments.

    It is the tab bar's height and takes the tabs' resting fill across the
    whole column, so the segments read as part of the tab strip. While its
    segments are hidden it keeps its height: the filter box stays under the
    strip in every tab.
    """

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("listBand")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(LIST_COLUMN_INSET, 0, LIST_COLUMN_INSET, 0)
        layout.setSpacing(0)

    def set_content(self, widget: QWidget) -> None:
        """Hold ``widget`` (the segments), centred on the row's height."""

        self.layout().addWidget(widget, 1, Qt.AlignmentFlag.AlignVCenter)

    def set_band(self, band: ListBand) -> None:
        self.setFixedHeight(band.height)


def inset_list_column(layout: QLayout) -> None:
    """The one column inset: ``LIST_COLUMN_INSET`` at the sides, none at the top or bottom."""

    layout.setContentsMargins(LIST_COLUMN_INSET, 0, LIST_COLUMN_INSET, 0)


def level_filter_row(*companions: QWidget) -> None:
    """Controls beside a filter box take the box's height (Q8).

    Vertically ignored, a companion (the Tomograms sort) adds nothing to the
    row's height, so every filter row is as tall as the box alone.
    """

    for widget in companions:
        widget.setSizePolicy(widget.sizePolicy().horizontalPolicy(), QSizePolicy.Policy.Ignored)


class ListPanel(QWidget):
    """A list column's panel: an Escape its rows do not use goes to ``on_escape``.

    The page closed its Overlays panel on an Escape from the list because key
    events went up through the page. The list keeps that with no page above
    it (list column D1): ``on_escape`` answers whether it used the key.
    """

    def __init__(self, parent: QWidget | None, *, on_escape: Callable[[], bool]) -> None:
        super().__init__(parent)
        self.setObjectName("viewerListPanel")
        self.on_escape = on_escape

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt signature
        if event.key() == Qt.Key.Key_Escape and self.on_escape():
            event.accept()
            return
        super().keyPressEvent(event)


# Contextual keys handled by this module; consumed by the shared Help sheet.
LOCAL_KEYS = (
    LocalBinding('viewer.list_chrome.list-esc', 'Image list', InteractionKind.KEYBOARD, ('Esc',),
                 'Close Overlays from the list and return focus to its button'),
)

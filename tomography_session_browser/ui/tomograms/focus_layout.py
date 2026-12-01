"""Move the existing title/selector between two slots, without another model."""
from typing import Protocol

from PySide6.QtWidgets import QSizePolicy
from tomography_session_browser.presentation.formatting import sentences
from tomography_session_browser.ui.motion.section_reveal import settle_layouts
from tomography_session_browser.ui.shortcut_text import with_key
from tomography_session_browser.ui.tomograms.commands import KEYS, focus_tooltip

FOCUS_WIDE = 960


class WorkAreaGeometry(Protocol):
    """What Focus needs of the work area the shell puts the tab in (P10)."""

    def width(self) -> int: ...

    def refresh(self) -> None: ...


class FocusLayout:
    def __init__(self, tab):
        self.tab = tab
        #: Handed by the shell; None for a tab made without a work area.
        self.work_area: WorkAreaGeometry | None = None

    def commit(self, enabled: bool) -> None:
        tab = self.tab
        tab.playback.stop()
        self.refresh()
        tab.focus_requested.emit(enabled)
        settle_layouts(tab, tab.window())
        if self.work_area is not None:
            self.work_area.refresh()  # Lay the work area out now, as the commit needs.
        tab.refresh_adaptive()
        tab.canvas_layout.activate()
        frame = tab.stage_frame.layout()
        frame.activate()  # Toolbar width decides which cursor row is visible.
        # Resolve the row move before recording the destination rectangle.
        frame.invalidate()
        frame.activate()
        for splitter in (tab.stage.vertical, tab.stage.horizontal, tab.stage.top):
            splitter.refresh()
        tab.request_render()

    def refresh(self) -> None:
        tab = self.tab
        focus = tab.focus_button.isChecked()
        # Measured on the whole work area, which keeps its width when the
        # list column shows or hides, so the rule cannot flicker (D1).
        width = tab.width() if self.work_area is None else self.work_area.width()
        compact = width < (FOCUS_WIDE if focus else 760)
        destination = tab.version_row if focus else tab.title_row
        for index, widget in enumerate((tab.review_list.compact, tab.title)):
            other = tab.title_row if focus else tab.version_row
            other.removeWidget(widget)
            if destination.indexOf(widget) < 0:
                destination.insertWidget(index, widget, 1)
        tab.title_band.setVisible(not focus)
        tab.tags.column.sync(compact, destination)
        tab.review_list.compact.setVisible(compact)
        tab.review_list.compact.setMaximumWidth(460 if focus else 16777215)
        tab.title.setVisible(not compact)
        tab.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        tab.versions.setVisible(compact)
        tab.versions.segments.setVisible(not compact)
        tip = (with_key(sentences("Leave Focus", "No room for the list: use the tomogram selector" if compact else ""),
                        KEYS["tomograms.focus"], "Esc") if focus else focus_tooltip())
        tab.focus_button.setToolTip(tip)
        tab.focus_button.setAccessibleDescription(tip)
        for pane in tab.stage.panes.values():
            pane.hide_tag = focus
            pane.update()

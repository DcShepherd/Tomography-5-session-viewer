"""Frame scrubber for the image viewer."""
from __future__ import annotations
from collections.abc import Callable
from pathlib import Path
from typing import Any
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QLabel, QWidget
from tomography_session_browser.parsers.mrc_parser import is_mrc_stack_path
from tomography_session_browser.services.frame_count import display_frame_count
from tomography_session_browser.presentation.frame_axis import FrameAxis, FrameView, frame_axis
from tomography_session_browser.ui.viewer.frame_ruler import FRAME_KEYS, FrameBand, FrameRuler
import logging
LOGGER = logging.getLogger("tomography_session_browser.ui.image_viewer")
#: The frame keys' text on the Keyboard Help page. A held key repeats (P3, T19).
FRAME_STEP_TEXT = {-1: "Previous frame (hold to repeat)", 1: "Next frame (hold to repeat)"}
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from tomography_session_browser.ui.viewer.mrc_loading import PreviewLoader
    from tomography_session_browser.ui.viewer.tab_selection import TabSelection
    from tomography_session_browser.ui.viewer.viewer_tab import ViewerTab


class FrameScrubber:
    """The frame slider of one ViewerTab: which frame of ``selection``'s item
    the ``loader`` shows, and the band under the canvas that says so."""

    def __init__(
        self,
        view: ViewerTab,
        *,
        loader: PreviewLoader,
        selection: TabSelection,
        on_frame_changed: Callable[[Any, int | None, int], None] | None = None,
        show_tilt_controls: bool = False,
    ) -> None:
        self.view = view
        self.loader = loader
        self.selection = selection
        self.on_frame_changed = on_frame_changed
        self.show_tilt_controls = show_tilt_controls
        #: Under the image of a tilt series; no other tab has one.
        self.band: FrameBand | None = None
        #: The axis last built, with its item and count: building one can read a file.
        self.built: tuple[Any, FrameAxis] | None = None
        #: What the last ``on_frame_changed`` said: the item, its displayed frame, the count and what is displayed.
        self.published: tuple[int, int | None, int, str] | None = None

    def create_widgets(self, show_tilt_controls: bool) -> None:
        self.view.frame_label = QLabel("", self.view)
        self.view.frame_label.setObjectName("frameLabel")
        self.view.slice_slider = FrameRuler(self.view)
        self.view.slice_slider.setEnabled(False)
        self.view.frame_label.setVisible(False)
        self.view.slice_slider.setVisible(False)
        self.view.slice_slider.valueChanged.connect(self.slider_changed)

    def create_band(self, stage: QWidget, parent: QWidget) -> FrameBand:
        self.band = FrameBand(self.view.slice_slider, self.view.frame_label, self.view.status, stage, parent)
        self.view.frame_label.setVisible(True)
        return self.band

    def install_frame_shortcuts(self, regions: tuple[QWidget, ...]) -> None:
        """Left and Right step the frame from anywhere in ``regions`` (the page and its list).

        One action added to each region is one shortcut, never an ambiguous
        pair: the list keeps these keys wherever it lives (list column D1).
        """

        for key, step in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            action = QAction(FRAME_STEP_TEXT[step], self.view)
            action.setProperty("helpBindingId", f"tilt.frame.{step}")
            action.setShortcut(QKeySequence(key))
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.triggered.connect(lambda _checked=False, step=step: self.step_frame(step))
            for region in regions:
                region.addAction(action)
        # Page keys belong to the slider and the image alone. A shortcut on the
        # whole tab would take them from the list, which pages with them.
        for widget, name in ((self.view.slice_slider, "slider"), (self.view.viewer, "image")):
            for key, step in ((Qt.Key.Key_PageDown, -1), (Qt.Key.Key_PageUp, 1)):
                shortcut = QShortcut(QKeySequence(key), widget)
                shortcut.setProperty("helpBindingId", f"tilt.frame.{name}.{step}")
                shortcut.setWhatsThis(FRAME_STEP_TEXT[step])
                shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
                shortcut.activated.connect(lambda step=step: self.step_frame(step))

    def step_frame(self, step: int) -> None:
        if self.view.slice_slider.isHidden() or not self.view.slice_slider.isEnabled():
            return
        next_value = max(self.view.slice_slider.minimum(), min(self.view.slice_slider.maximum(), self.view.slice_slider.value() + step))
        if next_value != self.view.slice_slider.value():
            self.view.slice_slider.setValue(next_value)

    def select_frame(self, frame_index: int) -> None:
        """Select a zero-based frame in the currently loaded stack, if any."""

        if self.loader.current_path is None:
            return
        frame_count = self.loader.known_frame_count_for_path(self.loader.current_path)
        if frame_count <= 0:
            return
        self.loader.jump(max(0, min(int(frame_index), frame_count - 1)))

    def slider_changed(self, value: int) -> None:
        self.loader.step(value)

    def leave_tab(self) -> None:
        """Drop a scrub that was not sent; a frame that was sent may still finish."""
        self.loader.drop_unsent()

    def set_stack(self, slice_count: int, *, readable: bool) -> None:
        """How many frames the stack holds, and whether the slider can select them."""
        offered = self.show_tilt_controls and readable and slice_count > 1
        slider = self.view.slice_slider
        slider.setVisible(offered)
        with QSignalBlocker(slider):
            slider.setEnabled(offered)
            slider.setMaximum(max(0, slice_count - 1))
        slider.set_axis(self.axis_of(self.selection.current_value, slice_count))

    def set_wanted(self, slice_index: int) -> None:
        """Put the handle on the wanted frame. An accepted frame never moves it."""
        with QSignalBlocker(self.view.slice_slider):
            self.view.slice_slider.setValue(slice_index)

    def refresh(self) -> None:
        """Say which frame is displayed and which is loading; tell Context once for each displayed change."""
        slider = self.view.slice_slider
        slice_count = slider.maximum() + 1
        if self.band is not None:
            view = self.frame_view(slice_count)
            self.band.show_view(view)
            slider.setAccessibleDescription(
                f"Requested frame {slider.value() + 1} of {slice_count}; {view.description}. {FRAME_KEYS}.")
        state = (id(self.selection.current_value), self.displayed_frame_index(), slice_count,
                 self.displayed_text(slice_count))
        if state != self.published:
            self.published = state
            self.notify_frame_changed(slice_count)

    def axis_of(self, value: Any, count: int) -> FrameAxis:
        """The axis of ``value``'s stack, built once for each item and count."""

        if self.built is None or self.built[0] is not value or self.built[1].count != count:
            self.built = value, frame_axis(value, count)
        return self.built[1]

    def forget_publication(self) -> None:
        self.published = None
        self.built = None

    def displayed_frame_index(self) -> int | None:
        """Only an accepted stack image has a scientific frame identity."""
        loader = self.loader
        if (loader.current_path is not None and is_mrc_stack_path(loader.current_path)
                and loader.displayed_path == loader.current_path and self.view.viewer.has_image()):
            return loader.displayed_slice_index
        return None

    def frame_view(self, slice_count: int) -> FrameView:
        loader, slider = self.loader, self.view.slice_slider
        shown = self.displayed_frame_index()
        return FrameView(
            axis=self.axis_of(self.selection.current_value, slice_count),
            requested=slider.value(),
            shown=shown,
            preview=(shown is None and loader.displayed_path is not None and self.view.viewer.has_image()
                     and loader.displayed_path in (loader.current_path, loader.current_fallback)),
            loading=loader.in_flight is not None and slider.value() != shown,
            ruler=slider.isEnabled(),
        )

    def displayed_text(self, slice_count: int) -> str:
        """What is on the canvas, without what loads: the part of the sentence that Context repeats."""
        return self.frame_view(slice_count).displayed if self.show_tilt_controls else ""

    def frame_text(self, slice_count: int) -> str:
        """The full sentence. The band has the short readout, and this in its tooltip."""
        return self.frame_view(slice_count).sentence if self.show_tilt_controls else ""

    def default_frame_index(self, value: Any, path: Path, requested_index: int) -> int:
        if not self.show_tilt_controls or not is_mrc_stack_path(path):
            return requested_index
        frame_count = display_frame_count(value, path)
        if frame_count <= 0:
            return requested_index
        frame_index = self.axis_of(value, frame_count).default_frame
        LOGGER.debug("Tilt default frame path=%s frame=%s", path, frame_index)
        return frame_index

    def notify_frame_changed(self, slice_count: int) -> None:
        if (
            self.on_frame_changed is None
            or self.selection.current_value is None
            or not self.show_tilt_controls
        ):
            return
        self.on_frame_changed(self.selection.current_value, self.displayed_frame_index(), slice_count)


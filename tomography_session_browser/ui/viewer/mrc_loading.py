"""Mrc loading for the image viewer."""
from __future__ import annotations
from collections.abc import Callable
from pathlib import Path
import itertools
import math
from dataclasses import dataclass, replace
from typing import Any, Literal
from PySide6.QtCore import QObject, QTimer, Signal
from tomography_session_browser.domain.identity import entity_key_text
from tomography_session_browser.parsers.mrc_parser import is_mrc_stack_path
from tomography_session_browser.services.frame_count import display_frame_count
from tomography_session_browser.services.preview_sources import PreviewSources
from tomography_session_browser.presentation.empty_states import missing_preview_state
from tomography_session_browser.presentation.viewer_items import missing_image_state
import logging
LOGGER = logging.getLogger("tomography_session_browser.ui.image_viewer")
from tomography_session_browser.ui.viewer.constants import FIRST_ZOOM_PREVIEW_DIMENSION, MAX_PREVIEW_DIMENSION, MRC_JPEG_FALLBACK_GRACE_MS, PYRAMID_LEVELS
from tomography_session_browser.ui.viewer.frame_requests import FrameRequest, on_the_way
from tomography_session_browser.ui.viewer.list_rows import brief_status, warning_tooltip
from tomography_session_browser.ui.viewer.preview_cache import CachedPreview
from tomography_session_browser.ui.viewer.preview_image import source_image_size_for_item
from tomography_session_browser.ui.viewer.preview_scheduler import cached_preview, preview_scheduler
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from tomography_session_browser.ui.viewer.viewer_tab import ViewerTab


@dataclass(frozen=True, slots=True)
class RasterRequest:
    request_id: int
    primary: Path | None
    slice_index: int
    path: Path
    mode: Literal["image", "delayed", "failed"]
    warnings: tuple[str, ...] = ()


class MrcLoadSignals(QObject):
    loaded = Signal(object, object)
    failed = Signal(object, object)
    raster_loaded = Signal(object, object)


def emit_if_open(signal, *args) -> None:
    try:
        signal.emit(*args)
    except RuntimeError:
        LOGGER.debug("Dropped preview result; viewer was closed")


class PreviewLoader:
    """Loads the image one ViewerTab shows for its item: a raster, or an MRC
    frame decoded off the GUI thread, with a JPEG fallback while it decodes.

    Built before the tab's other parts, which it reaches through
    ``view.parts``. The tab's own slots receive the worker results
    (``mrc_signals``) and pass them here.

    Two requests say which stack frame is shown next. ``wanted`` is what the
    handle asks for. ``in_flight`` is what the scheduler decodes now: one runs,
    and the latest wanted frame waits for it. A step (key, drag, wheel) lets a
    decode that is on the way finish, so images appear while a key is held. A
    jump (a new row, ``select_frame``, a restored frame, zoom detail) replaces it.
    """

    def __init__(self, view: ViewerTab, *, frames_share_zoom: bool = False) -> None:
        self.view = view
        #: Every frame of an item shares one crop (tilt series).
        self.frames_share_zoom = frames_share_zoom
        self.sources_for: Callable[[Any], PreviewSources] = lambda _value: PreviewSources(None)
        self.prepared_sources: dict[str, PreviewSources] = {}
        self.current_path: Path | None = None
        self.current_fallback: Path | None = None
        self.displayed_path: Path | None = None
        self.displayed_slice_index: int | None = None
        #: The detail at which the displayed stack frame was decoded.
        self.displayed_max_size = 0
        self.current_mrc_max_size = MAX_PREVIEW_DIMENSION
        #: The row load: a raster result of an earlier one is dropped.
        self.request_id = 0
        self.wanted: FrameRequest | None = None
        #: The request sent last, and the scheduler's generation then (see ``in_flight``).
        self.sent: tuple[FrameRequest, int] | None = None
        self.frame_request_ids = itertools.count(1)
        #: A frame of this stack was shown since its row was loaded.
        self.frame_shown = False
        #: The stack, and the JPEG to show if no frame of it arrives in time. It belongs to the row load.
        self.pending_fallback_request: tuple[Path, Path] | None = None
        self.native_size = 0
        self.outgoing_image_stale = False
        self.mrc_signals = MrcLoadSignals()
        self.fallback_debounce = QTimer(view)
        self.fallback_debounce.setSingleShot(True)
        self.fallback_debounce.setInterval(MRC_JPEG_FALLBACK_GRACE_MS)
        self.fallback_debounce.timeout.connect(self.show_delayed_mrc_fallback)

    def set_sources(self, sources_for: Callable[[Any], PreviewSources],
                    prepared_sources: dict[str, PreviewSources] | None) -> None:
        """Where each item's preview comes from, and the sources already resolved."""

        self.sources_for = sources_for
        self.prepared_sources = prepared_sources or {}

    def forget_item(self) -> None:
        """The items were replaced: nothing is loading or shown, and a result
        still on its way belongs to an older request."""

        self.current_path = None
        self.current_fallback = None
        self.displayed_path = None
        self.displayed_slice_index = None
        self.current_mrc_max_size = MAX_PREVIEW_DIMENSION
        self.request_id += 1
        self.retire_frames()
        self.view.parts.frame_scrubber.forget_publication()

    @property
    def in_flight(self) -> FrameRequest | None:
        """The frame being decoded, or None.

        A scheduler reset drops every listener, so what was sent before it
        never arrives: waiting for it would lock the scrubber.
        """

        if self.sent is None or self.sent[1] != preview_scheduler().generation:
            return None
        return self.sent[0]

    def set_in_flight(self, request: FrameRequest | None) -> None:
        self.sent = None if request is None else (request, preview_scheduler().generation)

    def withdraw(self) -> None:
        """The frame being decoded is not wanted any more."""

        if self.sent is not None:
            self.sent = None
            preview_scheduler().cancel(self.mrc_signals)

    def retire_frames(self) -> None:
        """The row, its scope or the workspace is replaced: no frame is asked for."""

        self.withdraw()
        self.wanted = None
        self.frame_shown = False
        self.stop_grace()

    def stop_grace(self) -> None:
        self.fallback_debounce.stop()
        self.pending_fallback_request = None

    def step(self, index: int) -> None:
        """The handle moved to ``index``: show it, and the frames on the way that arrive in time."""

        self.ask(index, jump=False)

    def jump(self, index: int) -> None:
        """Show frame ``index`` of the stack next, whatever is being decoded."""

        count = self.known_frame_count_for_path(self.current_path)
        if count and not self.frame_shown:
            self.view.parts.frame_scrubber.set_stack(count, readable=count > 1)
        self.ask(index, jump=True)

    def ask(self, index: int, *, jump: bool) -> None:
        path = self.current_path
        if path is None or not is_mrc_stack_path(path):
            return
        wanted = self.want(path, max(0, min(index, self.view.slice_slider.maximum())))
        running = self.in_flight
        if self.is_displayed(wanted):
            self.withdraw()
        elif not self.install_cached(wanted):
            useful = running is not None and (
                running.key == wanted.key or (not jump and self.is_on_the_way(running, wanted)))
            if not useful:
                self.send(wanted)
        self.view.parts.frame_scrubber.refresh()

    def want(self, path: Path, index: int) -> FrameRequest:
        self.wanted = FrameRequest(next(self.frame_request_ids), path, index, self.current_mrc_max_size)
        self.view.parts.frame_scrubber.set_wanted(index)
        return self.wanted

    def is_displayed(self, request: FrameRequest) -> bool:
        return (self.frame_shown and self.displayed_max_size == request.max_size
                and self.view.parts.frame_scrubber.displayed_frame_index() == request.index)

    def is_on_the_way(self, request: FrameRequest, wanted: FrameRequest) -> bool:
        displayed = self.view.parts.frame_scrubber.displayed_frame_index() if self.frame_shown else None
        return on_the_way(request, wanted=wanted, displayed_index=displayed)

    def install_cached(self, request: FrameRequest) -> bool:
        """Show ``request`` at once if it is decoded: no worker and no blank
        canvas, and the dissolve armed for an item change still plays."""

        cached = cached_preview(request.key)
        if cached is None:
            return False
        self.outgoing_image_stale = False
        self.withdraw()
        self.set_in_flight(request)
        self.mrc_loaded(request, cached)
        return True

    def send(self, request: FrameRequest) -> None:
        """Decode ``request`` off the GUI thread; it replaces the one being decoded."""

        self.set_in_flight(request)
        if not self.view.viewer.has_image():
            # Loading is the canvas's to say, not an exception worth a footer,
            # and the page that explained a failed frame describes it no more.
            self.view.parts.list_pane.clear_empty_state_override()
            self.view.parts.list_pane.set_status_text("")
            if self.current_fallback is None:
                self.view.viewer.clear("Loading MRC preview…")
                self.view.export_image_button.setEnabled(False)
        signals = self.mrc_signals

        def receive(result: CachedPreview) -> None:
            emit_if_open(signals.failed if result.image.isNull() else signals.loaded, request, result)

        preview_scheduler().request(request.key, client=signals, receive=receive)

    def drop_unsent(self) -> None:
        """The tab is left: a wanted frame that was not sent is given up.

        The handle goes to the frame being decoded, which may still finish for
        this row. If a scheduler reset lost that one, it goes to the displayed frame.
        """

        if self.wanted is None or self.sent is None:
            return
        running = self.in_flight
        if running is None:
            self.sent = None
            index = self.view.parts.frame_scrubber.displayed_frame_index()
            if index is not None:
                self.want(self.wanted.path, index)
        elif running.key != self.wanted.key:
            self.wanted = running
            self.view.parts.frame_scrubber.set_wanted(running.index)
        self.view.parts.frame_scrubber.refresh()

    def load_detail_level(self, max_size: int) -> None:
        """Decode the current frame again, ``max_size`` pixels across: a zoom wants more detail."""

        self.current_mrc_max_size = max_size
        self.jump(self.view.slice_slider.value())

    def discard_outgoing_image(self) -> None:
        """Blank the canvas while a decode is awaited for another item.

        Decoding is asynchronous. Never label the outgoing item's pixels as the
        newly selected scientific item. A preview already in the cache is
        installed at once and never reaches here, so it keeps the dissolve.
        """
        if not self.outgoing_image_stale:
            return
        self.outgoing_image_stale = False
        self.view.viewer.clear("Loading preview…")
        self.displayed_path = None
        self.displayed_slice_index = None
        self.view.parts.canvas_controls.update_image_badge()
        self.view.parts.canvas_controls.update_scale_bar()

    def load_value(self, value: Any, slice_index: int, *, restore_frame: bool = False) -> None:
        self.retire_frames()
        preview_scheduler().cancel((self.mrc_signals, "raster"))
        self.request_id += 1
        self.native_size = 0
        sources = self.source_for_value(value)
        path = sources.primary
        self.outgoing_image_stale = (path is not None and value is not self.view.parts.tab_selection.current_value
                                     and path != self.current_path)
        # Empty-state overrides such as ``missing_preview`` describe the row
        # that is being left.  Clear the realised panel as well as the model
        # before starting the next preview; MRC loading is asynchronous, so
        # waiting for its completion otherwise leaves the old panel stacked
        # over the canvas while the new section loads.
        self.view.parts.list_pane.clear_empty_state_override()
        if self.frames_share_zoom:
            # Another tilt series opens fitted, and the zoom on the one being
            # left is dropped: coming back to it shows it fitted too.
            self.view.viewer.begin_view_group(id(value))
        if value is not self.view.parts.tab_selection.current_value:
            # Another item: dissolve into its image when it arrives (F5.4).
            # Frame changes of the same item go through ``_load_path`` and
            # stay a crisp cut.
            self.view.viewer.crossfade_next_image()
            # A jump still waiting to land belonged to the previous item; a
            # jump to this one asks again once it is selected (F5.7).
            self.view.viewer.arrive_at_marker(None)
        self.view.parts.tab_selection.show_item(value)
        self.view.viewer.clear_exposure_highlights(redraw=False)
        self.view.parts.collection_filter.update(value)
        self.view.parts.viewer_header.update_header(value)
        self.view.parts.tab_selection.publish(value)
        self.view.parts.tab_selection.sync_exposure_chooser()
        if path is None:
            self.current_path = None
            self.current_fallback = None
            self.displayed_path = None
            self.displayed_slice_index = None
            self.view.viewer.clear("Preview unavailable")
            self.view.parts.canvas_controls.update_image_badge()
            # The page says it; the line under the canvas would only say it again.
            self.view.parts.list_pane.set_status_text("")
            self.view.parts.frame_scrubber.set_stack(1, readable=False)
            self.view.parts.frame_scrubber.refresh()
            self.view.parts.list_pane.show_empty_state(
                missing_image_state(value)
                or missing_preview_state(
                    name=str(getattr(value, "name", None) or getattr(value, "id", "this item")),
                    metadata_available=True,
                )
            )
            return
        self.current_path = path
        self.current_fallback = sources.fallback
        self.current_mrc_max_size = self.initial_mrc_preview_size(path)
        if not restore_frame:
            slice_index = self.view.parts.frame_scrubber.default_frame_index(value, path, slice_index)
        self.load_path(path, sources.fallback, slice_index)

    def source_for_value(self, value: Any) -> PreviewSources:
        prepared = self.prepared_sources.get(entity_key_text(value))
        return prepared if prepared is not None else self.sources_for(value)

    def load_path(self, path: Path, fallback: Path | None, slice_index: int) -> None:
        if is_mrc_stack_path(path):
            self.load_mrc_path(path, fallback, slice_index)
            return
        self.request_id += 1
        self.request_raster(path, mode="image")
        self.view.parts.frame_scrubber.refresh()

    def request_raster(self, path: Path, *, mode: Literal["image", "delayed", "failed"], warnings: list[str] | None = None) -> None:
        request = RasterRequest(self.request_id, self.current_path, self.view.slice_slider.value(), path, mode, tuple(warnings or ()))
        cached = cached_preview((path, 0, 0))
        if cached is not None:
            self.outgoing_image_stale = False
            self.raster_loaded(request, cached)
            return
        self.discard_outgoing_image()
        signal = self.mrc_signals.raster_loaded
        preview_scheduler().request((path, 0, 0), client=(self.mrc_signals, "raster"),
            receive=lambda result: emit_if_open(signal, request, result))

    def raster_loaded(self, request: RasterRequest, preview: CachedPreview) -> None:
        request_id, primary, index = request.request_id, request.primary, request.slice_index
        path, mode = request.path, request.mode
        if request_id != self.request_id or primary != self.current_path:
            return
        if mode == "failed" and (self.in_flight is not None or (self.wanted is not None and index != self.wanted.index)):
            return  # The reviewer has gone to another frame since this one failed.
        if mode == "delayed" and self.displayed_path == primary:
            return
        warnings = list(request.warnings) + preview.warnings
        if not preview.image.isNull():
            self.view.viewer.set_image(preview.image, logical_image_key=self.logical_image_key(primary or path, index),
                                       overlay_reference_size=self.overlay_reference_size())
        else:
            self.view.viewer.clear("Preview unavailable")
            self.displayed_path = None
            self.displayed_slice_index = None
        self.view.parts.tab_selection.refresh_marker_selection()
        if not preview.image.isNull():
            self.displayed_path = path
            # A fallback is one raster image, not raw stack frame zero. History
            # must not turn its unknown frame identity into an explicit restore.
            self.displayed_slice_index = 0 if mode == "image" else None
            self.view.parts.list_pane.set_empty_state_override(None)
        elif not self.view.viewer.has_image():
            self.view.parts.list_pane.set_empty_state_override(missing_preview_state(
                name=str(
                    getattr(self.view.parts.tab_selection.current_value, "name", None)
                    or getattr(self.view.parts.tab_selection.current_value, "id", "this item")
                ),
                expected_path=str(path),
                metadata_available=True,
                warnings=tuple(warnings),
            ))
        self.view.parts.canvas_controls.update_image_badge()
        self.view.parts.canvas_controls.update_scale_bar()
        if mode == "image":
            self.view.parts.frame_scrubber.set_stack(1, readable=False)
        elif mode == "delayed":
            count = self.known_frame_count_for_path(primary) or 1
            self.view.parts.frame_scrubber.set_stack(count, readable=count > 1)
        else:
            self.offer_other_frames()
        self.view.parts.frame_scrubber.refresh()
        caption = {"image": "Image", "delayed": "Loading MRC preview · JPEG fallback", "failed": "JPEG fallback · MRC unavailable"}[mode]
        tooltip = self.view.parts.list_pane.path_status_tooltip(caption, path, warnings=warnings)
        if mode != "image":
            tooltip = f"MRC: {primary}\nFallback: {path}{warning_tooltip(warnings)}"
        self.view.parts.list_pane.set_status_text(
            self.view.parts.list_pane.compact_path_status(caption, path, warnings=warnings),
            tooltip=tooltip,
            tone="warn" if warnings or mode == "failed" else "",
            # With no image, the page that explains it already has the path and the warnings.
            brief=brief_status("MRC unavailable" if mode == "failed" else "", warnings) if self.view.viewer.has_image() else "",
        )
        self.view.parts.list_pane.refresh_empty_state_panel()

    def load_mrc_path(self, path: Path, fallback: Path | None, slice_index: int) -> None:
        """Load a row's stack and show its frame ``slice_index``; a JPEG may stand in while it decodes."""

        self.stop_grace()
        frame_count = self.known_frame_count_for_path(path)
        index = max(0, min(slice_index, frame_count - 1)) if frame_count else max(0, slice_index)
        self.view.parts.frame_scrubber.set_stack(frame_count or 1, readable=(frame_count or 0) > 1)
        wanted = self.want(path, index)
        if not self.install_cached(wanted):
            self.discard_outgoing_image()
            self.view.parts.list_pane.set_status_text("")
            if fallback is not None:
                self.pending_fallback_request = (path, fallback)
                self.fallback_debounce.start()
            self.send(wanted)
        self.view.parts.frame_scrubber.refresh()

    def show_delayed_mrc_fallback(self) -> None:
        pending = self.pending_fallback_request
        if pending is None:
            return
        path, fallback = pending
        if path != self.current_path or self.displayed_path == path:
            return
        self.request_raster(fallback, mode="delayed")

    def known_frame_count_for_path(self, path: Path | None) -> int:
        return display_frame_count(self.view.parts.tab_selection.current_value, path)

    def initial_mrc_preview_size(self, path: Path | None) -> int:
        if path is None or not is_mrc_stack_path(path):
            return MAX_PREVIEW_DIMENSION
        source_max = self.view.parts.canvas_controls.known_mrc_source_max_for_path(path)
        if source_max > 0:
            return max(1, min(FIRST_ZOOM_PREVIEW_DIMENSION, source_max))
        return FIRST_ZOOM_PREVIEW_DIMENSION

    def overlay_reference_size(self) -> tuple[int, int] | None:
        """Style both fallback and upgrades in the initial MRC preview's units."""
        path = self.current_path
        if path is None or not is_mrc_stack_path(path):
            return None
        size = source_image_size_for_item(self.view.parts.tab_selection.current_value, path)
        if size is None:
            return None
        shrink = max(1, math.ceil(max(size) / FIRST_ZOOM_PREVIEW_DIMENSION))
        return max(1, size[0] // shrink), max(1, size[1] // shrink)

    def mrc_loaded(self, request: FrameRequest, preview: CachedPreview) -> None:
        """The frame being decoded arrived. Pixels, readout and Context advance together."""

        wanted = self.wanted
        if wanted is None or request != self.in_flight:
            LOGGER.debug("Ignored stale MRC preview path=%s slice=%s request=%s",
                         request.path, request.index, request.request_id)
            return
        self.set_in_flight(None)
        if self.is_on_the_way(request, wanted):
            self.show_frame(request, preview)
        self.follow_wanted(request)
        if self.wanted is not None and self.wanted.key == request.key:
            self.prefetch_neighbors(request.path, request.index, preview.slice_count)
            self.prefetch_current_high_detail(request.path, request.index)
        self.view.parts.frame_scrubber.refresh()

    def show_frame(self, request: FrameRequest, preview: CachedPreview) -> None:
        self.native_size = preview.source_max
        self.stop_grace()
        # Set before the pixels: the zoom they keep may ask for more detail at once.
        self.frame_shown = True
        self.displayed_path = request.path
        self.displayed_slice_index = request.index
        self.displayed_max_size = request.max_size
        self.view.viewer.set_image(
            preview.image,
            logical_image_key=self.logical_image_key(request.path, request.index),
            pyramid_level=request.max_size,
            overlay_reference_size=self.overlay_reference_size(),
        )
        self.view.parts.list_pane.clear_empty_state_override()
        self.view.parts.tab_selection.refresh_marker_selection()
        self.view.parts.canvas_controls.update_image_badge()
        self.view.parts.canvas_controls.update_scale_bar()
        self.view.parts.frame_scrubber.set_stack(preview.slice_count, readable=preview.slice_count > 1)
        if self.wanted is not None:
            # The stack may hold fewer frames than its metadata said, or more than were known.
            self.wanted = replace(self.wanted, index=max(0, min(self.wanted.index, preview.slice_count - 1)))
            self.view.parts.frame_scrubber.set_wanted(self.wanted.index)
        self.view.parts.list_pane.set_status(request.path, preview.slice_count, preview.warnings, "MRC")
        LOGGER.debug("Displayed MRC preview path=%s slice=%s estimated_bytes=%s",
                     request.path, request.index, preview.estimated_bytes)

    def follow_wanted(self, finished: FrameRequest) -> None:
        """``finished`` is done with: decode the wanted frame, if it is another that nothing decodes yet."""

        wanted = self.wanted
        if wanted is not None and wanted.key != finished.key and self.in_flight is None and not self.install_cached(wanted):
            self.send(wanted)

    def offer_other_frames(self) -> None:
        """The wanted frame cannot be shown. The slider stays in a stack that has shown a frame."""

        if not self.frame_shown:
            self.view.parts.frame_scrubber.set_stack(self.view.slice_slider.maximum() + 1, readable=False)

    def mrc_failed(self, request: FrameRequest, preview: CachedPreview) -> None:
        wanted = self.wanted
        if wanted is None or request != self.in_flight:
            return
        self.set_in_flight(None)
        if request.key != wanted.key:
            # A frame on the way: nothing changes on screen.
            self.follow_wanted(request)
            self.view.parts.frame_scrubber.refresh()
            return
        path, slice_count, warnings = request.path, preview.slice_count, preview.warnings
        self.stop_grace()
        if self.current_fallback is not None:
            self.request_raster(self.current_fallback, mode="failed", warnings=warnings)
            self.view.parts.frame_scrubber.refresh()
            return
        self.view.viewer.clear("Preview unavailable")
        self.displayed_path = None
        self.displayed_slice_index = None
        self.view.export_image_button.setEnabled(False)
        self.view.parts.canvas_controls.set_image_badge_wanted(False)
        self.view.scale_bar.setVisible(False)
        self.offer_other_frames()
        self.view.parts.frame_scrubber.refresh()
        self.view.parts.list_pane.set_status_text(
            self.view.parts.list_pane.compact_path_status("MRC unavailable", path, slice_count=slice_count, warnings=warnings),
            tooltip=self.view.parts.list_pane.path_status_tooltip("MRC unavailable", path, warnings=warnings),
            tone="bad",
        )
        self.view.parts.list_pane.set_empty_state_override(missing_preview_state(
            name=str(
                getattr(self.view.parts.tab_selection.current_value, "name", None)
                or getattr(self.view.parts.tab_selection.current_value, "id", "this item")
            ),
            expected_path=str(path),
            metadata_available=True,
            warnings=tuple(warnings),
        ))
        self.view.parts.list_pane.refresh_empty_state_panel()

    def logical_image_key(self, path: Path, slice_index: int) -> tuple[str, int, int | None]:
        return (str(path), slice_index, id(self.view.parts.tab_selection.current_value) if self.view.parts.tab_selection.current_value is not None else None)

    def prefetch_neighbors(self, path: Path, slice_index: int, slice_count: int) -> None:
        if slice_count <= 1:
            return
        max_size = min(max(self.current_mrc_max_size, MAX_PREVIEW_DIMENSION), FIRST_ZOOM_PREVIEW_DIMENSION)
        source_max = self.view.parts.canvas_controls.known_mrc_source_max_for_path(path)
        if source_max > 0:
            max_size = min(max_size, source_max)
        for offset in (1, -1, 2, -2):
            neighbor = slice_index + offset
            if 0 <= neighbor < slice_count:
                self.prefetch_mrc_frame(path, neighbor, max_size)

    def prefetch_current_high_detail(self, path: Path, slice_index: int) -> None:
        if self.current_mrc_max_size >= FIRST_ZOOM_PREVIEW_DIMENSION:
            return
        target = self.next_mrc_detail_level(path, self.current_mrc_max_size)
        if target is None:
            return
        target = min(target, FIRST_ZOOM_PREVIEW_DIMENSION)
        if target <= self.current_mrc_max_size:
            return
        self.prefetch_mrc_frame(path, slice_index, target)

    def next_mrc_detail_level(self, path: Path, current_size: int) -> int | None:
        source_max = self.view.parts.canvas_controls.known_mrc_source_max_for_path(path)
        if source_max <= current_size:
            return None
        for level in PYRAMID_LEVELS:
            if level > current_size:
                return min(level, source_max)
        return source_max

    def prefetch_mrc_frame(self, path: Path, slice_index: int, max_size: int = MAX_PREVIEW_DIMENSION) -> None:
        preview_scheduler().request((path, slice_index, max_size))

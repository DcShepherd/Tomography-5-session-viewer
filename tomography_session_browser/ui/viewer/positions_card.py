"""The Atlas tab's Positions card: what each batch-position glyph means, with counts.

It sits above the scale bar and opens upwards. The rows come from the one glyph
rule (``services.atlas_lod.atlas_glyph_key``), so a count here is the number of
glyphs of that kind on the canvas. A row with no glyphs is hidden. The From
button (``set_collections``) opens the collection filter; it is hidden while
the atlas has one collection or none.

The header is a split pill (plan C2, 28 November 2026). Its left half opens and
closes the card and has the one direction arrow: up while closed, because the
card grows upwards, and down while open. Its right half is the Colour by button
(batch 4, ``ColourBy``): a disc with the mode's colours, the mode's short name
and a fixed picker mark. The Colour by menu opens above it. The counts here
never change with the mode: they are glyph counts. A notice line under the
header says, for a moment, why a mode returned to Status.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QIcon, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

from tomography_session_browser.domain.markers import BATCH_GLYPH_ROLES, ImageMarker
from tomography_session_browser.presentation.atlas_colouring import ModeSwatch
from tomography_session_browser.presentation.design_tokens import CANVAS_CHROME
from tomography_session_browser.presentation.status_meanings import ATLAS_GLYPH_LABELS
from tomography_session_browser.services.atlas_lod import ATLAS_GLYPH_KEYS, atlas_glyph_key
from tomography_session_browser.ui.icons import themed_icon
from tomography_session_browser.ui.motion.section_reveal import conceal_with_effect
from tomography_session_browser.ui.viewer.atlas_lod_items import paint_chrome_leaf_glyph, paint_legend_cluster_glyph

#: The widest mode name the Colour by button shows before it elides.
COLOUR_TEXT_MAX_PX = 100
#: The header icons and marks, in px.
MARK_PX = 14
#: The colour disc's diameter, in px; its ink ring is ``DISC_RING_PX`` wide.
DISC_PX = 12
DISC_RING_PX = 1.5


class _Glyph(QWidget):
    """One small glyph painted on the card: a glyph key, or the cluster sample."""

    def __init__(self, key: str | None, parent: QWidget) -> None:
        super().__init__(parent)
        self.key = key
        self.setFixedSize(20, 20)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt signature
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            centre = QPointF(self.width() / 2.0, self.height() / 2.0)
            if self.key is None:
                paint_legend_cluster_glyph(painter, centre)
            else:
                paint_chrome_leaf_glyph(painter, centre, self.key, diameter=12.0, halo=True)
        finally:
            painter.end()


class _Mark(QWidget):
    """A small monochrome icon, turned by ``angle`` degrees (the left half's chevron)."""

    def __init__(self, name: str, parent: QWidget, angle: float = 0.0) -> None:
        super().__init__(parent)
        self.name = name
        self.angle = angle
        # The canvas chrome is dark in both themes (``CANVAS_CHROME``).
        self._icon: QIcon = themed_icon(name, color=CANVAS_CHROME.icon, size=MARK_PX)
        self.setFixedSize(MARK_PX, MARK_PX)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_angle(self, angle: float) -> None:
        if angle != self.angle:
            self.angle = angle
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt signature
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        try:
            painter.translate(self.width() / 2.0, self.height() / 2.0)
            painter.rotate(self.angle)
            painter.translate(-self.width() / 2.0, -self.height() / 2.0)
            self._icon.paint(painter, self.rect())
        finally:
            painter.end()


class _Disc(QWidget):
    """The colour mode's key in small (``atlas_colouring.mode_swatch``)."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.swatch: ModeSwatch | None = None
        self.setFixedSize(DISC_PX + 2, DISC_PX + 2)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_swatch(self, swatch: ModeSwatch | None) -> None:
        if swatch != self.swatch:
            self.swatch = swatch
            self.update()

    def gradient(self) -> QConicalGradient:
        """The disc's fill. Qt's conical angle runs anticlockwise from 3 o'clock;
        the swatch runs clockwise from 12 o'clock, so it starts at 90 degrees and
        each fraction is reversed."""

        swatch = self.swatch
        gradient = QConicalGradient(QPointF(self.width() / 2.0, self.height() / 2.0), 90.0)
        if swatch is None:
            return gradient
        stops = swatch.stops
        for index, (at, colour) in enumerate(stops):
            if swatch.blend:
                gradient.setColorAt(1.0 - at, QColor(colour))
                continue
            end = stops[index + 1][0] if index + 1 < len(stops) else 1.0
            # A flat sector from ``at`` to ``end``: two stops a hair inside its edges.
            gradient.setColorAt(min(1.0, 1.0 - at), QColor(colour))
            gradient.setColorAt(max(0.0, 1.0 - end + 1e-4), QColor(colour))
        return gradient

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt signature
        swatch = self.swatch
        if swatch is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            radius = DISC_PX / 2.0
            disc = QRectF(self.width() / 2.0 - radius, self.height() / 2.0 - radius, 2 * radius, 2 * radius)
            painter.setPen(QPen(QColor(swatch.ring), DISC_RING_PX))
            painter.setBrush(QBrush(self.gradient()))
            painter.drawEllipse(disc)
        finally:
            painter.end()


class _Half(QPushButton):
    """One half of the header pill. Its children draw its content.

    ``text()`` holds what the half says (the Colour by mode name), so tests and
    screen readers read it; ``paintEvent`` draws only the QSS frame.
    """

    def __init__(self, object_name: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        # Tab reaches it; a click does not leave its focus border on the canvas.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        # The half fills the header's height inside its 4 px inset.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.content = QHBoxLayout(self)
        # 1 px top and bottom keeps the content inside the focus border.
        self.content.setContentsMargins(8, 1, 8, 1)
        self.content.setSpacing(6)

    def set_state(self, **flags: bool) -> None:
        """Set the QSS state properties (``open``, ``alone``); restyle when one changed."""

        changed = False
        for name, value in flags.items():
            if self.property(name) != value:
                self.setProperty(name, value)
                changed = True
        if changed:
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt signature
        return self.content.sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt signature
        return self.content.minimumSize()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt signature
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        option.icon = QIcon()
        painter = QPainter(self)
        try:
            self.style().drawControl(QStyle.ControlElement.CE_PushButton, option, painter, self)
        finally:
            painter.end()


class _Row(QWidget):
    def __init__(self, key: str | None, text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("positionsCardRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 12, 0)
        layout.setSpacing(6)
        self.glyph = _Glyph(key, self)
        self.label = QLabel(text, self)
        self.label.setObjectName("positionsCardLabel")
        self.count = QLabel("", self)
        self.count.setObjectName("positionsCardCount")
        self.count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.glyph)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.count)
        self.setFixedHeight(24)


class PositionsCard(QFrame):
    """Collapsed-by-default status card, anchored above the scale bar.

    Closed, it is as wide as its header; open (or with a notice), it is at
    least ``WIDTH``, so its rows keep their room. The width moves with the
    open and close reveal (``overlay_panel.set_atlas_legend_expanded``).
    """

    #: The open card's least width.
    WIDTH = 228
    #: The card opened (True) or closed (False).
    expanded_changed = Signal(bool)
    #: The closed card's height, its 1 px frame included.
    HEADER_HEIGHT = 34

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("positionsCard")
        self._expanded = False
        self._toggle_handler: Callable[[bool], None] | None = None
        self.counts: dict[str, int] = {key: 0 for key in ATLAS_GLYPH_KEYS}
        self._concealed = False

        layout = QVBoxLayout(self)
        # No margins: the stylesheet's 1 px border is the frame (``frameWidth``),
        # and the header and body sit inside it.
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.header = QWidget(self)
        self.header.setObjectName("positionsCardHeader")
        self.header.setFixedHeight(self.HEADER_HEIGHT - 2)
        header_layout = QHBoxLayout(self.header)
        # Inside the card's 1 px frame, so each half sits 4 px inside the card's
        # outer edge and its outer corners are the card radius minus 4 (the
        # nesting rule).
        header_layout.setContentsMargins(3, 3, 3, 3)
        header_layout.setSpacing(0)
        self.toggle_button = _Half("positionsCardToggle", self.header)
        self.toggle_button.setAccessibleName("Positions card")
        self.toggle_button.clicked.connect(self._toggle)
        self.toggle_button.content.addWidget(_Mark("batch-position", self.toggle_button))
        self.title = QLabel("Positions", self.toggle_button)
        self.title.setObjectName("positionsCardTitle")
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.toggle_button.content.addWidget(self.title)
        self.toggle_button.content.addStretch(1)
        #: Up while closed (a click grows the card upwards), down while open.
        self.arrow = _Mark("chevron-right", self.toggle_button, -90.0)
        self.toggle_button.content.addWidget(self.arrow)
        header_layout.addWidget(self.toggle_button)
        self.divider = QFrame(self.header)
        self.divider.setObjectName("positionsCardDivider")
        self.divider.setFixedSize(1, 16)
        self.divider.setVisible(False)
        header_layout.addWidget(self.divider, 0, Qt.AlignmentFlag.AlignVCenter)
        self.colour_button = _Half("positionsCardColour", self.header)
        self.colour_button.setText("Status")
        self.colour_button.setAccessibleName("Colour by")
        self.colour_disc = _Disc(self.colour_button)
        self.colour_button.content.addWidget(self.colour_disc)
        self.colour_label = QLabel("Status", self.colour_button)
        self.colour_label.setObjectName("positionsCardColourText")
        self.colour_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.colour_button.content.addWidget(self.colour_label)
        self.colour_button.content.addStretch(1)
        #: The picker mark: the menu has choices. It never turns.
        self.picker_mark = _Mark("chevrons-up-down", self.colour_button)
        self.colour_button.content.addWidget(self.picker_mark)
        self.colour_button.setVisible(False)
        header_layout.addWidget(self.colour_button)
        layout.addWidget(self.header)
        self.notice = QLabel("", self)
        self.notice.setObjectName("positionsCardNotice")
        self.notice.setWordWrap(True)
        self.notice.setContentsMargins(10, 2, 10, 4)
        self.notice.setVisible(False)
        layout.addWidget(self.notice)

        self.body = QWidget(self)
        self.body.setObjectName("positionsCardBody")
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 6)
        body_layout.setSpacing(0)
        self.rows = {key: _Row(key, ATLAS_GLYPH_LABELS[key], self.body) for key in ATLAS_GLYPH_KEYS}
        for row in self.rows.values():
            row.setVisible(False)
            body_layout.addWidget(row)
        self.rule = QFrame(self.body)
        self.rule.setObjectName("positionsCardRule")
        self.rule.setFrameShape(QFrame.Shape.HLine)
        self.rule.setFixedHeight(1)
        body_layout.addSpacing(2)
        body_layout.addWidget(self.rule)
        self.cluster_row = _Row(None, "n = members, ring = mix", self.body)
        body_layout.addWidget(self.cluster_row)
        self.from_button = QPushButton("From: all", self.body)
        self.from_button.setObjectName("positionsCardFrom")
        self.from_button.setToolTip("Select the data collections whose batch positions show")
        self.from_button.setVisible(False)
        from_row = QHBoxLayout()
        from_row.setContentsMargins(8, 4, 8, 0)
        from_row.addWidget(self.from_button)
        body_layout.addLayout(from_row)
        self.body.setVisible(False)
        layout.addWidget(self.body)
        self._sync()

    # State --------------------------------------------------------------
    @property
    def expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        """Open or close the card at once."""

        if expanded == self._expanded:
            return
        self._expanded = expanded
        self._sync()
        self.expanded_changed.emit(expanded)

    def set_toggle_handler(self, handler: Callable[[bool], None] | None) -> None:
        """Route a click through ``handler(expanded)``, which may animate it."""

        self._toggle_handler = handler

    def set_concealed(self, concealed: bool) -> None:
        """Paint nothing while a reveal shows the card's picture."""

        if concealed != self._concealed:
            self._concealed = concealed
            conceal_with_effect(self, concealed)

    def set_markers(self, markers: Sequence[ImageMarker]) -> None:
        counts = {key: 0 for key in ATLAS_GLYPH_KEYS}
        for marker in markers:
            if marker.metadata.get("atlas_lod_role") not in BATCH_GLYPH_ROLES:
                continue
            key = atlas_glyph_key(marker)
            if key in counts:
                counts[key] += 1
        if counts != self.counts:
            self.counts = counts
            self._sync()

    def set_from_text(self, text: str | None) -> None:
        """Show the From button with ``text``, or hide it with ``None``."""

        if text is not None:
            self.from_button.setText(text)
        if self.from_button.isHidden() != (text is None):
            self.from_button.setVisible(text is not None)
            self._sync()

    def set_colour_text(self, mode: str | None, short: str | None = None, swatch: ModeSwatch | None = None) -> None:
        """Name the colour mode on the Colour by half (``short`` on it, ``swatch`` in its disc), or hide it with ``None``."""

        changed = False
        if mode is not None:
            metrics = self.colour_label.fontMetrics()
            text = metrics.elidedText(short or mode, Qt.TextElideMode.ElideRight, COLOUR_TEXT_MAX_PX)
            changed = text != self.colour_button.text() or (swatch is None) != self.colour_disc.isHidden()
            self.colour_button.setText(text)
            self.colour_label.setText(text)
            self.colour_button.setToolTip(f"Colour by: {mode}. Select what the marker colours show")
            self.colour_disc.set_swatch(swatch)
            self.colour_disc.setVisible(swatch is not None)
        if self.colour_button.isHidden() != (mode is None):
            self.colour_button.setVisible(mode is not None)
            self.divider.setVisible(mode is not None)
            changed = True
        if changed:
            self._sync()

    def set_notice(self, text: str | None) -> None:
        """Show ``text`` under the header, or remove it with ``None``."""

        self.notice.setText(text or "")
        if self.notice.isHidden() != (not text):
            self.notice.setVisible(bool(text))
            self._sync()

    # Geometry -----------------------------------------------------------
    def closed_width(self) -> int:
        """The header's own width: the two halves of its pill."""

        # Measured with the stylesheet's fonts, also before the card is first shown.
        self.ensurePolished()
        return self.header.layout().sizeHint().width() + 2 * self.frameWidth()

    def open_width(self) -> int:
        return max(self.WIDTH, self.closed_width())

    def riding_width(self) -> int:
        """How far the header's last mark sits from the card's right edge.

        A width reveal moves these columns with the edge and clips the rest. The
        open card gives its extra width to the last half, so that half's mark (the
        picker mark, or the arrow when the Colour by half is hidden) and its
        rounded end ride the edge.
        """

        last = self.colour_button if not self.colour_button.isHidden() else self.toggle_button
        mark = self.picker_mark if last is self.colour_button else self.arrow
        right = self.header.layout().contentsMargins().right() + self.frameWidth()
        return right + last.content.contentsMargins().right() + mark.width()

    def notice_height(self) -> int:
        if self.notice.isHidden():
            return 0
        return self.notice.heightForWidth(self.open_width() - 2)

    def collapsed_height(self) -> int:
        return self.HEADER_HEIGHT + self.notice_height()

    def expanded_height(self) -> int:
        """The card's height when open, from the rows it shows now."""

        return self.collapsed_height() + self.body.layout().sizeHint().height()

    def picture(self) -> QPixmap:
        """The open card, its arrow showing the current state."""

        concealed = self._concealed
        self.set_concealed(False)
        opened = self._expanded
        if not opened:
            self.body.setVisible(True)
            self.setFixedSize(self.open_width(), self.expanded_height())
            self.layout().activate()
        try:
            return self.grab()
        finally:
            if not opened:
                self.body.setVisible(False)
                self.setFixedSize(self.shown_width(), self.collapsed_height())
                self.layout().activate()
            self.set_concealed(concealed)

    def shown_width(self) -> int:
        """Open or with a notice: the open width; closed: the header's."""

        return self.open_width() if self._expanded or not self.notice.isHidden() else self.closed_width()

    def _sync(self) -> None:
        any_rows = False
        for key, row in self.rows.items():
            count = self.counts[key]
            row.count.setText(str(count))
            row.setVisible(count > 0)
            any_rows = any_rows or count > 0
        self.rule.setVisible(any_rows)
        self.cluster_row.setVisible(any_rows)
        self.body.setVisible(self._expanded)
        alone = self.colour_button.isHidden()
        header_layout = self.header.layout()
        if isinstance(header_layout, QHBoxLayout):
            # The open card's extra width goes to the last half (``riding_width``).
            header_layout.setStretchFactor(self.toggle_button, 1 if alone else 0)
            header_layout.setStretchFactor(self.colour_button, 0 if alone else 1)
        # The arrow flips at once with the state (plan Q2 a): up grows, down shrinks.
        self.arrow.set_angle(90.0 if self._expanded else -90.0)
        self.toggle_button.setToolTip("Close the Positions card" if self._expanded else "Open the Positions card")
        self.toggle_button.set_state(open=self._expanded, alone=alone)
        self.colour_button.set_state(open=self._expanded)
        self.setFixedSize(self.shown_width(), self.expanded_height() if self._expanded else self.collapsed_height())

    # Input --------------------------------------------------------------
    def _toggle(self) -> None:
        if self._toggle_handler is not None:
            self._toggle_handler(not self._expanded)
        else:
            self.set_expanded(not self._expanded)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle()
            event.accept()
            return
        super().mousePressEvent(event)

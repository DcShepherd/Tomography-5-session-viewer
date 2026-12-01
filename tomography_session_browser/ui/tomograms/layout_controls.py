"""Segmented choices and the canvas toolbar, from stock Qt controls.

The toolbar is one row while it fits: layout, pivot and slice controls on the
left; zoom, help, Focus and Image on the right. Extra controls move to More.
Every control is a 24 px cell inside a bordered 28 px group, so Slices and
zoom read as matching steppers.
"""
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from PySide6.QtCore import QRectF, QSize, Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QIcon
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu,
                               QPushButton, QSizePolicy, QSpinBox, QToolButton, QWidget, QWidgetAction)

from tomography_session_browser.presentation.design_tokens import CANVAS_CHROME, SPACE_S
from tomography_session_browser.presentation.tomogram_geometry import NO_PLANE
from tomography_session_browser.ui.icons import themed_icon
from tomography_session_browser.ui.shortcut_text import key_text, with_key
from tomography_session_browser.ui.tomograms.commands import KEYS, focus_tooltip
from tomography_session_browser.ui.widgets.elided_label import ElidedLabel
from tomography_session_browser.ui.tomograms.oblique_controls import ObliqueControls
from tomography_session_browser.ui.icons import icon_size
from tomography_session_browser.presentation.design_tokens import CONTROL_HEIGHT, ICON_STANDARD

ICON_SIZE = icon_size(ICON_STANDARD)
#: The height and minimum width of one toolbar cell; its group adds 4 px.
TOOL_CELL = CONTROL_HEIGHT  # 28 px (polish batch 6)
#: The toolbar starts fully compact and only gains labels that still fit on its
#: row, so its height (and the panes under it) never changes after first layout.
COMPACTEST = 4
UNBOUNDED = 16777215
T = TypeVar("T")


@dataclass(frozen=True)
class ToolbarForm(Generic[T]):
    """One complete row: where Angles shows, the label level, and More's entries in menu order."""
    angles: str  # "sliders", "cell" or "more"
    level: int
    more: tuple[T, ...]


def toolbar_forms(angles: T, further: Sequence[T], zoom: Sequence[T]) -> tuple[ToolbarForm[T], ...]:
    """Every form of the row, the most complete first; the fitter keeps the first that fits.

    Each form keeps every control of every later form, so no control leaves the
    row as it widens. The sliders show only with every label; then the Angles
    cell. Labels return while Angles is the only control in More. Zoom ± leave
    only at the compactest level, which has no cell form, so they stay while
    Angles is in the row. ``further`` then leave in their order.
    """
    def form(where: str, level: int, hidden: Sequence[T] = ()) -> ToolbarForm[T]:
        return ToolbarForm(where, level, ((angles,) if where == "more" else ()) + tuple(hidden)
                           + (tuple(zoom) if level == COMPACTEST else ()))
    return (form("sliders", 0),
            *(form("cell", level) for level in range(COMPACTEST)),
            *(form("more", level) for level in range(COMPACTEST + 1)),
            *(form("more", COMPACTEST, further[:count]) for count in range(1, len(further) + 1)))


def reserved_width(metrics, texts: tuple[str, ...]) -> int:
    """The widest of texts with every digit drawn as the font's widest digit."""
    digit = max("0123456789", key=metrics.horizontalAdvance)
    return max(metrics.horizontalAdvance("".join(digit if c.isdigit() else c for c in text)) for text in texts)


class PlaneReadout(ElidedLabel):
    """Reserve stable caption space without forcing narrow layouts wider.

    The reserve is the widest caption the current view can show (reserve), so the
    track keeps its length while the plane changes and gains the rest of the band.
    """

    def __init__(self, parent):
        super().__init__(NO_PLANE, parent=parent, mode=Qt.TextElideMode.ElideLeft)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.reserved: tuple[str, ...] = ("Oblique XY · offset 9999 / 9999",)

    def reserve(self, texts: tuple[str, ...]) -> None:
        if texts != self.reserved:
            self.reserved = texts
            self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = self.fontMetrics()
        return QSize(reserved_width(metrics, self.reserved) + 6, metrics.height() + 2)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(24, self.sizeHint().height())


class CoordinateReadout(QLabel):
    """Request one complete line, wrapping only when the footer really needs it."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = self.fontMetrics()
        return QSize(metrics.horizontalAdvance(self.text()) + 4, metrics.height() + 2)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        metrics = self.fontMetrics()
        return QSize(max((metrics.horizontalAdvance(part) for part in self.text().split("  ")), default=0) + 4, metrics.height() + 2)

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        # Empty (no pointer yet) and one line take the same height, so the first
        # pointer move never resizes the panes and refits the image.
        return max(super().heightForWidth(width), self.sizeHint().height())


def canvas_icon(name: str):
    """Explicit raster states: quiet idle, strong hover/focus and checked."""
    icon = QIcon()
    muted = themed_icon(name, color=CANVAS_CHROME.text_muted, size=16)
    strong = themed_icon(name, color=CANVAS_CHROME.text_strong, size=16)
    for dpr in (1., 1.25, 1.5, 2., 3.):
        icon.addPixmap(muted.pixmap(ICON_SIZE, dpr), QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(strong.pixmap(ICON_SIZE, dpr), QIcon.Mode.Normal, QIcon.State.On)
        for mode in (QIcon.Mode.Active, QIcon.Mode.Selected):
            for state in (QIcon.State.Off, QIcon.State.On):
                icon.addPixmap(strong.pixmap(ICON_SIZE, dpr), mode, state)
    return icon


def canvas_accent_icon(name: str):
    """A canvas icon in the accent: a short confirmation, such as a saved snapshot."""
    return themed_icon(name, color=CANVAS_CHROME.accent, size=16)


class ZoomValue(QPushButton):
    """A stable zoom-value cell before and after the first accepted image."""

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.fontMetrics().horizontalAdvance("1000%") + 28, super().sizeHint().height())


class Versions(QComboBox):
    """Keep the typed combo API (and a narrow fallback); show the choices as segments.

    ``canvas`` segments sit in the dark canvas toolbar and may be icons; the
    others use the application's shared segmented control.
    """

    def __init__(self, parent, *, canvas: bool = False, icons: Mapping[str, str] | None = None,
                 label: Callable[[str], str] | None = None) -> None:
        super().__init__(parent)
        self.canvas, self.icons = canvas, dict(icons or {})
        self.label = label or (lambda text: text.split(" · ")[0])
        self.segments = QFrame(parent)
        self.segments.setObjectName("tomogramToolGroup" if canvas else "segmentedControl")
        self.row = QHBoxLayout(self.segments)
        margin = 1 if canvas else 0  # Canvas segments are a toolbar group of cells.
        self.row.setContentsMargins(margin, margin, margin, margin)
        self.row.setSpacing(0)
        if canvas:
            self.segments.setFixedHeight(TOOL_CELL + 4)
        self.buttons = QButtonGroup(self)
        self.currentIndexChanged.connect(self.sync)
        self.buttons.idClicked.connect(self.select_index)

    def select_index(self, index: int) -> None:
        if index == self.currentIndex():
            self.activated.emit(index)
        else:
            self.setCurrentIndex(index)

    def make_button(self, text: str) -> QAbstractButton:
        if self.canvas:
            button = QPushButton(text, self.segments)
            button.setFixedHeight(TOOL_CELL)
            button.setMinimumWidth(TOOL_CELL)
            return button
        button = QToolButton(self.segments)
        button.setObjectName("segmentButton")
        button.setText(text)
        return button

    def rebuild(self) -> None:
        for button in self.buttons.buttons():
            self.buttons.removeButton(button)
            self.row.removeWidget(button)
            button.deleteLater()
        for index in range(self.count()):
            text = self.itemText(index)
            button = self.make_button(self.label(text))
            button.setCheckable(True)
            button.setEnabled(bool(self.model().flags(self.model().index(index, 0)) & Qt.ItemFlag.ItemIsEnabled))
            button.setToolTip(self.itemData(index, Qt.ItemDataRole.ToolTipRole) or text)
            if text in self.icons:
                button.setIcon(canvas_icon(self.icons[text]))
                button.setIconSize(icon_size(ICON_STANDARD))
                button.setText("")
                button.setAccessibleName(text)
                if self.canvas:
                    button.setFixedWidth(TOOL_CELL)
            self.buttons.addButton(button, index)
            self.row.addWidget(button)
        self.sync()

    def relabel(self) -> None:
        """Follow changed item texts (counts) without rebuilding the buttons."""
        for button in self.buttons.buttons():
            index = self.buttons.id(button)
            button.setText(self.label(self.itemText(index)))
            tip = self.itemData(index, Qt.ItemDataRole.ToolTipRole)
            if tip:
                button.setToolTip(tip)

    def sync(self, *_args) -> None:
        for button in self.buttons.buttons():
            button.setChecked(self.buttons.id(button) == self.currentIndex())


def icon_button(parent: QWidget, icon: str, name: str, tip: str, *, checkable: bool = False) -> QPushButton:
    button = QPushButton(parent)
    button.setObjectName("tomogramIconButton")
    button.setIcon(canvas_icon(icon))
    button.setIconSize(icon_size(ICON_STANDARD))
    button.setAccessibleName(name)
    button.setToolTip(tip)
    button.setCheckable(checkable)
    return button


def more_button(parent: QWidget, name: str) -> QPushButton:
    """"More" with a down chevron after it, for controls that do not fit (polish batch 5, P-2)."""
    button = QPushButton("More", parent)
    button.setObjectName("tomogramIconButton")
    button.setProperty("textual", True)
    button.setProperty("menuIndicator", "none")
    button.setIcon(canvas_icon("chevron-down"))
    button.setIconSize(icon_size(ICON_STANDARD))
    # Right to left puts the chevron after the word; the menu opens under the button's right edge.
    button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    button.setAccessibleName(name)
    button.setToolTip("Show the controls that do not fit")
    return button


class ToolGroup(QFrame):
    """Related canvas controls as one bordered group of equal-height cells.

    The group stays on one line when the toolbar wraps. ``None`` among the
    widgets draws a hairline between cells.
    """

    def __init__(self, parent: QWidget, *widgets: QWidget | None) -> None:
        super().__init__(parent)
        self.setObjectName("tomogramToolGroup")
        self.setFixedHeight(TOOL_CELL + 4)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(1, 1, 1, 1)
        self.row.setSpacing(0)
        for widget in widgets:
            if widget is None:
                hair = QFrame(self)
                hair.setObjectName("tomogramToolHair")
                hair.setFixedSize(1, 14)
                self.row.addSpacing(2)
                self.row.addWidget(hair, 0, Qt.AlignmentFlag.AlignVCenter)
                self.row.addSpacing(2)
                continue
            # Cells fill the group's height: an alignment would size them to
            # their hint, and QSS min-height replaces a code-set minimum.
            widget.setFixedHeight(TOOL_CELL)
            widget.setMinimumWidth(TOOL_CELL)
            if widget.objectName() == "tomogramIconButton":
                widget.setFixedWidth(TOOL_CELL)
            self.row.addWidget(widget)

    def refresh_visibility(self, allowed: bool = True) -> None:
        """Show the group while it is allowed and a cell shows; refresh its hint for the next measure."""
        self.row.invalidate()
        self.setVisible(allowed and any(self.row.itemAt(index).widget() is not None
                            and self.row.itemAt(index).widget().objectName() != 'tomogramToolHair'
                            and not self.row.itemAt(index).widget().isHidden()
                            for index in range(self.row.count())))
        self.updateGeometry()


class IndicatorButton(QPushButton):
    """A toolbar button that can carry a small accent dot, such as Image while filters are on."""

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(text, parent)
        self.indicated = False

    def set_indicated(self, indicated: bool) -> None:
        if indicated != self.indicated:
            self.indicated = indicated
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().paintEvent(event)
        if not self.indicated:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(CANVAS_CHROME.accent))
        painter.drawEllipse(QRectF(self.width() - 9, 3, 6, 6))
        painter.end()


class CanvasToolbar(QWidget):
    """A fixed-height row, with one ordered overflow policy for its controls."""

    resized = Signal()
    #: The form that the last fit chose; None before the first fit.
    form: ToolbarForm[QWidget] | None = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.resized.emit()

    @staticmethod
    def apply_level(tab, level: int) -> None:
        for button, text, from_level in ((tab.focus_button, "Focus", 1), (tab.image_button, "Image", 2)):
            icon_only = level >= from_level
            button.setText("" if icon_only else text)
            button.setMinimumWidth(TOOL_CELL)
            button.setMaximumWidth(TOOL_CELL if icon_only else UNBOUNDED)
        tab.slices_label.setVisible(level < 3)
        tab.slices_icon.setVisible(level >= 3)
        # Last: the zoom menu, wheel and -/= keys remain without − / +.
        tab.zoom_out_button.setVisible(level < 4)
        tab.zoom_in_button.setVisible(level < 4)

    def set_more_caption(self, level: int) -> None:
        """"More" keeps its word until the Slices label gives way to its icon; then the chevron alone."""
        more = getattr(self, "more", None)
        if more is None:
            return
        compact = level >= 3
        more.setText("" if compact else "More")
        more.setProperty("textual", not compact)
        more.style().unpolish(more)
        more.style().polish(more)
        more.setMinimumWidth(TOOL_CELL)
        more.setMaximumWidth(TOOL_CELL if compact else UNBOUNDED)

    def needed_width(self) -> int:
        """One row's width from the controls' current hints (not the layout's cached ones).

        A hint is capped at the control's maximum width, as the layout caps it: the
        chevron-only "More" hints its menu indicator's room but is one cell wide.
        """
        row = self.layout()
        assert isinstance(row, QHBoxLayout)
        widths = [min(widget.sizeHint().width(), widget.maximumWidth())
                  for widget in (row.itemAt(index).widget() for index in range(row.count()))
                  if widget is not None and not widget.isHidden()]
        return sum(widths) + row.spacing() * max(0, len(widths) - 1) + 16

    def forms(self, tab) -> tuple[ToolbarForm[QWidget], ...]:
        """This layout's forms of the row (toolbar_forms); Link and Lines exist only in Ortho."""
        zoom = (tab.zoom_out_button, tab.zoom_in_button)
        absent = () if tab.state.layout == "Ortho" else (tab.link_button, tab.lines_button)
        further = [control for control, _label in self.overflow_controls
                   if control is not tab.oblique.angles and control not in zoom and control not in absent]
        return toolbar_forms(tab.oblique.angles, further, zoom)

    def apply_form(self, tab, form: ToolbarForm[QWidget]) -> None:
        """Set every control of the row from the form, and refresh each group's hint for needed_width()."""
        self.apply_level(tab, form.level)  # Labels, the Slices label or icon, and Zoom ±.
        self.set_more_caption(form.level)
        tab.oblique.angles.setVisible(form.angles == "cell")
        tab.oblique.strip.setVisible(form.angles == "sliders")
        for control, _label in self.overflow_controls:
            if control not in (tab.oblique.angles, tab.zoom_out_button, tab.zoom_in_button):
                control.setVisible(control not in form.more)
        if tab.slices_control in form.more:
            tab.slices_icon.hide()
        ortho = tab.state.layout == "Ortho"
        for group in self.groups:
            group.refresh_visibility(allowed=ortho or group is not tab.ortho_group)
        self.more.setVisible(bool(form.more))
        self.layout().invalidate()

    def compact(self, tab) -> None:
        """Show the first form of the row that fits; when none fits, the last."""
        if not hasattr(self, 'overflow_controls') or self.width() <= 0 or getattr(self, '_fitting', False):
            return
        key = (self.width(), tab.state.layout)
        if key == getattr(self, "fitted", None):
            return
        holder = QApplication.focusWidget()
        if holder is not None and not self.isAncestorOf(holder):
            holder = None
        self.fitted = key
        self._fitting = True
        try:
            forms = self.forms(tab)
            self.form = forms[-1]  # When no form fits, the last one stays.
            for form in forms:
                self.apply_form(tab, form)
                if self.needed_width() <= self.width():
                    self.form = form
                    break
            labels = dict(self.overflow_controls)
            self.hidden_controls = [(control, labels[control]) for control in self.form.more]
            if holder is not None:
                target = holder
                if not holder.isVisibleTo(self):
                    target = self.more if not self.more.isHidden() else tab.canvas
                    strip = tab.oblique.strip
                    if holder is tab.oblique.angles or strip.isAncestorOf(holder):
                        # Angles keeps focus while it changes form in the row.
                        target = {"cell": tab.oblique.angles, "sliders": strip.menu_button}.get(self.form.angles, target)
                if not target.hasFocus():
                    target.setFocus(Qt.FocusReason.OtherFocusReason)
        finally:
            self._fitting = False

    def populate_more(self) -> None:
        self.more_menu.clear()
        for control, label in self.hidden_controls:
            if isinstance(control, QSpinBox):
                menu = self.more_menu.addMenu(label)
                editor = QSpinBox(menu)
                editor.setRange(control.minimum(), control.maximum())
                editor.setSingleStep(control.singleStep())
                editor.setValue(control.value())
                editor.setKeyboardTracking(False)
                editor.setAccessibleName(control.accessibleName())
                def apply_slices(value, original=control, field=editor):
                    original.setValue(value)
                    # The canonical control normalises even input to an odd slab.
                    # Echo only its accepted value, without a two-way signal loop.
                    with QSignalBlocker(field):
                        field.setValue(original.value())
                editor.valueChanged.connect(apply_slices)
                action = QWidgetAction(menu)
                action.setDefaultWidget(editor)
                menu.addAction(action)
                continue
            assert isinstance(control, QAbstractButton)  # More holds the Slices box and buttons only.
            submenu = control.menu() if isinstance(control, QPushButton) else None
            if submenu is not None:
                submenu.setTitle(label)
                self.more_menu.addMenu(submenu)
                continue
            action = self.more_menu.addAction(label)
            action.setEnabled(control.isEnabled())
            action.setCheckable(control.isCheckable())
            action.setChecked(control.isChecked())
            action.triggered.connect(lambda _checked=False, button=control: button.click())


def build_toolbar(tab) -> CanvasToolbar:
    toolbar = CanvasToolbar(tab)
    toolbar.setObjectName("tomogramCanvasToolbar")
    toolbar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    toolbar.setFixedHeight(TOOL_CELL + 12)
    toolbar.setMinimumWidth(0)
    toolbar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    row = QHBoxLayout(toolbar)
    row.setContentsMargins(4, 4, 4, 4)
    row.setSpacing(SPACE_S)
    tab.layout_choice = Versions(toolbar, canvas=True, icons={"Single": "layout-single", "Ortho": "layout-ortho"})
    tab.layout_choice.addItems(("Single", "Ortho"))
    tab.layout_choice.setItemData(0, with_key("Show one plane", KEYS["tomograms.single-or-ortho"]), Qt.ItemDataRole.ToolTipRole)
    tab.layout_choice.setItemData(1, with_key("Show the XY, XZ and YZ planes together", KEYS["tomograms.single-or-ortho"]), Qt.ItemDataRole.ToolTipRole)
    tab.layout_choice.rebuild()
    tab.layout_choice.hide()
    tab.layout_choice.setAccessibleName("Plane layout")
    tab.layout_choice.currentTextChanged.connect(tab.change_layout)
    row.addWidget(tab.layout_choice.segments)
    tab.oblique = ObliqueControls(tab, toolbar)
    row.addWidget(ToolGroup(toolbar, tab.oblique.lock, None, tab.oblique.angles, tab.oblique.strip))
    tab.link_button = icon_button(toolbar, "link", "Link Ortho panes",
        "Keep the three planes at the same point and scale", checkable=True)
    tab.link_button.setChecked(True)
    tab.link_button.toggled.connect(tab.toggle_linked)
    tab.lines_button = icon_button(toolbar, "crosshair", "Ortho intersection lines",
        with_key("Show the intersection lines. Snapshots do not include them.", KEYS["tomograms.ortho-lines"]), checkable=True)
    tab.lines_button.setChecked(True)
    tab.lines_button.toggled.connect(tab.toggle_lines)
    # The toolbar fitter owns visibility after construction.
    tab.ortho_group = ToolGroup(toolbar, tab.link_button, tab.lines_button)
    tab.ortho_group.setVisible(tab.state.layout == "Ortho")
    row.addWidget(tab.ortho_group)
    slices_label = tab.slices_label = QLabel("Slices", toolbar)
    slices_label.setObjectName("tomogramToolbarLabel")
    tab.slices_icon = QLabel(toolbar)
    tab.slices_icon.setPixmap(canvas_icon("layers").pixmap(ICON_SIZE))
    tab.slices_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tab.slices_icon.setAccessibleName("Slices")
    tab.slices_icon.hide()
    tab.slices_control = QSpinBox(toolbar)
    tab.slices_control.setRange(1, 101)
    tab.slices_control.setSingleStep(2)
    tab.slices_control.setKeyboardTracking(False)
    tab.slices_control.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
    tab.slices_control.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tab.slices_control.setAccessibleName("Slices averaged")
    tab.slices_control.setToolTip("Show the average of this number of planes, to decrease noise")
    tab.slices_control.valueChanged.connect(tab.change_slices)
    fewer = icon_button(toolbar, "minus", "Fewer slices", "")
    fewer.clicked.connect(tab.slices_control.stepDown)
    more = icon_button(toolbar, "plus", "More slices", "")
    more.clicked.connect(tab.slices_control.stepUp)
    slices = ToolGroup(toolbar, slices_label, tab.slices_icon, fewer, tab.slices_control, more)
    tab.slices_control.setFixedWidth(32)
    slices.setToolTip(tab.slices_control.toolTip())
    row.addWidget(slices)
    row.addStretch()
    # The same − value + shape as Slices; Fit closes the group.
    zoom_out = tab.zoom_out_button = icon_button(toolbar, "minus", "Zoom out", with_key("Zoom out", KEYS["tomograms.zoom-out"]))
    zoom_out.clicked.connect(lambda: tab.zoom(1 / 1.2))
    # The value opens the presets; the navigator is a setting there, not a zoom level.
    tab.zoom_choice = ZoomValue("Zoom", toolbar)
    tab.zoom_choice.setObjectName("tomogramZoomValue")
    tab.zoom_choice.setAccessibleName("Zoom presets")
    tab.zoom_choice.setToolTip("Select the zoom")
    zoom_menu = QMenu(tab)  # A popup follows the application theme, outside the canvas chrome.
    zoom_menu.addAction(f"Fit to window\t{key_text(KEYS['tomograms.fit'])}", tab.fit)
    for zoom in (.25, .5, 1., 2., 4.):
        zoom_menu.addAction(f"{zoom:.0%}", lambda value=zoom: tab.set_zoom(value))
    zoom_menu.addSeparator()
    tab.navigator_action = zoom_menu.addAction(f"Navigator when zoomed in\t{key_text(KEYS['tomograms.navigator'])}")
    tab.navigator_action.setCheckable(True)
    tab.navigator_action.triggered.connect(tab.toggle_navigator)
    zoom_menu.aboutToShow.connect(lambda: tab.navigator_action.setChecked(tab.settings.tomogram_navigator_visible))
    tab.zoom_choice.setMenu(zoom_menu)
    zoom_in = tab.zoom_in_button = icon_button(toolbar, "plus", "Zoom in", with_key("Zoom in", KEYS["tomograms.zoom-in"]))
    zoom_in.clicked.connect(lambda: tab.zoom(1.2))
    # Fit has its own icon; Focus keeps maximize (E7).
    tab.fit_button.setParent(toolbar)
    tab.fit_button.setText("")
    tab.fit_button.setObjectName("tomogramIconButton")
    tab.fit_button.setIcon(canvas_icon("fit"))
    tab.fit_button.setIconSize(icon_size(ICON_STANDARD))
    tab.fit_button.setAccessibleName("Fit to window")
    # Fit has its own icon; Focus keeps maximize (E7).
    tab.fit_button.setParent(toolbar)
    tab.fit_button.setText("")
    tab.fit_button.setObjectName("tomogramIconButton")
    tab.fit_button.setIcon(canvas_icon("fit"))
    tab.fit_button.setIconSize(icon_size(ICON_STANDARD))
    tab.fit_button.setAccessibleName("Fit to window")
    row.addWidget(ToolGroup(toolbar, zoom_out, tab.zoom_choice, zoom_in, None, tab.fit_button))
    # Snapshot is the review's main action, so it stays on the canvas; Image keeps its settings.
    tab.snapshot_button.setParent(toolbar)
    tab.snapshot_button.setText("")
    tab.snapshot_button.setObjectName("tomogramIconButton")
    tab.snapshot_button.setIcon(canvas_icon("camera"))
    tab.snapshot_button.setIconSize(icon_size(ICON_STANDARD))
    tab.snapshot_button.setAccessibleName("Snapshot")
    row.addWidget(ToolGroup(toolbar, tab.snapshot_button))
    help_button = icon_button(toolbar, "help", "Tomogram controls and shortcuts", with_key("Show the keys and mouse controls", KEYS["tomograms.help"]))
    help_button.clicked.connect(tab.show_help)
    tab.focus_button = QPushButton("Focus", toolbar)
    tab.focus_button.setIcon(canvas_icon("maximize"))
    tab.focus_button.setIconSize(icon_size(ICON_STANDARD))
    tab.focus_button.setCheckable(True)
    tab.focus_button.setAccessibleName("Focus")
    tab.focus_button.setToolTip(focus_tooltip())
    tab.focus_button.toggled.connect(tab.change_focus)
    tab.image_button.setParent(toolbar)
    tab.image_button.setIcon(canvas_icon("panel-right"))
    tab.image_button.setIconSize(icon_size(ICON_STANDARD))
    tab.image_button.setAccessibleName("Image settings")
    row.addWidget(ToolGroup(toolbar, help_button, None, tab.focus_button, None, tab.image_button))
    toolbar.more = more_button(toolbar, 'More canvas controls')
    toolbar.more_menu = QMenu(toolbar)
    toolbar.more.setMenu(toolbar.more_menu)
    toolbar.more_menu.aboutToShow.connect(toolbar.populate_more)
    row.addWidget(toolbar.more)
    toolbar.more.hide()
    toolbar.hidden_controls = []
    toolbar.groups = toolbar.findChildren(ToolGroup, options=Qt.FindChildOption.FindDirectChildrenOnly)
    toolbar.overflow_controls = [
        # Removing the wide Angles cell first can leave room for Fit.
        (tab.oblique.angles, 'Angles'), (tab.fit_button, 'Fit to window'),
        (fewer, 'Fewer slices'), (more, 'More slices'),
        (tab.zoom_out_button, 'Zoom out'), (tab.zoom_in_button, 'Zoom in'),
        (tab.oblique.lock, 'Lock rotation'), (tab.focus_button, 'Focus'),
        (help_button, 'Controls and shortcuts'), (tab.link_button, 'Link Ortho panes'),
        (tab.lines_button, 'Ortho intersection lines'),
        (tab.slices_control, 'Slices averaged'),
    ]
    # Reserve the widest numeric/checked forms, so accepting a frame cannot resize a cell.
    tab.oblique.lock.setFixedWidth(TOOL_CELL)
    tab.oblique.angles.setFixedWidth(tab.oblique.angles.fontMetrics().horizontalAdvance('X -180.0°  Y -180.0°  Z -180.0°') + 36)
    tab.oblique.strip.reserve(TOOL_CELL, reserved_width(tab.oblique.strip.values[0].fontMetrics(), ("-180.0°",)))
    toolbar.apply_level(tab, COMPACTEST)
    toolbar.set_more_caption(COMPACTEST)
    return toolbar

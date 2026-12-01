"""One shortcut definition, with an explicit editor/dialog eligibility check."""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QAbstractButton, QAbstractItemView, QAbstractSpinBox, QComboBox, QLineEdit, QTextEdit, QPlainTextEdit

from tomography_session_browser.presentation.formatting import sentences
from tomography_session_browser.ui.shortcut_text import key_text, with_key

if TYPE_CHECKING:
    from tomography_session_browser.ui.tomograms.tab import TomogramTab


@dataclass(frozen=True, slots=True)
class Command:
    identity: str
    label: str
    shortcut: str
    invoke: Callable[[], None]
    aliases: tuple[str, ...] = ()
    #: A held key repeats the step: a plane, a rotation or a zoom, never a toggle, capture or dialog.
    repeats: bool = False


#: The keys that tooltips and menus name. Each command binds its key from here, so a
#: tooltip cannot name a key that its command does not use (Q-DL-2).
KEYS = {
    "tomograms.snapshot": "Ctrl+S",
    "tomograms.snapshot-folder": "Ctrl+Shift+S",
    "tomograms.export-movie": "Ctrl+E",
    "tomograms.fit": "F",
    "tomograms.image-settings": "I",
    "tomograms.single-or-ortho": "O",
    "tomograms.focus": "Ctrl+M",
    "tomograms.navigator": "N",
    "tomograms.pivot-lock": "Ctrl+L",
    "tomograms.ortho-lines": "L",
    "tomograms.filters": "G",
    "tomograms.undo-image-change": "Ctrl+Z",
    "tomograms.autocontrast": "Shift+A",
    "tomograms.invert": "F11",
    "tomograms.play-or-pause": "Space",
    "tomograms.zoom-in": "=",
    "tomograms.zoom-out": "-",
    "tomograms.help": "?",
}


def focus_tooltip() -> str:
    return with_key("Focus the tomogram work area", KEYS["tomograms.focus"])


def play_tooltip() -> str:
    return with_key("Play or pause the planes", KEYS["tomograms.play-or-pause"])


def snapshot_tooltip() -> str:
    return with_key("Save the view as an image", KEYS["tomograms.snapshot"])


def image_tooltip(filters: str) -> str:
    """With ``filters`` on: "Show or hide Image settings (I). Filters on: lowpass … (G stops them)."."""
    stop = f"Filters on: {filters} ({key_text(KEYS['tomograms.filters'])} stops them)" if filters else ""
    return with_key(sentences("Show or hide Image settings", stop), KEYS["tomograms.image-settings"])


VERSION_COMMANDS = (("Previous version", "1", -1), ("Next version", "2", 1))


def version_tooltip() -> str:
    return "; ".join(f"{label} ({key})" for label, key, _ in VERSION_COMMANDS) + ". Main keys only."


def step_version(tab: TomogramTab, delta: int) -> None:
    index = tab.versions.currentIndex() + delta
    if 0 <= index < tab.versions.count():
        tab.versions.setCurrentIndex(index)


def input_available(tab: TomogramTab) -> bool:
    """Editors and transient windows retain their own input."""
    if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
        return False
    widget = QApplication.focusWidget()
    while widget is not None and widget is not tab:
        if isinstance(widget, (QLineEdit, QAbstractSpinBox, QTextEdit, QPlainTextEdit)):
            return False
        widget = widget.parentWidget()
    return True


def install_commands(tab: TomogramTab) -> tuple[QAction, ...]:
    oblique = tab.oblique

    def step(delta: float) -> Callable[[], None]:
        """Turn the keypad axis; the sliders mark it."""
        return lambda: oblique.by_keyboard(lambda: oblique.step_active(delta))

    def view(x: int, y: int, roll: bool = False) -> Callable[[], None]:
        """Turn the view by one increment about the active pane's axes; the sliders mark every axis that changes."""
        return lambda: oblique.by_keyboard(lambda: oblique.drag(tab.state.axis, x * oblique.increment, y * oblique.increment,
                                                                roll, preview=False))

    definitions = (
        Command("tomograms.add-a-tag", "Add a tag", "#", tab.tags.begin),
        Command("tomograms.snapshot", "Snapshot", KEYS["tomograms.snapshot"], tab.captures.snapshot),
        Command("tomograms.snapshot-folder", "Snapshot folder", KEYS["tomograms.snapshot-folder"], tab.captures.choose_folder),
        Command("tomograms.export-movie", "Export movie", KEYS["tomograms.export-movie"], tab.movie.open),
        Command("tomograms.captures-of-this-tomogram", "Captures of this tomogram", "C", tab.captures.show_menu),
        Command("tomograms.next-tomogram", "Next tomogram", "]", lambda: tab.step_tomogram(1)),
        Command("tomograms.previous-tomogram", "Previous tomogram", "[", lambda: tab.step_tomogram(-1)),
        *(Command(f"tomograms.version.{delta}", label, key, lambda delta=delta: step_version(tab, delta)) for label, key, delta in VERSION_COMMANDS),
        Command("tomograms.next-plane", "Next plane", "PgUp", lambda: tab.step_plane(1), repeats=True),
        Command("tomograms.previous-plane", "Previous plane", "PgDown", lambda: tab.step_plane(-1), repeats=True),
        Command("tomograms.fit", "Fit", KEYS["tomograms.fit"], tab.fit),
        Command("tomograms.image-settings", "Image settings", KEYS["tomograms.image-settings"], tab.image_button.toggle),
        Command("tomograms.single-or-ortho", "Single or Ortho", KEYS["tomograms.single-or-ortho"], lambda: tab.change_layout("Single" if tab.state.layout == "Ortho" else "Ortho")),
        Command("tomograms.focus", "Focus", KEYS["tomograms.focus"], tab.focus_button.toggle),
        Command("tomograms.navigator", "Navigator", KEYS["tomograms.navigator"], tab.toggle_navigator),
        Command("tomograms.pivot-lock", "Pivot lock", KEYS["tomograms.pivot-lock"], tab.oblique.lock.toggle),
        Command("tomograms.orientation-box", "Orientation box", "B", tab.oblique.show_box),
        Command("tomograms.zero-active-rotation-axis", "Zero active rotation axis", "Num+0", lambda: oblique.by_keyboard(oblique.zero_active)),
        Command("tomograms.smaller-rotation-increment", "Smaller rotation increment", "<", lambda: oblique.change_increment(-1)),
        Command("tomograms.larger-rotation-increment", "Larger rotation increment", ">", lambda: oblique.change_increment(1)),
        Command("tomograms.view-rotation-left", "View rotation left", "Shift+Num+4", view(-1, 0), repeats=True),
        Command("tomograms.view-rotation-right", "View rotation right", "Shift+Num+6", view(1, 0), repeats=True),
        Command("tomograms.view-rotation-up", "View rotation up", "Shift+Num+8", view(0, 1), repeats=True),
        Command("tomograms.view-rotation-down", "View rotation down", "Shift+Num+2", view(0, -1), repeats=True),
        Command("tomograms.view-rotation-clockwise", "View rotation clockwise", "Shift+Num+9", view(1, 0, True), repeats=True),
        Command("tomograms.view-rotation-anticlockwise", "View rotation anticlockwise", "Shift+Num+3", view(-1, 0, True), repeats=True),
        Command("tomograms.rotate-active-axis-minus-0-1", "Rotate active axis -0.1°", "Num+4", step(-.1), repeats=True),
        Command("tomograms.rotate-active-axis-plus-0-1", "Rotate active axis +0.1°", "Num+6", step(.1), repeats=True),
        Command("tomograms.rotate-active-axis-minus-0-5", "Rotate active axis -0.5°", "Num+2", step(-.5), ("Num+Down",), repeats=True),
        Command("tomograms.rotate-active-axis-plus-0-5", "Rotate active axis +0.5°", "Num+8", step(.5), repeats=True),
        Command("tomograms.rotate-active-axis-minus-15", "Rotate active axis -15°", "Num+1", step(-15), ("Num+End",), repeats=True),
        Command("tomograms.rotate-active-axis-plus-15", "Rotate active axis +15°", "Num+3", step(15), repeats=True),
        Command("tomograms.rotate-view-left", "Rotate view left", "Shift+Left", view(-1, 0), repeats=True),
        Command("tomograms.rotate-view-right", "Rotate view right", "Shift+Right", view(1, 0), repeats=True),
        Command("tomograms.rotate-view-up", "Rotate view up", "Shift+Up", view(0, 1), repeats=True),
        Command("tomograms.rotate-view-down", "Rotate view down", "Shift+Down", view(0, -1), repeats=True),
        Command("tomograms.rotate-in-plane-clockwise", "Rotate in plane clockwise", "Shift+PgUp", view(1, 0, True), repeats=True),
        Command("tomograms.rotate-in-plane-anticlockwise", "Rotate in plane anticlockwise", "Shift+PgDown", view(-1, 0, True), repeats=True),
        Command("tomograms.ortho-lines", "Ortho lines", KEYS["tomograms.ortho-lines"], tab.lines_button.toggle),
        Command("tomograms.filters", "Filters", KEYS["tomograms.filters"], tab.recipes.toggle_filters),
        Command("tomograms.undo-image-change", "Undo image change", KEYS["tomograms.undo-image-change"], tab.recipes.undo),
        Command("tomograms.autocontrast", "Autocontrast", KEYS["tomograms.autocontrast"], tab.image_settings.auto_levels),
        Command("tomograms.invert", "Invert", KEYS["tomograms.invert"], tab.image_settings.invert.toggle),
        Command("tomograms.play-or-pause", "Play or pause", KEYS["tomograms.play-or-pause"], tab.playback.toggle),
        Command("tomograms.first-plane", "First plane", "Home", lambda: tab.slider.setValue(0)),
        Command("tomograms.last-plane", "Last plane", "End", lambda: tab.slider.setValue(tab.slider.maximum())),
        Command("tomograms.middle-plane", "Middle plane", "Insert", lambda: tab.slider.setValue(tab.slider.maximum() // 2)),
        Command("tomograms.help", "Help", KEYS["tomograms.help"], tab.show_help),
        Command("tomograms.zoom-in", "Zoom in", KEYS["tomograms.zoom-in"], lambda: tab.zoom(1.2), repeats=True),
        Command("tomograms.zoom-out", "Zoom out", KEYS["tomograms.zoom-out"], lambda: tab.zoom(1 / 1.2), repeats=True),
    )
    actions = []
    for definition in definitions:
        action = QAction(definition.label, tab)
        action.setProperty("helpBindingId", definition.identity)
        action.setShortcuts([QKeySequence(key) for key in (definition.shortcut, *definition.aliases)])
        action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        # Navigation follows the operating system's held-key cadence. Keep
        # toggles, captures and dialogs single-shot even when their key is held.
        action.setAutoRepeat(definition.repeats)

        def invoke(_checked=False, command=definition) -> None:
            if not input_available(tab):
                return
            widget = QApplication.focusWidget()
            while widget is not None and widget is not tab:
                if command.shortcut == "Space" and isinstance(widget, (QAbstractButton, QAbstractItemView, QComboBox)):
                    return
                if command.shortcut in ("1", "2", "Home", "End", "Insert") and isinstance(widget, (QAbstractItemView, QComboBox)):
                    return
                widget = widget.parentWidget()
            command.invoke()

        action.triggered.connect(invoke)
        # One action in each region is one shortcut entry, not an ambiguous one.
        for region in tab.key_regions():
            region.addAction(action)
        actions.append(action)
    return tuple(actions)

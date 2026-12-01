"""Structured metadata panel.

Renders a block of "Key: value" / "Section:" / indented lines as a compact,
readable layout with elided paths and a copy button — replacing the previous
QPlainTextEdit which word-wrapped long absolute paths and crowded the panel.

Input is plain text (the same string ``describe_object`` already returns) so
the rest of the app does not need to learn a new data type. Lines are parsed
with simple, conservative heuristics:

* a line ending with ":" is a section header (or a key with an empty value);
* a line of the form ``key: value`` becomes a key/value row;
* a value that looks like a filesystem path is rendered with middle-elision
  and a tooltip + clipboard-copy button;
* an indented line of a section that the window gives a factory for is the
  factory's widget, or a plain row when it gives none (``set_section_lines``);
* a blank line renders as vertical spacing;
* anything else is rendered as a single muted row;
* a ``Status`` row whose value is a status word is drawn as the status
  pill, and each ``- warning`` line under ``Warnings:`` as a toned
  callout (harmonisation C1), when the window supplies the tone rules;
* a value ending in a parenthetical qualifier shows the qualifier as a muted
  second line (harmonisation E2): "6.78 Å/px" over "original 3.39 Å/px,
  binning 2×".

The widget is fully presentational — no domain imports. Typed Context presenters
can supply a widget and canonical copied text through ``set_content()``; their
text bypasses this parser.

When ``set_text`` is called repeatedly with text whose row structure hasn't
changed (e.g. tilt-frame scrubbing only updates the value of "Frame:" and
"Tilt angle:" lines), the panel updates the existing value labels in place
instead of tearing down and rebuilding the whole widget tree. This avoids
the visible flash that a full rebuild produces on every slider tick.
"""

from __future__ import annotations
from tomography_session_browser.presentation.help_content import LocalBinding, InteractionKind
from tomography_session_browser.ui.file_actions import copy_text

from dataclasses import dataclass, replace
import re
from typing import Callable, Iterable

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from tomography_session_browser.ui.icons import themed_icon
from tomography_session_browser.ui.motion import SmoothScroller
from tomography_session_browser.presentation.design_tokens import CONTEXT_LABEL_COLUMN_WIDTH, SPACE_S, SPACE_XS
from tomography_session_browser.ui.widgets.copy_feedback import CopyFeedback
from tomography_session_browser.ui.widgets.elided_label import ElidedLabel
from tomography_session_browser.ui.widgets.metadata_text import display_value, clean_copied_text
from tomography_session_browser.ui.widgets.metadata_callout import MetadataCallout
from tomography_session_browser.presentation.design_tokens import ICON_STANDARD
from tomography_session_browser.ui.icons import icon_size

_PATH_HINTS = ("/", "\\")
_PATH_KEY_HINTS = (
    "path",
    "folder",
    "directory",
    "mrc",
    "mdoc",
    "xml",
    "jpg",
    "image",
    "stack",
    "file",
)
_LABEL_ALIASES = {
    "Automatic name": "Auto name",
    "Loaded sessions": "Sessions",
    "Batch positions": "Batch targets",
    "Linked data collections": "Collections",
    "Data collection magnification": "Magnification",
    "Pixel size (Original)": "Pixel size",
    "Date of data collection": "Date",
    "Total data collection time": "Duration",
    "Tile metadata files": "Tile metadata",
    "Linked batch positions": "Linked targets",
    "Linked tilt series": "Linked tilt series",
    "Acquisition spot size": "Spot size",
    "Expected source": "Count source",
    "Number of frames": "Frames",
}
# Room between the value column and the scroll bar.
_BODY_RIGHT_MARGIN = SPACE_S
_EMPTY_TITLE = "No selection"
#: Keys whose value is a status word, drawn as the status pill.
_STATUS_KEYS = frozenset({"Status"})
#: Record identities stay on one line, including names containing spaces.
_IDENTITY_KEYS = frozenset({"Atlas", "Overview", "Search map", "Search tile", "Batch position", "Tilt series"})
#: The section whose ``- warning`` lines are drawn as callouts.
_WARNINGS_SECTION = "Warnings"
_WARNING_PREFIX = "- "
#: Sections of raw detail a reviewer opens on purpose (the file's own header).
#: They start folded; the header toggles them (design review F13).
_FOLDED_SECTIONS = frozenset({"Metadata source"})

_PATH_SEPARATOR_RE = re.compile(r"[\\/]+")


def short_path(path: str) -> str:
    """``parent › name`` for a filesystem path, the part that identifies it."""

    parts = [part for part in _PATH_SEPARATOR_RE.split(path.strip()) if part]
    if len(parts) >= 2:
        return f"{parts[-2]} › {parts[-1]}"
    return parts[-1] if parts else path
_PROVENANCE_TOOLTIP_KEYS = {
    "Detector",
    "Search spot size",
    "Acquisition spot size",
    "Probe mode",
}


def _display_key(key: str) -> str:
    return _LABEL_ALIASES.get(key, key)


class KeyLabel(QLabel):
    """A Context key in the fixed key column, on its value's baseline (polish batch 8, A6).

    The key is caption size and the value body size; both are top-aligned, so
    the key's first line moves down by the difference of their ascents.
    """

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("metaKey")
        # One fixed column on every page (D9 V3.3): the values start at the same
        # x whatever the labels are, and a long label wraps.
        self.setFixedWidth(CONTEXT_LABEL_COLUMN_WIDTH)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
        self._value: QWidget | None = None

    def align_to(self, value: QWidget) -> None:
        """Sit on ``value``'s first baseline; the row places both at its top."""

        self._value = value
        self._align()

    def baseline_offset(self) -> int:
        """The key's top margin that puts the two first baselines on one line."""

        if self._value is None:
            return 0
        self.ensurePolished()
        self._value.ensurePolished()
        return max(0, self._value.fontMetrics().ascent() - self.fontMetrics().ascent())

    def _align(self) -> None:
        offset = self.baseline_offset()
        if self.contentsMargins().top() != offset:
            self.setContentsMargins(0, offset, 0, 0)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt signature
        super().showEvent(event)
        self._align()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt signature
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._align()


def _key_label(key: str) -> KeyLabel:
    # No trailing colon: the key column already separates key from value.
    return KeyLabel(_display_key(key))


def _looks_like_path(key: str, value: str) -> bool:
    if not value:
        return False
    lower_key = key.strip().lower()
    if any(hint in lower_key for hint in _PATH_KEY_HINTS):
        if any(hint in value for hint in _PATH_HINTS):
            return True
    if len(value) > 60 and any(hint in value for hint in _PATH_HINTS):
        return True
    if len(value) >= 3 and value[1:3] == ":\\":  # Windows drive letter
        return True
    if value.startswith("/") and len(value) > 12:
        return True
    return False


def split_qualifier(value: str) -> tuple[str, str | None]:
    """``"6.78 Å/px (original 3.39 Å/px, binning 2×)"`` → the value and its
    qualifier, or the value and ``None`` when it has no trailing one."""

    text = value.strip()
    if not text.endswith(")"):
        return value, None
    depth = 0
    for index in range(len(text) - 1, -1, -1):
        character = text[index]
        if character == ")":
            depth += 1
        elif character == "(":
            depth -= 1
            if depth == 0:
                main = text[:index].rstrip()
                qualifier = text[index + 1 : -1].strip()
                # "(none)" alone, or "f(x)" without a space, is not a qualifier.
                if not main or not qualifier or not text[index - 1].isspace():
                    return value, None
                return main, qualifier
    return value, None


def _display_value_and_tooltip(key: str, value: str) -> tuple[str, str | None]:
    if key.strip() not in _PROVENANCE_TOOLTIP_KEYS:
        return value, None
    clean_value, separator, suffix = value.strip().rpartition(" (")
    if not separator or not suffix.endswith(")") or not clean_value.strip():
        return value, None
    source = suffix[:-1].strip()
    if not source:
        return value, None
    return clean_value.strip(), f"Source: {source}"


class _PathValueLabel(ElidedLabel):
    """A path that shows its identifying end when the whole path cannot fit.

    Middle-eliding a full Windows path at dock width produced ``C:\\…mrc``,
    which identifies nothing. Show the longest of these that fits: the full
    path, ``parent › name``, the file name, or the file name middle-elided.
    ``text_full()``, the tooltip and the copy button keep the complete path.
    """

    def _apply_elision(self) -> None:
        metrics = QFontMetrics(self.font())
        width = max(self.width() - 4, 12)
        full = self.text_full()
        short = short_path(full)
        name = short.rsplit(" › ", 1)[-1]
        for candidate in (full, short, name):
            if metrics.horizontalAdvance(candidate) <= width:
                shown = candidate
                break
        else:
            shown = metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, width)
        QLabel.setText(self, shown)


class _ValueLabel(QLabel):
    """A metadata value that never widens the panel and never splits a unit.

    * A multi-word value wraps at spaces, with numbers glued to their units.
    * A single unbreakable token (an identifier such as
      ``SearchMap_20260320_022428``) is middle-elided with the full value in the
      tooltip. Such a token used to force the whole panel body wider than the
      dock, which then clipped *every* row at the right edge.
    * Copying returns the source text, without the display-only glue.
    """

    def __init__(self, value: str, tooltip: str | None = None, parent: QWidget | None = None,
                 *, single_line: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("metaValue")
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        # Ignored: the row gives the value whatever width is left, and the
        # value's own text can never demand more.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.setMinimumWidth(1)
        self._full = ""
        self._copy_full = ""
        self._extra_tooltip: str | None = None
        self._single_line = single_line
        self._elide: bool | None = None
        self.set_value(value, tooltip)

    def value(self) -> str:
        return self._full

    def set_value(self, value: str, tooltip: str | None = None, *, copy_text: str | None = None) -> None:
        self._full = value
        # What "Copy value" gives: the whole source value, qualifier included.
        self._copy_full = copy_text if copy_text is not None else value
        self._extra_tooltip = tooltip or None
        elide = self._single_line or (bool(value) and not any(character.isspace() for character in value))
        if elide != self._elide:
            self._elide = elide
            self.setWordWrap(not elide)
        self._refresh()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt signature
        super().resizeEvent(event)
        if self._elide:
            self._refresh()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt signature
        super().showEvent(event)
        if self._elide:
            self._refresh()

    def _refresh(self) -> None:
        if self._elide:
            # Elide only against a real, laid-out width. Before the label is
            # shown its geometry is a placeholder, and eliding against it
            # truncated short values such as "Nanoprobe".
            if self.isVisible():
                width = max(self.width() - 2, 12)
                shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, width)
            else:
                shown = self._full
        else:
            shown = display_value(self._full)
        if super().text() != shown:
            super().setText(shown)
        elided = bool(self._elide) and shown != self._full
        tooltip = self._extra_tooltip or (self._full if elided else "")
        if self.toolTip() != tooltip:
            self.setToolTip(tooltip)

    def _text_to_copy(self) -> str:
        if self._elide and super().text() != self._full:
            return self._copy_full
        selected = self.selectedText()
        # The whole value selected copies the source, with the qualifier
        # shown on the line below (E2); part of it copies just that part.
        if not selected or selected == super().text():
            return clean_copied_text(self._copy_full)
        return clean_copied_text(selected)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt signature
        if event.matches(QKeySequence.StandardKey.Copy):
            copy_text(self._text_to_copy())
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 - Qt signature
        menu = QMenu(self)
        copy_selection = menu.addAction("Copy")
        copy_selection.setEnabled(self.hasSelectedText())
        copy_selection.triggered.connect(lambda: copy_text(self._text_to_copy()))
        copy_value = menu.addAction("Copy value")
        copy_value.triggered.connect(lambda: copy_text(self._copy_full))
        menu.exec(event.globalPos())
class _PathRow(QWidget):
    def __init__(self, key: str, value: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_S)

        key_label = _key_label(key)
        layout.addWidget(key_label, alignment=Qt.AlignmentFlag.AlignTop)

        self._value = _PathValueLabel(value, mode=Qt.TextElideMode.ElideMiddle, parent=self)
        self._value.setObjectName("metaValuePath")
        layout.addWidget(self._value, stretch=1, alignment=Qt.AlignmentFlag.AlignTop)
        key_label.align_to(self._value)

        copy_button = QToolButton(self)
        copy_button.setObjectName("metaCopyButton")
        copy_button.setIcon(themed_icon("copy", size=ICON_STANDARD))
        copy_button.setIconSize(icon_size(ICON_STANDARD))
        copy_button.setToolTip("Copy full path")
        copy_button.setAccessibleName(f"Copy {key.lower()}")
        copy_button.setFixedSize(28, 28)
        self._copy_button = copy_button
        self._copy_feedback = CopyFeedback(copy_button)
        copy_button.clicked.connect(self._copy_to_clipboard)
        layout.addWidget(copy_button, alignment=Qt.AlignmentFlag.AlignTop)

    def set_value(self, value: str) -> None:
        if self._value.text_full() != value:
            self._value.setText(value)
            self._copy_feedback.reset()

    def _copy_to_clipboard(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            copy_text(self._value.text_full())
            self._copy_feedback.confirm()


class _KeyValueRow(QWidget):
    def __init__(self, key: str, value: str, tooltip: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_S)

        key_label = _key_label(key)
        layout.addWidget(key_label)

        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._value_label = _ValueLabel("", None, self, single_line=key in _IDENTITY_KEYS)
        key_label.align_to(self._value_label)
        column.addWidget(self._value_label)
        # A trailing "(…)" qualifier, on its own muted line.
        self._detail_label = QLabel(self)
        self._detail_label.setObjectName("metaValueDetail")
        self._detail_label.setWordWrap(True)
        self._detail_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._detail_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self._detail_label.setVisible(False)
        column.addWidget(self._detail_label)
        layout.addLayout(column, stretch=1)
        self._column = column
        self.set_value(value, tooltip)

    def add_action(self, action: QWidget) -> None:
        """A control under the value, in the value column (a row action, ``set_row_action``).

        Under, not beside: the Context dock is narrow, and a control beside the
        value wraps a short value to three lines.
        """

        action.setParent(self)
        self._column.addWidget(action, 0, Qt.AlignmentFlag.AlignLeft)

    def set_value(self, value: str, tooltip: str | None = None) -> None:
        main, qualifier = split_qualifier(value) if tooltip is None else (value, None)
        self._value_label.set_value(main, tooltip, copy_text=value)
        if qualifier is not None:
            shown = display_value(qualifier)
            if self._detail_label.text() != shown:
                self._detail_label.setText(shown)
        self._detail_label.setVisible(qualifier is not None)
        row_tooltip = tooltip or ""
        if self.toolTip() != row_tooltip:
            self.setToolTip(row_tooltip)


class _StatusRow(QWidget):
    """``Status`` as a pill, in the list row badge's tone: one status, drawn one way (C1)."""

    def __init__(self, key: str, value: str, tone: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_S)
        layout.addWidget(_key_label(key))
        self._pill = QLabel(self)
        self._pill.setObjectName("viewerChipStatus")
        self._pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pill.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._pill, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addStretch(1)
        self.set_value(value, tone)

    def value(self) -> str:
        return self._pill.text()

    def set_value(self, value: str, tone: str | None = None) -> None:
        if self._pill.text() != value:
            self._pill.setText(value)
            self._pill.setAccessibleName(f"{self.key}: {value}")
        if tone is not None and self._pill.property("tone") != tone:
            self._pill.setProperty("tone", tone)
            style = self._pill.style()
            style.unpolish(self._pill)
            style.polish(self._pill)


#: A label whose QSS has padding has a frame width, and Qt then indents its text by
#: half an "x": 3 px off the pane's left edge (polish batch 8, A1). Indent 0 keeps it on the edge.
NO_INDENT = 0


class _SectionHeader(QLabel):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("metaSection")
        self.setIndent(NO_INDENT)


class _FoldHeader(QLabel):
    """A section header that folds and unfolds the rows under it."""

    toggled = Signal(bool)

    def __init__(self, title: str, expanded: bool, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setObjectName("metaSection")
        self.setIndent(NO_INDENT)
        self._title = title
        self._expanded = expanded
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._refresh()

    def is_expanded(self) -> bool:
        return self._expanded

    def toggle(self) -> None:
        self._expanded = not self._expanded
        self._refresh()
        self.toggled.emit(self._expanded)

    def _refresh(self) -> None:
        self.setText(f"{'▾' if self._expanded else '▸'}  {self._title}")
        self.setAccessibleName(f"{self._title}, {'expanded' if self._expanded else 'collapsed'}")

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt signature
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt signature
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.toggle()
            return
        super().keyPressEvent(event)


class _PlainRow(QLabel):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("metaPlain")
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)


@dataclass(frozen=True, slots=True)
class _RowSpec:
    """Parsed representation of one rendered row.

    ``signature`` identifies the row's *structure* (kind + key/identifying
    text) and is what the diff path compares between successive set_text
    calls. ``value`` is the mutable text inside the row that can be updated
    in place without rebuilding the widget.
    """

    kind: str  # "section" | "fold" | "kv" | "path" | "plain" | "spacer" | "status" | "callout" | "action" | "line"
    signature: tuple
    value: str
    indented: bool
    tooltip: str | None = None
    tone: str | None = None
    #: The folded section this row sits under, if any; shown only while open.
    fold: str = ""


class MetadataPanel(QWidget):
    """Right-hand context panel: structured rows with elided paths."""

    #: The title changed; the window decides whether it repeats the page's.
    title_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("metadataPanel")
        self.setAccessibleName("Context panel")
        self.setAccessibleDescription(
            "Structured metadata, warnings, file paths, and linked-object context for the current selection."
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(SPACE_S)

        # The panel's own "CONTEXT" heading now sits above this line (plan
        # C11), so with nothing selected the title says that rather than
        # repeating the heading.
        self._title = ElidedLabel(_EMPTY_TITLE, mode=Qt.TextElideMode.ElideRight, parent=self)
        self._title.setObjectName("contextTitle")
        self._title.setIndent(NO_INDENT)
        outer.addWidget(self._title)

        self._content: QWidget | None = None
        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("metadataScroll")
        self._scroll.viewport().setObjectName("metadataViewport")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        SmoothScroller(self._scroll)  # eased wheel scrolling (plan F5.5)
        outer.addWidget(self._scroll, stretch=1)

        self._body = QWidget()
        self._body.setObjectName("metadataBody")
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, SPACE_XS, _BODY_RIGHT_MARGIN, SPACE_XS)
        self._body_layout.setSpacing(SPACE_XS)
        self._body_layout.addStretch(1)
        self._scroll.setWidget(self._body)

        # Parallel to the rows currently in ``_body_layout`` (excluding the
        # trailing stretch). Used by ``set_text`` to decide whether to update
        # in place or rebuild.
        self._row_specs: list[_RowSpec] = []
        self._row_widgets: list[QWidget] = []
        # Folded sections the reviewer has opened. Kept across items, so
        # opening the header once is not undone by the next selection.
        self._unfolded: set[str] = set()
        # Tone rules supplied by the window (the panel has no domain imports):
        # a status word to the status pill's tone, a warning to its
        # dashboard tone. Without them, rows render as plain key/values.
        self._status_tone: Callable[[str], str | None] | None = None
        self._warning_tone: Callable[[str], str] | None = None
        # Controls the window adds under a key's value, by key: ``factory(path)``
        # gets the folder path of the row's section and gives a widget or None.
        self._row_actions: dict[str, Callable[[str], QWidget | None]] = {}
        # The widgets the window makes for a section's lines, by section title.
        self._section_lines: dict[str, Callable[[int, str], QWidget | None]] = {}

        self._placeholder = "Metadata, warnings, and linked objects will appear here."
        self.set_text(self._placeholder)

    # ----- public API -----

    def set_title(self, text: str) -> None:
        title = text or _EMPTY_TITLE
        changed = title != self._title.text_full()
        self._title.setText(title)
        if changed:
            self.title_changed.emit(title)

    def set_title_shown(self, shown: bool) -> None:
        """Hide the title line when the page beside the panel already names
        the same item (harmonisation A1); ``text()`` still returns it."""

        if self._title.isHidden() == shown:
            self._title.setVisible(shown)

    def set_status_tone(self, rule: Callable[[str], str | None] | None) -> None:
        """``rule(word)`` is the status pill's tone for a status word, or None."""

        self._status_tone = rule

    def set_warning_tone(self, rule: Callable[[str], str] | None) -> None:
        """``rule(warning)`` is the dashboard tone of one raw warning."""

        self._warning_tone = rule

    def set_row_action(self, key: str, factory: Callable[[str], QWidget | None] | None) -> None:
        """Under each ``key`` row, the widget ``factory`` makes for the folder path above it.

        The path is the last ``Path`` row before it in the same folder block;
        the factory decides from typed records, never from the row's text.
        """

        if factory is None:
            self._row_actions.pop(key, None)
        else:
            self._row_actions[key] = factory

    def set_section_lines(self, section: str, factory: Callable[[int, str], QWidget | None]) -> None:
        """Each indented line under ``section`` is what ``factory(index, text)`` makes, or plain text for None.

        The factory decides from typed records by ``index``, never from the
        text. A row stays while its text is the same, so its actions ask for
        the described item when they run.
        """

        self._section_lines[section] = factory

    def set_content(self, content: QWidget, text: str) -> None:
        """Publish a typed presenter's widget and its canonical copied text.

        The generic panel owns only placement; it never parses this text.
        """
        if self._content is not content:
            if self._content is not None:
                self._content.hide()
            self._content = content
            if self.layout().indexOf(content) < 0:
                self.layout().addWidget(content, stretch=1)
        self._scroll.hide()
        content.show()
        self._raw_text = text

    def set_text(self, text: str) -> None:
        if self._content is not None:
            self._content.hide()
            self._content = None
        self._scroll.show()
        self._raw_text = text or ""
        if not text or not text.strip():
            specs = [_RowSpec("plain", ("plain", self._placeholder), self._placeholder, False)]
        else:
            specs = self._assign_folds(self._without_title_echo(list(self._parse(text.splitlines()))))

        # Fast path: same structure as last render → just update mutable
        # values on the existing widgets. This is the common case for tilt
        # frame scrubbing and avoids the deleteLater/rebuild flash.
        if self._signatures_match(specs):
            self._update_in_place(specs)
            return

        # Structure changed → rebuild. Suppress paint updates so the user
        # doesn't see a momentary blank panel during teardown.
        self._body.setUpdatesEnabled(False)
        try:
            self._clear()
            for spec in specs:
                widget = self._build_widget(spec)
                self._add(widget)
                # Shown now, not by the layout's queued show: a picture taken
                # before the next event turn (the Context glide's) has the rows (J1).
                widget.setVisible(not (spec.fold and spec.fold not in self._unfolded))
                self._row_specs.append(spec)
                self._row_widgets.append(widget)
            self._finalize()
        finally:
            self._body.setUpdatesEnabled(True)

    def refresh_theme(self) -> None:
        for button in self.findChildren(QToolButton, "metaCopyButton"):
            button.setIcon(themed_icon("copy", size=ICON_STANDARD))

    # ----- legacy / Qt-style accessors --------------------------------------
    # The panel replaces a QLabel + QPlainTextEdit pair. Older callers expect
    # ``.text() / .setText()`` and ``.toPlainText() / .setPlainText()`` to keep
    # working, so we mirror those signatures. Tests rely on this as well.

    def text(self) -> str:
        return self._title.text_full()

    def toPlainText(self) -> str:  # noqa: N802 — Qt API name kept for compat
        return getattr(self, "_raw_text", "")

    def setText(self, text: str) -> None:  # noqa: N802 — Qt API name kept for compat
        self.set_title(text)

    def setPlainText(self, text: str) -> None:  # noqa: N802 — Qt API name kept for compat
        self.set_text(text)

    # ----- helpers -----

    def _clear(self) -> None:
        # Remove every widget except the trailing stretch.
        while self._body_layout.count() > 1:
            item = self._body_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                # Hidden now: a picture taken before the deferred delete
                # (the Context glide's) must not paint the old row (J1).
                widget.hide()
                widget.deleteLater()
        self._row_specs = []
        self._row_widgets = []

    def _add(self, widget: QWidget) -> None:
        # Insert before the trailing stretch item.
        self._body_layout.insertWidget(self._body_layout.count() - 1, widget)

    def _finalize(self) -> None:
        # Every row owns its own horizontal layout; the key labels share one
        # fixed width (``CONTEXT_LABEL_COLUMN_WIDTH``), so the columns align.
        self._body.adjustSize()

    def _set_unfolded(self, title: str, expanded: bool) -> None:
        """Show or hide the rows under a folded section's header."""

        if expanded:
            self._unfolded.add(title)
        else:
            self._unfolded.discard(title)
        for spec, widget in zip(self._row_specs, self._row_widgets):
            if spec.fold == title:
                widget.setVisible(expanded)
        self._body.adjustSize()

    def _signatures_match(self, specs: list[_RowSpec]) -> bool:
        if len(specs) != len(self._row_specs):
            return False
        for new_spec, old_spec in zip(specs, self._row_specs):
            if new_spec.kind != old_spec.kind:
                return False
            if new_spec.signature != old_spec.signature:
                return False
            # ``plain`` and ``section`` rows have no separate value slot, so
            # any text change is a structural change for those kinds.
            if new_spec.kind in {"plain", "section", "fold", "spacer", "action", "line"}:
                continue
            # For kv/path the indent class is part of the structure (it
            # changes contentsMargins, which we don't update in place).
            if new_spec.indented != old_spec.indented:
                return False
        return True

    def _update_in_place(self, specs: list[_RowSpec]) -> None:
        for spec, widget in zip(specs, self._row_widgets):
            if spec.kind == "kv":
                widget.set_value(spec.value, spec.tooltip)  # type: ignore[attr-defined]
            elif spec.kind == "path":
                widget.set_value(spec.value)  # type: ignore[attr-defined]
            elif spec.kind == "status":
                widget.set_value(spec.value, spec.tone)  # type: ignore[attr-defined]
        self._row_specs = list(specs)

    @staticmethod
    def _assign_folds(specs: list[_RowSpec]) -> list[_RowSpec]:
        """Mark the rows under a folded section's header as belonging to it."""

        section = ""
        marked: list[_RowSpec] = []
        for spec in specs:
            if spec.kind in {"section", "fold"} and not spec.indented:
                section = spec.value
            elif spec.indented and section in _FOLDED_SECTIONS:
                spec = replace(spec, fold=section)
            marked.append(spec)
        return marked

    def _without_title_echo(self, specs: list[_RowSpec]) -> list[_RowSpec]:
        """Drop a first row that only repeats the title ("Tilt series:
        SA_control_1" under "SA_control_1"; harmonisation A1/E2)."""

        title = self._title.text_full()
        if specs and specs[0].kind == "kv" and not specs[0].indented and specs[0].value == title:
            specs = specs[1:]
            # The blank line after it would open the panel with a gap.
            while specs and specs[0].kind == "spacer":
                specs = specs[1:]
        return specs

    def _build_widget(self, spec: _RowSpec) -> QWidget:
        if spec.kind == "spacer":
            spacer = QWidget()
            spacer.setFixedHeight(SPACE_S)
            return spacer
        if spec.kind == "section":
            return _SectionHeader(spec.value)
        if spec.kind == "fold":
            header = _FoldHeader(spec.value, spec.value in self._unfolded)
            header.toggled.connect(lambda expanded, title=spec.value: self._set_unfolded(title, expanded))
            return header
        if spec.kind == "path":
            row: QWidget = _PathRow(spec.signature[1], spec.value)
        elif spec.kind == "action":
            key, folder = spec.signature[1], spec.signature[3]
            row = _KeyValueRow(key, spec.value, spec.tooltip)
            factory = self._row_actions.get(key)
            action = factory(folder) if factory is not None and folder else None
            if action is not None:
                row.add_action(action)
        elif spec.kind == "line":
            _kind, title, index, text = spec.signature
            row = self._section_lines[title](index, text) or _PlainRow(text)
        elif spec.kind == "kv":
            row = _KeyValueRow(spec.signature[1], spec.value, spec.tooltip)
        elif spec.kind == "status":
            row = _StatusRow(spec.signature[1], spec.value, spec.tone or "neutral")
        elif spec.kind == "callout":
            row = MetadataCallout(spec.value, spec.tone or "warn")
        else:  # plain
            row = _PlainRow(spec.value)
        # No indent under a section (polish batch 8, A1): the pane heading,
        # section headings, keys and lines share one left edge, values a second.
        return row

    def _parse(self, lines: Iterable[str]) -> Iterable[_RowSpec]:
        section = ""
        # The folder path a row action belongs to: the last Path row of its block.
        folder = ""
        line_index = 0
        for raw in lines:
            line = raw.rstrip()
            if not line.strip():
                folder = ""
                yield _RowSpec("spacer", ("spacer",), "", False)
                continue
            stripped = line.lstrip()
            indented = len(line) - len(stripped) > 0
            if (
                section == _WARNINGS_SECTION
                and indented
                and stripped.startswith(_WARNING_PREFIX)
                and self._warning_tone is not None
            ):
                warning = stripped[len(_WARNING_PREFIX):].strip()
                yield _RowSpec("callout", ("callout", warning), warning, indented, tone=self._warning_tone(warning))
                continue
            if indented and section in self._section_lines:
                yield _RowSpec("line", ("line", section, line_index, stripped), stripped, indented)
                line_index += 1
                continue
            if ":" in stripped:
                key, _, value = stripped.partition(":")
                key = key.strip()
                value = value.strip()
                if value == "":
                    if not indented:
                        section = key
                        line_index = 0
                    kind = "fold" if not indented and key in _FOLDED_SECTIONS else "section"
                    yield _RowSpec(kind, (kind, key), key, indented)
                    continue
                if key not in _IDENTITY_KEYS and _looks_like_path(key, value):
                    if key == "Path":
                        folder = value
                    yield _RowSpec("path", ("path", key, indented), value, indented)
                    continue
                if key in self._row_actions:
                    shown, tooltip = _display_value_and_tooltip(key, value)
                    yield _RowSpec("action", ("action", key, indented, folder, value), shown, indented, tooltip)
                    continue
                tone = self._status_tone(value) if key in _STATUS_KEYS and self._status_tone is not None else None
                if tone is not None:
                    yield _RowSpec("status", ("status", key, indented), value, indented, tone=tone)
                    continue
                value, tooltip = _display_value_and_tooltip(key, value)
                yield _RowSpec("kv", ("kv", key, indented), value, indented, tooltip)
                continue
            yield _RowSpec("plain", ("plain", stripped), stripped, indented)


# Contextual keys handled by this module; consumed by the shared Help sheet.
LOCAL_KEYS = (
    LocalBinding('widgets.metadata_panel.context-value-ctrl-c', 'Context value', InteractionKind.KEYBOARD, ('Ctrl+C',), 'Copy selected text, or the complete value with its qualifier'),
    LocalBinding('widgets.metadata_panel.context-section-enter', 'Context section', InteractionKind.KEYBOARD, ('Enter', 'Return', 'Space'), 'Open or close the section'),
)

"""The pop-up for a folder that a load asks about (rule 5; owner D12, D13 a; Warp format review D3; project stacks).

One pop-up for each folder, after the load's pass: for MRC files that no record
decides it names the files and asks how to read them; for a Warp project with
two denoised folders it names the folders and asks which one the app shows;
after the load, for a project whose tilt stacks match a session, it names the
series and asks what the Tilt series tab shows. No button is the default, so
Enter selects nothing; Esc and closing the window select the button at the left
("Do not load", "Not now"). The pop-up only asks: its owner keeps the selection
in the app's settings, and the folder itself never changes.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSizePolicy,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from tomography_session_browser.domain.folder_type import Answer, Question
from tomography_session_browser.presentation.design_tokens import SPACE_L, SPACE_M, SPACE_S, SPACE_XL, SPACE_XS
from tomography_session_browser.domain.project_stack import StackChoice
from tomography_session_browser.presentation.folder_type import QuestionPrompt, folder_chip, question_prompt
from tomography_session_browser.ui.icons import themed_icon
from tomography_session_browser.ui.theme import current_palette
from tomography_session_browser.ui.widgets.elided_label import ElidedLabel
from tomography_session_browser.ui.widgets.session_drop import Glyph

#: Rows the table shows before it scrolls.
VISIBLE_FILES = 6


def _wrapping() -> QSizePolicy:
    """Any width, and the height of the wrapped lines: a new policy drops the flag that ``setWordWrap`` set."""

    policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    policy.setHeightForWidth(True)
    return policy


class QuestionDialog(QDialog):
    """Asks one question about one folder; ``selection`` is the answer (None: the button at the left).

    The buttons from left to right: ``prompt.skip`` alone, then the choices
    (D12): the two types for MRC files (a ``ReadAs``), one denoised folder each
    (a ``WarpDenoised``), or the tilt series to show (a ``StackChoice``).
    """

    def __init__(self, prompt: QuestionPrompt, position: tuple[int, int] = (1, 1),
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.prompt = prompt
        self.selection: Answer | StackChoice | None = None
        title = prompt.title
        self.setObjectName("folderTypeDialog")
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.setAccessibleDescription(prompt.body)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(520)
        self.resize(640, 10)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACE_XL, SPACE_XL, SPACE_XL, SPACE_XL)
        layout.setSpacing(SPACE_L)

        header = QHBoxLayout()
        header.setSpacing(SPACE_M)
        emblem = QLabel(self)
        emblem.setObjectName("folderTypeEmblem")
        emblem.setFixedSize(40, 40)
        emblem.setAlignment(Qt.AlignmentFlag.AlignCenter)
        emblem.setPixmap(themed_icon(prompt.emblem, color=current_palette().accent, size=20).pixmap(20, 20))
        header.addWidget(emblem, 0, Qt.AlignmentFlag.AlignTop)
        titles = QVBoxLayout()
        titles.setSpacing(SPACE_XS)
        self.title = QLabel(title, self)
        self.title.setObjectName("folderTypeTitle")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        titles.addWidget(self.title)
        self.folder = ElidedLabel(prompt.path.name, mode=Qt.TextElideMode.ElideMiddle, parent=self)
        self.folder.setObjectName("folderTypeFolder")
        titles.addWidget(self.folder)
        self.path = ElidedLabel(str(prompt.path), mode=Qt.TextElideMode.ElideMiddle, parent=self)
        self.path.setObjectName("folderTypePath")
        self.path.setToolTip(str(prompt.path))
        titles.addWidget(self.path)
        header.addLayout(titles, 1)
        chip_text = folder_chip(position)
        self.chip = QLabel(chip_text, self)
        self.chip.setObjectName("folderTypeChip")
        self.chip.setVisible(bool(chip_text))
        header.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        self.body = QLabel(prompt.body, self)
        self.body.setObjectName("folderTypeBody")
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setWordWrap(True)
        self.body.setSizePolicy(_wrapping())
        layout.addWidget(self.body)

        self.table = QTableWidget(len(prompt.rows), len(prompt.columns), self)
        self.table.setObjectName("folderTypeTable")
        self.table.setAccessibleName(prompt.table_name)
        self.table.setHorizontalHeaderLabels([column.upper() for column in prompt.columns])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        heading = self.table.horizontalHeader()
        heading.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(prompt.columns)):
            heading.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
            heading.model().setHeaderData(column, Qt.Orientation.Horizontal,
                                          int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                                          Qt.ItemDataRole.TextAlignmentRole)
        heading.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for row, (cells, tip) in enumerate(zip(prompt.rows, prompt.tips)):
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                else:
                    item.setToolTip(tip)
                self.table.setItem(row, column, item)
        self.table.resizeRowsToContents()
        shown = min(len(prompt.rows), VISIBLE_FILES)
        rows_height = sum(self.table.rowHeight(row) for row in range(shown))
        self.table.setFixedHeight(heading.sizeHint().height() + rows_height + 2 * self.table.frameWidth())
        layout.addWidget(self.table)

        note_row = QHBoxLayout()
        note_row.setSpacing(SPACE_S)
        note_row.addWidget(Glyph("info", "muted", 16, self), 0, Qt.AlignmentFlag.AlignTop)
        self.note = QLabel(prompt.note, self)
        self.note.setObjectName("folderTypeNote")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.setSizePolicy(_wrapping())
        note_row.addWidget(self.note, 1)
        layout.addLayout(note_row)

        buttons = QHBoxLayout()
        buttons.setSpacing(SPACE_S)
        self.skip_button = self._button(prompt.skip, "folderTypeSkip")
        self.skip_button.setToolTip(prompt.skip_tip)
        self.skip_button.clicked.connect(self.reject)
        buttons.addWidget(self.skip_button)
        buttons.addStretch(1)
        self.choice_buttons: dict[Answer | StackChoice, QPushButton] = {}
        for label, selection in prompt.choices:
            button = self._button(label, "folderTypeChoice")
            button.clicked.connect(lambda _checked=False, selection=selection: self.choose(selection))
            self.choice_buttons[selection] = button
            buttons.addWidget(button)
        layout.addLayout(buttons)
        # No default (D12): the list takes focus, so Enter selects nothing.
        self.table.setFocus(Qt.FocusReason.OtherFocusReason)

    def _button(self, label: str, name: str) -> QPushButton:
        button = QPushButton(label, self)
        button.setObjectName(name)
        button.setAutoDefault(False)
        button.setDefault(False)
        return button

    def choose(self, selection: Answer | StackChoice) -> None:
        self.selection = selection
        self.accept()

    def reject(self) -> None:  # noqa: D102 - Esc and closing select ``prompt.skip``
        self.selection = None
        super().reject()

    def fit_height(self) -> None:
        """Keep room for every wrapped line at this width.

        A layout's minimum size counts no wrapped lines, and Qt does not grow
        every platform's windows for them; on Linux the note was drawn over
        the table.
        """
        needed = self.layout().totalHeightForWidth(self.width())
        if needed > 0 and needed != self.minimumHeight():
            self.setMinimumHeight(needed)
        if needed > self.height():
            self.resize(self.width(), needed)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self.fit_height()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.fit_height()
        super().showEvent(event)
        announcement = QAccessibleAnnouncementEvent(self, f"{self.title.text()}. {self.prompt.body}")
        announcement.setPoliteness(QAccessible.AnnouncementPoliteness.Polite)
        QAccessible.updateAccessibility(announcement)


def ask_folder_type(parent: QWidget | None, question: Question,
                    position: tuple[int, int] = (1, 1)) -> Answer | None:
    """Show the pop-up and wait: the selection, or None for "Do not load"."""

    dialog = QuestionDialog(question_prompt(question), position, parent)
    try:
        dialog.exec()
        # The choices of a ``Question`` are ``Answer``s only.
        return None if isinstance(dialog.selection, StackChoice) else dialog.selection
    finally:
        dialog.deleteLater()

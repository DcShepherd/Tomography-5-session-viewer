"""A project's tilt stacks and the session: the question after a load, the kept choice, and the Context links."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QMainWindow, QWidget

from tomography_session_browser.domain.models import TiltSeries
from tomography_session_browser.domain.project_stack import ProjectStack, StackChoice
from tomography_session_browser.presentation.context_stack import entity_display_label_singular
from tomography_session_browser.presentation.design_tokens import SPACE_XS
from tomography_session_browser.presentation.folder_type import SelectionChange
from tomography_session_browser.presentation.stack_choice import (
    StackMatch, open_questions, stack_changes, stack_match, stack_prompt,
)
from tomography_session_browser.presentation.tab_keys import TabKey
from tomography_session_browser.services.settings_service import keep_stack_choice, stack_choices
from tomography_session_browser.ui.context.fields import text_label
from tomography_session_browser.ui.context.processing_sources import change_menu_button
from tomography_session_browser.ui.folder_type_dialog import QuestionDialog
from tomography_session_browser.ui.widgets.link_button import LinkButton, link_button
from tomography_session_browser.ui.window_parts.contracts import WindowParts, WindowUi
from tomography_session_browser.ui.window_parts.state import WindowState


def line_link(text: str, tooltip: str, clicked: Callable[[], None]) -> LinkButton:
    link = link_button(text, tooltip=tooltip)
    link.setProperty("onTextLine", "leading")
    link.clicked.connect(lambda: clicked())
    return link


def line_row(first: QWidget) -> tuple[QWidget, QHBoxLayout]:
    """A Context row that starts with ``first``; a link is as wide as its text, so the space beside it is not one."""

    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE_XS)
    if isinstance(first, LinkButton):
        layout.addWidget(first, 0, Qt.AlignmentFlag.AlignTop)
        layout.addStretch(1)
    else:
        layout.addWidget(first, 1)
    return row, layout


class ProjectStackActions(QObject):
    def __init__(self, window: QMainWindow, state: WindowState, ui: WindowUi, parts: WindowParts) -> None:
        super().__init__(window)
        self.window, self.state, self.ui, self.parts = window, state, ui, parts
        #: The projects whose question was closed with no choice. They are asked about after a restart.
        self.dismissed: frozenset[str] = frozenset()
        self.dialog: QuestionDialog | None = None

    # ------------------------------------------------------------------ the question

    def ask(self) -> None:
        """Ask about each matched project that has no kept choice, one pop-up at a time.

        A pop-up belongs to the workspace it was raised for. ``retire`` closes
        it when another load starts; that load asks again when it ends.
        """

        if self.dialog is None and not (self.parts.loading.closed or self.state.loading.loading_task_active):
            self.show_question(open_questions(self.state.review.workspace, self.dismissed), 0)

    def show_question(self, matches: tuple[StackMatch, ...], index: int) -> None:
        if index >= len(matches):
            return
        dialog = QuestionDialog(stack_prompt(matches[index]), (index + 1, len(matches)), self.window)
        self.dialog = dialog

        def answered(_result: int) -> None:
            if self.dialog is not dialog:
                return  # retired
            self.dialog = None
            dialog.deleteLater()
            if not self.still_open(matches[index]):
                self.ask()  # The links changed under the pop-up: ask about what they are now.
                return
            self.answer(matches[index], dialog.selection)
            self.show_question(matches, index + 1)

        dialog.finished.connect(answered)
        # Not ``exec``: a load can then retire the pop-up, and no event loop nests.
        dialog.open()

    def answer(self, match: StackMatch, choice: object) -> None:
        if isinstance(choice, StackChoice):
            self.choose(match.path, choice)
        else:
            self.dismissed |= {match.source_id}

    def still_open(self, match: StackMatch) -> bool:
        """Whether the workspace is still as the question described it."""

        source = self.state.review.workspace.processing_source(match.source_id)
        return source is not None and stack_match(self.state.review.workspace, source) == match

    def retire(self) -> None:
        dialog, self.dialog = self.dialog, None
        if dialog is not None:
            dialog.done(QDialog.DialogCode.Rejected)
            dialog.deleteLater()

    # -------------------------------------------------------------------- the choice

    def change(self, source_id: str, change: SelectionChange[StackChoice]) -> None:
        """Apply a "Change" item. "Select again at next load" forgets the choice, so that the load asks."""

        source = self.state.review.workspace.processing_source(source_id)
        if source is None:
            return
        if change.selection is None:
            self.dismissed -= {source_id}
        self.choose(source.path, change.selection)

    def choose(self, path: Path, choice: StackChoice | None) -> None:
        """Keep ``choice`` for the project at ``path`` (in the app's settings, never in the project)."""

        settings = self.state.review.settings
        keep_stack_choice(settings, path, choice)
        self.state.review.save_settings(settings)
        self.install()

    def install(self) -> None:
        """Show the kept choices: a new workspace revision, with no folder read again."""

        if self.parts.loading.closed:
            return
        if self.state.loading.loading_task_active or self.parts.viewers.scope_preparation.running is not None:
            QTimer.singleShot(30, self.window, self.install)
            return
        choices = stack_choices(self.state.review.settings)
        if self.state.review.workspace.stack_choices == choices:
            return
        described = self.parts.context_panel.described_item
        self.parts.loading.publish_revision(self.state.review.workspace.with_stack_choices(choices))
        if self.parts.context_panel.shows_scope():
            self.parts.context.sync_context_panel_to_active_scope()
        elif isinstance(described, TiltSeries):
            self.parts.context.set_context(described.name, described)

    # ----------------------------------------------------------------- Context lines

    def series_line(self, index: int, text: str) -> QWidget | None:
        """The first line under "Session tilt series" in a stack's Context, as a link to that series."""

        if index or self.described_series() is None:
            return None
        return line_row(line_link(text, "Open the session tilt series", self.open_series))[0]

    def described_series(self) -> TiltSeries | None:
        stack = self.parts.context_panel.described_item
        return self.state.review.workspace.series_of_stack(stack) if isinstance(stack, ProjectStack) else None

    def stack_line(self, index: int, text: str) -> QWidget | None:
        """A line under "Project stack" in a session series' Context: the project, and its "Change" menu."""

        if (stack := self.described_stack(index)) is None:
            return None
        if self.state.review.workspace.stack_shown(stack):
            row, layout = line_row(line_link(text, "Open the project stack", lambda: self.open_stack(index)))
        else:
            row, layout = line_row(text_label(text, self.window))
        layout.addWidget(change_menu_button(
            row, lambda: self.changes_for(index), f"Change the tilt series to show for {stack.source_name}",
            lambda change: self.change_line(index, change)), 0, Qt.AlignmentFlag.AlignTop)
        return row

    # The panel keeps a row while its text stays the same, so the actions ask
    # which item is described now, and never hold the item they were made for.
    def described_stack(self, index: int) -> ProjectStack | None:
        series = self.parts.context_panel.described_item
        if not isinstance(series, TiltSeries):
            return None
        stacks = self.state.review.workspace.stacks_of_series(series)
        return stacks[index] if index < len(stacks) else None

    def changes_for(self, index: int) -> tuple[SelectionChange[StackChoice], ...]:
        stack = self.described_stack(index)
        return stack_changes(self.state.review.workspace.stack_choices.get(stack.source_id)) if stack is not None else ()

    def change_line(self, index: int, change: SelectionChange[StackChoice]) -> None:
        if (stack := self.described_stack(index)) is not None:
            self.change(stack.source_id, change)

    # Both go through the one navigation executor, which takes the scope from
    # ``NavigationContext.context_for_object`` (P9.4, CC5).
    def open_series(self) -> None:
        if (series := self.described_series()) is not None:
            self.parts.navigation.open_resolved_destination(
                series, message=f"Opened linked {entity_display_label_singular(TabKey.TILT_SERIES)} {series.name}.")

    def open_stack(self, index: int) -> None:
        if (stack := self.described_stack(index)) is not None:
            self.parts.navigation.open_resolved_destination(stack, message=f"Opened project stack {stack.name}.")

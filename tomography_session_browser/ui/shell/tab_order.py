"""The window's Tab order follows the screen (polish batch 10, J1).

Left to right, top to bottom: the project panel (filter, tree), the tab bar, the
page (Go to, image, Overlays, the zoom stack, ...), the list column (segments,
filter, list), then the side column (Image settings, Context and its copy
buttons). Qt's focus chain follows creation and reparenting order, so a panel
built first or moved into a drawer came first; the copy buttons, built per
selection, came last. Here the regions are put in screen order and each keeps
Qt's own chain order inside it, so a widget built later still lands in its
region. The toolbar takes no Tab focus, as on Windows; its keys stay.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget

#: A widget property naming a group that Tab passes as one stop (the zoom stack);
#: arrow keys move inside it (``step_in_group``).
TAB_GROUP = "tabGroup"


def tab_stops(window: QWidget) -> list[QWidget]:
    """The widgets Tab can reach in ``window``, in Qt's focus-chain order."""

    stops: list[QWidget] = []
    widget = window.nextInFocusChain()
    while widget is not None and widget is not window and len(stops) < 10_000:
        if _reachable(widget, window):
            stops.append(widget)
        widget = widget.nextInFocusChain()
    return stops


def _reachable(widget: QWidget, window: QWidget) -> bool:
    # Unbound: some widgets keep a ``window`` attribute that hides the method.
    if QWidget.window(widget) is not window:
        return False
    if not widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
        return False
    if not (widget.isVisible() and widget.isEnabled()):
        return False
    if widget.focusProxy() is not None:
        return False
    # An exclusive group is one stop, its checked button; arrow keys move inside it.
    if isinstance(widget, QAbstractButton) and widget.group() is not None and widget.group().exclusive():
        checked = widget.group().checkedButton()
        return checked is None or checked is widget
    return True


def in_screen_order(stops: Sequence[QWidget], regions: Sequence[QWidget | None]) -> list[QWidget]:
    """``stops`` with the regions in screen order; a widget in no region stays after the one before it."""

    def depth(widget: QWidget) -> int:
        count = 0
        while (widget := widget.parentWidget()) is not None:
            count += 1
        return count

    def region(widget: QWidget) -> int | None:
        # The innermost region that holds it: the tab bar sits inside the tab widget.
        holding = [(depth(area), index) for index, area in enumerate(regions)
                   if area is not None and (widget is area or area.isAncestorOf(widget))]
        return max(holding)[1] if holding else None

    ranked: list[tuple[int, int, QWidget]] = []
    current = 0
    for position, widget in enumerate(stops):
        found = region(widget)
        current = found if found is not None else current
        ranked.append((current, position, widget))
    return [widget for _rank, _position, widget in sorted(ranked, key=lambda item: item[:2])]


def one_stop_a_group(stops: Sequence[QWidget], focus: QWidget | None) -> list[QWidget]:
    """Each ``TAB_GROUP`` as one stop: the focused member, else the group's first reachable one."""

    groups: dict[str, QWidget] = {}
    for widget in stops:
        group = widget.property(TAB_GROUP)
        if group and (group not in groups or widget is focus):
            groups[group] = widget
    return [widget for widget in stops if not widget.property(TAB_GROUP) or groups[widget.property(TAB_GROUP)] is widget]


def step_in_group(members: Sequence[QWidget], forward: bool) -> None:
    """Up or Down inside a group: focus the next enabled, shown member, stopping at the ends."""

    shown = [member for member in members if member.isVisible() and member.isEnabled()]
    focus = QApplication.focusWidget()
    if focus not in shown:
        return
    index = shown.index(focus) + (1 if forward else -1)
    if 0 <= index < len(shown):
        shown[index].setFocus(Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)


def move_focus(window: QWidget, regions: Callable[[], Sequence[QWidget | None]], forward: bool) -> bool:
    """Move focus one stop in screen order; False leaves the move to Qt."""

    focus = QApplication.focusWidget()
    # Qt also calls this from hide() and setEnabled(False) while the focused widget
    # goes away; the focus chain is then changing, and walking it from Python
    # reaches widgets mid-change (a crash). Those moves stay Qt's.
    if focus is None or not (focus.isVisible() and focus.isEnabled()) or QWidget.window(focus) is not window:
        return False
    order = one_stop_a_group(in_screen_order(tab_stops(window), regions()), focus)
    if focus not in order:
        return False
    index = order.index(focus)
    target = order[(index + (1 if forward else -1)) % len(order)]
    target.setFocus(Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)
    return True

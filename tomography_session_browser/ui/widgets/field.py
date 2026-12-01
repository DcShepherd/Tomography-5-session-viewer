"""One field pattern (polish plan batch 6, Q-DL-7, I8).

A text field is 32 px high with a 12 px text inset (QSS ``fieldPattern``), shows
a clear button while it has text, and a search field starts with a 16 px search
icon. Help search, "Find a tag", "# Add a tag" and the list filters use it.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLineEdit

from tomography_session_browser.ui.icons import THEMED_ICON_PROPERTY, themed_icon

#: The QSS property that gives a field the shared height, inset and radius.
FIELD_PROPERTY = "fieldPattern"


def style_field(field: QLineEdit, *, search: bool = False) -> QLineEdit:
    """Give ``field`` the shared field pattern; ``search`` adds the leading search icon."""

    field.setProperty(FIELD_PROPERTY, True)
    field.setClearButtonEnabled(True)
    if search:
        action = field.addAction(themed_icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        # Decoration only: the field's own name says what it searches.
        action.setProperty(THEMED_ICON_PROPERTY, "search")
        action.setObjectName("fieldSearchIcon")
    return field

"""One format for a key in a tooltip: "Save the view as an image (Ctrl+S)" (Q-DL-2).

One space, parentheses, and the platform's own key names (``NativeText``:
"Ctrl+S" on Windows and Linux, "⌘S" on macOS). With two keys, "Ctrl+M or
Esc". A tooltip of two or more sentences has the key after the first one,
because the key belongs to the action: "Lock the pivot (Ctrl+L). When
unlocked, a double-click moves it." Menus do not use this; a menu shows the
key in its own shortcut column.
"""

import re

from PySide6.QtGui import QKeySequence

KeyLike = str | QKeySequence | QKeySequence.StandardKey

#: The full stop that ends the first sentence of a text of several sentences.
_FIRST_SENTENCE_END = re.compile(r"\.(?=\s+[A-Z0-9“\"'(])")


def key_text(*keys: KeyLike) -> str:
    """Each key in the platform's own names, joined with " or "; "" when none is bound."""

    names = (QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText) for key in keys)
    return " or ".join(name for name in names if name)


def with_key(text: str, *keys: KeyLike) -> str:
    """``text`` with its key in parentheses, after the first sentence; ``text`` when no key is bound."""

    shown = key_text(*keys)
    if not shown:
        return text
    hint = f" ({shown})"
    end = _FIRST_SENTENCE_END.search(text)
    if end is None and text.endswith(".") and not text.endswith(".."):
        return text[:-1] + hint + "."
    return text + hint if end is None else text[:end.start()] + hint + text[end.start():]

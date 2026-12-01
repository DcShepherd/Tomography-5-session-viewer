"""The one key that puts the caret in the current filter (D12, Batch 4c).

The window's action and every filter's tooltip read it from here, so the
tooltip cannot name a key that the action does not use. The tooltip format
is ``ui.shortcut_text.with_key``.
"""

FILTER_KEY = "Ctrl+F"
FILTER_ACTION_TEXT = "Filter the current list"
FILTER_HELP_ID = "shell.filter.focus"

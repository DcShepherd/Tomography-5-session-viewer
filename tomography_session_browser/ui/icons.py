"""Theme-aware icon loader.

Loads monochrome SVGs from ``assets/icons/`` and recolours them on the fly to
match the active theme so the same set of files works on both light and dark
backgrounds. The SVGs use ``stroke="currentColor"``; we substitute the literal
colour string before handing the result to a ``QSvgRenderer`` and rasterise it
to a ``QPixmap`` at the requested size.

Kept deliberately small — there is no caching dance beyond a per-(name, color,
size) ``QPixmap`` cache, and no exotic icon engine.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from math import ceil
from typing import Final

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QLineEdit, QWidget

from tomography_session_browser.presentation.design_tokens import DARK_PALETTE, ICON_STANDARD

_ICON_DIR: Final[Path] = Path(__file__).resolve().parent.parent / "assets" / "icons"
_DEFAULT_SIZE: Final[int] = ICON_STANDARD
_DEFAULT_COLOR: str = DARK_PALETTE.icon

_pixmap_cache: dict[tuple[str, str, int, float], QPixmap] = {}


@lru_cache(maxsize=128)
def _svg_source(name: str) -> str:
    """The SVG text of icon ``name``, read once per name.

    Each icon is drawn in up to five pixel densities and two colours, and
    each drawing read the file again. Owner: this module. Key: the icon name.
    Bound: 128 names (the package ships about 50). The icons are package
    files that do not change while the app runs, so nothing invalidates it.
    """

    svg_path = _ICON_DIR / f"{name}.svg"
    return svg_path.read_text(encoding="utf-8") if svg_path.exists() else _missing_svg()


def icon_size(size: int) -> QSize:
    """A square icon size from the named set (``design_tokens.ICON_*``)."""

    return QSize(size, size)


#: A button whose icon follows the theme names it here (``set_themed_icon``).
THEMED_ICON_PROPERTY: Final[str] = "themedIcon"


def set_themed_icon(button: QAbstractButton, name: str, size: int = ICON_STANDARD) -> None:
    """Give ``button`` the icon ``name``; ``refresh_themed_icons`` redraws it on a theme switch.

    The caller sets the icon size (``setIconSize(icon_size(ICON_*))``).
    """

    button.setProperty(THEMED_ICON_PROPERTY, name)
    button.setIcon(themed_icon(name, size=size))


def refresh_themed_icons(root: QWidget) -> None:
    """Redraw, in the current theme's icon colour, every ``set_themed_icon`` button under ``root``,
    and every field icon ``ui.widgets.field`` named."""

    for button in root.findChildren(QAbstractButton):
        name = button.property(THEMED_ICON_PROPERTY)
        if name:
            button.setIcon(themed_icon(str(name), size=button.iconSize().width()))
    for field in root.findChildren(QLineEdit):
        for action in field.actions():
            name = action.property(THEMED_ICON_PROPERTY)
            if name:
                action.setIcon(themed_icon(str(name)))


def themed_icon(name: str, *, color: str | None = None, size: int = _DEFAULT_SIZE) -> QIcon:
    """Return a ``QIcon`` for ``assets/icons/<name>.svg`` recoloured to ``color``."""

    icon_color = color or _DEFAULT_COLOR
    icon = QIcon()
    for dpr in (1.0, 1.25, 1.5, 2.0, 3.0):
        pixmap = _themed_pixmap(name, icon_color, size, dpr)
        icon.addPixmap(pixmap, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(pixmap, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(pixmap, QIcon.Mode.Selected, QIcon.State.Off)
    return icon


def set_default_icon_color(color: str) -> None:
    """Update the colour used when no explicit ``color`` is passed.

    Called when the active theme changes so freshly built icons match the new
    palette. Already-rendered ``QIcon`` instances are not re-coloured — call
    sites that need a refresh should rebuild their actions.
    """

    global _DEFAULT_COLOR  # noqa: PLW0603 — module-level palette state
    _DEFAULT_COLOR = color


def _themed_pixmap(name: str, color: str, size: int, dpr: float) -> QPixmap:
    cached = _pixmap_cache.get((name, color, size, dpr))
    if cached is not None:
        return cached

    coloured = _svg_source(name).replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(coloured.encode("utf-8")))

    physical_size = max(1, ceil(size * dpr))
    pixmap = QPixmap(QSize(physical_size, physical_size))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter, QRectF(0, 0, size, size))
    finally:
        painter.end()

    _pixmap_cache[(name, color, size, dpr)] = pixmap
    return pixmap


def undrawn_in(color: str, *, drawn_in: str) -> list[tuple[str, int, float]]:
    """Icons drawn so far in ``drawn_in`` but not yet in ``color``.

    The first switch to a theme drew every toolbar, tab and tree icon anew in
    the new theme's icon colour, five pixel densities each: ~150 ms of the
    switch. Drawing them while the app is idle takes that off the switch.
    """

    drawn = {(name, size, dpr) for name, drawn_color, size, dpr in _pixmap_cache if drawn_color == drawn_in}
    return sorted(key for key in drawn if (key[0], color, key[1], key[2]) not in _pixmap_cache)


def draw_in_advance(color: str, keys: list[tuple[str, int, float]]) -> None:
    for name, size, dpr in keys:
        _themed_pixmap(name, color, size, dpr)


def _missing_svg() -> str:
    # Diamond placeholder so a typo in an icon name is visible at a glance
    # rather than silently rendering nothing.
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">'
        '<polygon points="12 2 22 12 12 22 2 12"/></svg>'
    )

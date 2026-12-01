"""Canvas chrome: the controls floating over the image, and the Overlays panel.

A fragment of the application's QSS template, filled in with the palette
and tokens by ``ui.stylesheet.build_stylesheet``. Fragments are joined in
the order listed in ``ui.stylesheets.__init__``: QSS precedence depends on
it, so a rule moves only together with the ones it overrides.
"""

TEMPLATE = """\
/* ---------------------------------------------------------------------
   Canvas chrome: the controls floating over the image. The canvas is
   near-black in both themes, so these take the ``canvas_*`` colours
   (``CANVAS_CHROME``, the dark palette) in both, like the painted Atlas
   legend and cluster popup beside them.
   --------------------------------------------------------------------- */

/* Floating over the canvas, so it shares the floating-control size (32 px):
   22 px of content, 4 px padding and a 1 px border on each side. */
QPushButton#viewerToolButton {{
    background: {canvas_surface};
    border: 1px solid {canvas_border_strong};
    border-radius: {radius_card}px;
    color: {canvas_text};
    min-width: 34px;
    min-height: 22px;
    padding: 4px 10px;
    font-weight: 600;
}}

/* Icon-only Overlays in a narrow canvas: a 32 px square, 30 px of content
   and a 1 px border on each side. */
QPushButton#viewerToolButton[compact="true"] {{
    min-width: 30px;
    padding: 4px 0;
}}

QPushButton#viewerToolButton:hover {{
    background: {canvas_surface_alt};
    border-color: {canvas_accent_line};
    color: {canvas_text_strong};
}}

QPushButton#viewerToolButton:checked {{
    background: {canvas_primary_fill};
    border-color: {canvas_primary_fill};
    color: {canvas_primary_text};
}}

QPushButton#viewerToolButton:checked:hover {{
    background: {canvas_primary_fill_hover};
    border-color: {canvas_primary_fill_hover};
    color: {canvas_primary_text};
}}

QPushButton#viewerZoomButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {radius_control}px;
    color: {canvas_text};
    font-weight: 700;
    min-width: 30px;
    min-height: 30px;
    padding: 0;
    text-align: center;
}}

QFrame#viewerControlDivider {{
    background: {canvas_border};
    border: 0;
}}

QPushButton#viewerZoomButton:hover {{
    background: {canvas_surface_alt};
    color: {canvas_text_strong};
}}

/* Rounded as the shell is, so no square corner of this border shows past the
   curve; the shell's ``CanvasFrame`` paints the visible edge over it, since
   the square viewport covers this border's own arc. */
QGraphicsView#viewerCanvas {{
    border: 1px solid transparent;
    border-radius: {radius_card}px;
}}

/* With a band under it the image has no edge of its own there: a transparent
   border showed the page as a light line, and the focus colour a second one. */
QGraphicsView#viewerCanvas[banded="true"] {{
    border-color: {canvas_canvas};
    border-bottom-left-radius: 0;
    border-bottom-right-radius: 0;
}}

QWidget#viewerCanvasShell[banded="true"] {{
    background: {canvas_canvas};
    border: 0;
}}

QWidget#viewerOverlayPanel,
QWidget#viewerZoomPanel,
QLabel#viewerImageBadge {{
    background: {canvas_surface};
    border: 1px solid {canvas_border_strong};
    border-radius: {radius_card}px;
}}

QWidget#viewerOverlayPanel {{
    padding: 2px;
}}

/* The Overlays panel's own controls, on the canvas surface. */
QWidget#viewerOverlayPanel QCheckBox {{
    color: {canvas_text_muted};
}}

QWidget#viewerOverlayPanel QCheckBox:hover {{
    color: {canvas_text};
}}

/* The presets under Show: the panel's main choice, so in the full text colour. */
QWidget#viewerOverlayPanel QRadioButton#viewerOverlayPreset {{
    color: {canvas_text};
}}

/* The preset radios: the accent ring and dot, not the desktop's accent (polish batch 8, D8). */
QWidget#viewerOverlayPanel QRadioButton#viewerOverlayPreset::indicator {{
    width: 10px;
    height: 10px;
    border: 1px solid {canvas_control_border}; /* 3:1 on the panel */
    border-radius: 6px; /* pill */
    background: {canvas_surface};
}}

QWidget#viewerOverlayPanel QRadioButton#viewerOverlayPreset::indicator:checked {{
    border-color: {canvas_accent};
    image: url("{canvas_radio_dot_icon}");
}}

QWidget#viewerOverlayPanel QRadioButton#viewerOverlayPreset::indicator:disabled {{
    border-color: {canvas_border};
    background: {canvas_surface_alt};
}}

QWidget#viewerOverlayPanel QCheckBox::indicator {{
    border: 1px solid {canvas_border_strong};
    background: {canvas_surface};
}}

QWidget#viewerOverlayPanel QCheckBox::indicator:checked {{
    background: {canvas_accent};
    border-color: {canvas_accent};
    image: url("{canvas_check_icon}");
}}

QWidget#viewerOverlayPanel QCheckBox::indicator:disabled {{
    background: {canvas_surface_alt};
    border-color: {canvas_border};
}}

/* A row that sets several layers which do not agree shows a dash, not a tick:
   it is neither on nor off, and the shape says so without colour. */
QWidget#viewerOverlayPanel QCheckBox::indicator:indeterminate {{
    background: {canvas_accent};
    border-color: {canvas_accent};
    image: url("{canvas_dash_icon}");
}}

QWidget#viewerOverlayPanel QWidget#viewerOverlayBody,
QWidget#viewerOverlayPanel QWidget#viewerOverlayRow {{
    background: transparent;
}}

QWidget#viewerOverlayPanel QLabel#viewerOverlaySectionTitle {{
    color: {canvas_text_muted};
    font-size: {type_caption}pt;
    font-weight: 600;
    padding: 6px 0 0 0;
}}

/* The line under a row's label: how the layer behaves, or why it is not there. */
QWidget#viewerOverlayPanel QLabel#viewerOverlayHint {{
    color: {canvas_text_muted};
    font-size: {type_caption}pt;
}}

QWidget#viewerOverlayPanel QPushButton {{
    background: {canvas_surface};
    border: 1px solid {canvas_control_border};
    color: {canvas_text};
}}

QWidget#viewerOverlayPanel QPushButton:hover {{
    background: {canvas_surface_alt};
    border-color: {canvas_accent_line};
}}

QWidget#viewerOverlayPanel QScrollBar:vertical {{
    background: {canvas_panel};
}}

QWidget#viewerOverlayPanel QScrollBar::handle:vertical {{
    background: {canvas_scroll_thumb};
}}

/* The canvas's own scroll bars (a zoomed image) take the canvas colours in
   both themes, as the zoom stack and the badges do (J14). */
QGraphicsView#viewerCanvas QScrollBar:vertical,
QGraphicsView#viewerCanvas QScrollBar:horizontal,
QGraphicsView#viewerCanvas::corner {{
    background: {canvas_panel};
}}

QGraphicsView#viewerCanvas QScrollBar::handle:vertical,
QGraphicsView#viewerCanvas QScrollBar::handle:horizontal {{
    background: {canvas_scroll_thumb};
}}

QGraphicsView#viewerCanvas QScrollBar::handle:vertical:hover,
QGraphicsView#viewerCanvas QScrollBar::handle:horizontal:hover {{
    background: {canvas_text_muted};
}}

/* The Atlas Positions card above the scale bar: the same surface as the panel. */
QFrame#positionsCard {{
    background: {canvas_surface};
    border: 1px solid {canvas_border_strong};
    border-radius: {radius_card}px;
}}

QFrame#positionsCard QLabel#positionsCardTitle,
QFrame#positionsCard QLabel#positionsCardLabel {{
    color: {canvas_text};
    background: transparent;
}}

QFrame#positionsCard QLabel#positionsCardCount {{
    color: {canvas_text_muted};
    background: transparent;
}}

QFrame#positionsCard QFrame#positionsCardRule {{
    background: {canvas_border_strong};
    border: none;
    margin: 0 12px;
}}

/* The header pill (plan C2): the left half opens and closes the card, the right
   half is Colour by. Each half sits 4 px inside the card, so its outer corners
   are the card radius minus 4 (radius_control), and the corners at the divider
   are radius_badge. Open, the bottom corners no longer meet the card's corners,
   so they become radius_badge too. */
QFrame#positionsCard QPushButton#positionsCardToggle,
QFrame#positionsCard QPushButton#positionsCardColour {{
    background: transparent;
    border: 1px solid transparent;
    padding: 0;
    min-height: 0;
    color: {canvas_text};
}}

QFrame#positionsCard QPushButton#positionsCardToggle {{
    border-top-left-radius: {radius_control}px;
    border-bottom-left-radius: {radius_control}px;
    border-top-right-radius: {radius_badge}px;
    border-bottom-right-radius: {radius_badge}px;
}}

QFrame#positionsCard QPushButton#positionsCardToggle[alone="true"] {{
    border-top-right-radius: {radius_control}px;
    border-bottom-right-radius: {radius_control}px;
}}

QFrame#positionsCard QPushButton#positionsCardToggle[open="true"] {{
    border-bottom-left-radius: {radius_badge}px;
    border-bottom-right-radius: {radius_badge}px;
}}

QFrame#positionsCard QPushButton#positionsCardColour {{
    border-top-left-radius: {radius_badge}px;
    border-bottom-left-radius: {radius_badge}px;
    border-top-right-radius: {radius_control}px;
    border-bottom-right-radius: {radius_control}px;
}}

QFrame#positionsCard QPushButton#positionsCardColour[open="true"] {{
    border-bottom-right-radius: {radius_badge}px;
}}

QFrame#positionsCard QPushButton#positionsCardToggle:hover,
QFrame#positionsCard QPushButton#positionsCardColour:hover,
QFrame#positionsCard QPushButton#positionsCardToggle:pressed,
QFrame#positionsCard QPushButton#positionsCardColour:pressed {{
    background: {canvas_surface_alt};
}}

QFrame#positionsCard QLabel#positionsCardColourText {{
    color: {canvas_text};
    background: transparent;
}}

QFrame#positionsCard QFrame#positionsCardDivider {{
    background: {canvas_border_strong};
    border: none;
}}

QFrame#positionsCard QPushButton#positionsCardFrom {{
    background: {canvas_surface};
    border: 1px solid {canvas_control_border};
    color: {canvas_text};
    padding: 3px 8px;
    text-align: left;
}}

QFrame#positionsCard QPushButton#positionsCardFrom:hover {{
    background: {canvas_surface_alt};
    border-color: {canvas_accent_line};
}}

/* Why a colour mode returned to Status, for a moment. */
QFrame#positionsCard QLabel#positionsCardNotice {{
    color: {canvas_text_muted};
    background: transparent;
}}

/* Stands in for the card while a collection is hidden and the card is not open. */
QPushButton#positionsFromChip {{
    background: {canvas_surface};
    border: 1px solid {canvas_border_strong};
    border-radius: {radius_card}px;
    color: {canvas_text};
    padding: 4px 10px;
}}

QPushButton#positionsFromChip:hover {{
    background: {canvas_surface_alt};
    border-color: {canvas_accent_line};
}}

QLabel#viewerImageBadge {{
    color: {canvas_text};
    padding: 6px 10px;
    font-family: {mono_font};
    font-size: {type_caption}pt;
}}

/* No min-width here: the viewer fixes this label's size in code, and a width
   rule would undo that on every polish, letting each zoom step re-lay out the
   whole window (plan F5.1). */
QLabel#viewerZoomLabel {{
    color: {canvas_text_muted};
    font-family: {mono_font};
    font-size: {type_caption}pt;
    padding: 0;
}}

/* A band joined to the bottom of an image: the Tomograms planes, the tilt
   series frames. */
QWidget[canvasBand="true"] {{
    background: {canvas_background};
    border-top: 1px solid {canvas_border};
    border-bottom-left-radius: {radius_card}px;
    border-bottom-right-radius: {radius_card}px;
}}

/* End of canvas chrome. */

"""

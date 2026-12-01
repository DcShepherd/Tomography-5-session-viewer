"""The Linked strip, toggles and ticks, inputs, headers, keyboard focus and the viewer's provenance line.

A fragment of the application's QSS template, filled in with the palette
and tokens by ``ui.stylesheet.build_stylesheet``. Fragments are joined in
the order listed in ``ui.stylesheets.__init__``: QSS precedence depends on
it, so a rule moves only together with the ones it overrides.
"""

TEMPLATE = """\
/* The Linked strip (harmonisation B1): jumps as compact links on their own
   row, the item shown in its place. An unavailable jump keeps its place,
   dashed and muted; the context header says why. */
QPushButton#viewerNavButton {{
    min-height: {control_inner}px;
    padding: 0 10px;
    font-weight: 500;
}}

QPushButton#viewerNavButton:disabled {{
    background: transparent;
    border-style: dashed;
    border-color: {border_strong};
    color: {text_muted};
}}

QLabel#viewerLinkedHere {{
    background: {accent_soft};
    border-radius: {radius_control}px;
    color: {text_strong};
    padding: 3px 10px;
    font-weight: 600;
}}

QLabel#viewerLinkedSeparator {{
    color: {text_muted};
    padding: 0 2px;
}}

QLabel#imageExportPreview {{
    background: {canvas};
    border: 1px solid {border_strong};
    border-radius: {radius_card}px;
    padding: 6px;
}}

QCheckBox {{
    color: {text_muted};
    spacing: 6px;
}}

QCheckBox:hover {{
    color: {text};
}}

QCheckBox::indicator,
QTableView#bulkPixelTable::indicator,
QListWidget#contactSheetCaptures::indicator,
QTreeWidget#reportScopeTree::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {border_strong};
    border-radius: {radius_badge}px;
    background: {surface};
}}

/* Checked state carries a tick, not just a fill. Colour alone left "checked"
   and "unchecked" differing only in lightness, which is indistinguishable in
   grayscale and unreliable for colour-vision deficiency. */
QCheckBox::indicator:checked,
QTableView#bulkPixelTable::indicator:checked,
QListWidget#contactSheetCaptures::indicator:checked,
QTreeWidget#reportScopeTree::indicator:checked {{
    background: {accent};
    border-color: {accent};
    image: url("{check_icon}");
}}

QCheckBox::indicator:disabled,
QTableView#bulkPixelTable::indicator:disabled,
QTreeWidget#reportScopeTree::indicator:disabled {{
    background: {surface_alt};
    border-color: {border};
}}

/* The report tree's group rows are partly ticked when only some members are. */
QCheckBox::indicator:indeterminate,
QTreeWidget#reportScopeTree::indicator:indeterminate {{
    background: {accent};
    border-color: {accent};
    image: url("{dash_icon}");
}}

QTabBar::tab:hover:!selected {{
    background: {surface_alt};
    color: {text};
}}

QTabBar::tab:disabled {{
    color: {text_muted};
    background: {background};
}}

QDockWidget {{
    titlebar-close-icon: none;
    titlebar-normal-icon: none;
    color: {text_muted};
    font-weight: 600;
}}

QDockWidget::title {{
    background: {surface};
    border: 1px solid {border};
    padding: 7px 8px;
    text-align: left;
}}

QTreeWidget,
QPlainTextEdit,
QLineEdit {{
    background: {surface};
    border: 1px solid {border};
    border-radius: {radius_card}px;
    color: {text};
    selection-background-color: {selection};
    selection-color: {selection_text};
}}

/* An input is a control, not a panel. */
QLineEdit {{
    border-radius: {radius_control}px;
}}

QTreeWidget {{
    alternate-background-color: {surface_alt};
    outline: 0;
    padding: 3px;
}}

QTreeWidget::item {{
    min-height: 24px;
    border-radius: {radius_control}px;
    padding: 3px 5px;
}}

QTreeWidget::item:hover {{
    background: {surface_alt};
}}

/* The selection fill is at least 1.3:1 against the panel in both palettes,
   which marks the selected row of the viewer and Tomograms lists and the
   project tree on its own (D9 V3.4, N1). The project tree's cross-view
   highlight adds a strong leading bar, which cannot live here: ``::item``
   rules apply per column, so a ``border-left`` paints one arc per column.
   ``ui.list_decorations.paint_selection_marker`` draws it from the tree's
   delegate, which can see the column index. */
QTreeWidget::item:selected {{
    background: {selection};
    color: {selection_text};
}}

/* Table and tree headers were never styled, so the report-scope dialog and
   the search-map detail table rendered a platform-grey header bar against
   themed chrome. */
QHeaderView {{
    background: {surface_alt};
    border: 0;
}}

QHeaderView::section {{
    background: {surface_alt};
    color: {text_muted};
    border: 0;
    border-bottom: 1px solid {border};
    border-right: 1px solid {border};
    padding: 6px 8px;
    font-weight: 600;
}}

QHeaderView::section:last {{
    border-right: 0;
}}

QHeaderView::section:hover {{
    color: {text};
    background: {surface_hi};
}}

/* Keyboard focus is one painted ring for the whole app
   (``ui.widgets.focus_ring``, polish plan batch 3): no rule recolours a control
   on :focus, and the native focus rectangle stays off. */
QPushButton:focus,
QToolButton:focus,
QCheckBox:focus,
QLineEdit:focus,
QSlider:focus,
QGraphicsView:focus,
QTreeWidget:focus,
QTableView:focus,
QPlainTextEdit:focus {{
    outline: 0;
}}

QScrollArea {{
    background: transparent;
    border: 0;
}}

QScrollBar:vertical {{
    background: {panel};
    border: 0;
    width: 11px;
    margin: 0;
}}

QScrollBar:horizontal {{
    background: {panel};
    border: 0;
    height: 11px;
    margin: 0;
}}

QScrollBar::handle:vertical,
QScrollBar::handle:horizontal {{
    background: {scroll_thumb};
    border-radius: 5px; /* pill */
    min-height: 28px;
    min-width: 28px;
}}

QScrollBar::handle:vertical:hover,
QScrollBar::handle:horizontal:hover {{
    background: {text_muted};
}}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {{
    width: 0;
    height: 0;
    border: 0;
    background: transparent;
}}

QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical,
QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {{
    background: transparent;
}}

QPlainTextEdit {{
    font-family: {mono_font};
    font-size: {type_body}pt;
    line-height: 140%;
    padding: 8px;
}}

/* The provenance line under the canvas (harmonisation A3): a caption, not
   a box. A fallback, an unreadable MRC or parse warnings take a tone; the
   tone rules are ``_viewer_status_rules``. */
QLabel#viewerStatus {{
    color: {text_muted};
    background: transparent;
    border: 0;
    padding: 2px 4px;
    font-size: {type_caption}pt;
}}

/* The frame readout in the band under the image, on canvas chrome. */
QLabel#frameLabel {{
    color: {canvas_text};
    background: transparent;
    border: 0;
    padding: 0;
    font-family: {mono_font};
    font-size: {type_body}pt;
}}

/* Under the readout: the band's line of exceptions. */
QWidget#viewerFrameBand QLabel#viewerStatus {{
    padding: 0;
}}

/* The frame that a click on the ruler selects. */
QLabel#frameTip {{
    background: {canvas_surface};
    border: 1px solid {canvas_border_strong};
    border-radius: {radius_control}px;
    color: {canvas_text_strong};
    font-family: {mono_font};
    font-size: {type_body}pt;
}}

"""

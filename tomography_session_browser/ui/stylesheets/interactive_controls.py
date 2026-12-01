"""Interactive cards, filter buttons, segmented control, tree and tab bar, and context callouts.

A fragment of the application's QSS template, filled in with the palette
and tokens by ``ui.stylesheet.build_stylesheet``. Fragments are joined in
the order listed in ``ui.stylesheets.__init__``: QSS precedence depends on
it, so a rule moves only together with the ones it overrides.
"""

TEMPLATE = """\
/* CardFrame paints optional hover/press feedback; metric cards stay inert. */
QFrame#dashboardCard[cardEmpty="true"] {{
    color: {text_muted};
}}

QWidget#projectBadgeLegend {{
    color: {text_muted};
    font-size: {type_caption}pt;
}}

QWidget#contextHeader {{
    background: {surface};
    border-bottom: 1px solid {border};
}}

QLabel#contextScope {{
    color: {text_strong};
    font-size: {type_body}pt;
    font-weight: 600;
}}

QLabel#contextCrumbs {{
    color: {text};
    font-size: {type_body}pt;
}}

QLabel#contextNotes,
QLabel#viewerLinkedReason {{
    color: {text_muted};
    font-size: {type_caption}pt;
}}

QPushButton#contextClearFilter:hover {{
    color: {link_text_hover};
    text-decoration: underline;
}}

QLabel#screenTitle {{
    color: {text_strong};
    font-size: {type_display}pt;
    font-weight: 600;
}}

QLabel#viewerTitle {{
    color: {text_strong};
    font-size: {type_heading}pt;
    font-weight: 600;
}}

QLabel#sampleCount {{
    color: {text_muted};
    font-size: {type_caption}pt;
}}

/* Cascadia Mono's ascent ends at the top of Å and bold goes past it, so a
   label of exactly one line cut the ring; 1px keeps it whole. */
QLabel#healthValue {{
    color: {text_strong};
    font-family: {mono_font};
    font-size: {type_title}pt;
    font-weight: 700;
    padding-top: 1px;
}}

/* Context absence states are explanations rather than measured numbers. */
QLabel#healthValue[valueState="not_recorded"],
QLabel#healthValue[valueState="unresolved"],
QLabel#healthValue[valueState="absent"],
QLabel#healthValue[valueState="ambiguous"] {{
    color: {text_muted};
    font-family: {sans_font};
    font-size: {type_body}pt;
    font-weight: 400;
}}

/* The dashboard's and the report dialog's secondary buttons: one rule for
   both classes (they were styled twice, with different borders and padding). */
QToolButton#dashboardFilterButton,
QPushButton#dashboardFilterButton {{
    background: {surface_alt};
    border: 1px solid {border};
    border-radius: {radius_control}px;
    color: {text};
    padding: 4px 10px;
    font-weight: 600;
}}

QToolButton#dashboardFilterButton:hover,
QPushButton#dashboardFilterButton:hover {{
    border-color: {accent};
    background: {surface_hi};
}}

QToolButton#dashboardFilterButton:checked,
QPushButton#dashboardFilterButton:checked {{
    border-color: {accent};
    color: {text_strong};
}}

QToolButton#dashboardFilterButton:disabled,
QPushButton#dashboardFilterButton:disabled {{
    color: {text_muted};
    border-color: {border};
    background: {surface};
}}

/* Segmented control (D2): one track; the chosen segment takes the selection
   fill, as a checked toolbar toggle takes the soft accent. The segment sits
   4 px inside the track's edge (its 1 px border and a 3 px margin), so its
   corner is the track's less 4 (plan R2). The margin took 2 px of the old
   vertical padding and 2 px of the side padding, so the track keeps its size. */
QFrame#segmentedControl {{
    background: {panel};
    border: 1px solid {border_strong};
    border-radius: {radius_field}px;
}}

QToolButton#segmentButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {radius_control}px;
    margin: 3px;
    color: {text_muted};
    padding: 0 10px;
    font-weight: 500;
}}

QToolButton#segmentButton:hover {{
    background: {surface_hi};
    color: {text};
}}

QToolButton#segmentButton:checked {{
    background: {selection};
    color: {selection_text};
    font-weight: 600;
}}

/* A list of one, collapsed to a selector above the canvas (B5.2). */
QToolButton#viewerListToggle,
QToolButton#viewerShowList {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {radius_control}px;
    color: {text_muted};
    padding: 2px 8px;
}}

QToolButton#viewerListToggle:hover,
QToolButton#viewerShowList:hover {{
    background: {surface_hi};
    color: {text};
}}

QToolButton#viewerCompactItem {{
    background: {surface};
    border: 1px solid {border_strong};
    border-radius: {radius_control}px;
    color: {text_strong};
    font-weight: 600;
    padding: 3px 24px 3px 10px;
}}

QToolButton#viewerCompactItem:hover {{
    background: {surface_hi};
}}

QToolButton#viewerCompactItem::menu-indicator {{
    subcontrol-position: right center;
    subcontrol-origin: padding;
    right: 4px;
}}

/* A glyph button that opens a menu (the project badge key, file actions, the
   rotation sliders' angle settings) is its own cue. The native arrow was drawn
   over the glyph; in a push button it also pushed the glyph out of its cell. */
QToolButton[menuIndicator="none"]::menu-indicator,
QPushButton[menuIndicator="none"]::menu-indicator {{
    image: none;
    width: 0px;
}}

/* The exposure-area chooser (B5.1): numbered chips on a quiet panel, chosen as a segment is. */
QFrame#viewerExposureChooser {{
    background: {surface_alt};
    border: 1px solid {border};
    border-radius: {radius_card}px;
}}

QToolButton#exposureChip {{
    background: {surface};
    border: 1px solid {border_strong};
    border-radius: {radius_control}px;
    color: {text};
    min-width: 30px;
    min-height: {control_inner}px;
    max-height: {control_inner}px;  /* a tool button adds room for its label */
    padding: 0;
}}

QToolButton#exposureChip:hover {{
    background: {surface_hi};
}}

QToolButton#exposureChip[offImage="true"] {{
    color: {text_muted};
}}

QLabel#viewerExposureImageNote {{
    color: {text_muted};
}}

QToolButton#exposureChip:checked {{
    background: {selection};
    border-color: {accent};
    color: {selection_text};
    font-weight: 600;
}}

/* A status segment reads as a plain word until it is chosen. A segment with
   nothing behind it is hidden (J4), so none is disabled. */
QWidget#viewerFilterBar QToolButton#segmentButton:enabled:!checked {{
    color: {text};
}}

QToolButton#segmentButton:disabled {{
    background: transparent;
    color: {text_muted};
    font-weight: 400;
}}

/* Glyph mode (J4, Q-P4-3 a): tighter segments, so that four statuses with
   short counts fit the list column. Only the side margin changes, so the
   row keeps its height and the fill keeps its vertical inset. */
QWidget#viewerFilterBar QToolButton#segmentButton[glyphs="true"] {{
    padding: 0 2px;
    margin: 3px 2px;
}}

QLabel#searchMapSummaryChip {{
    background: {surface_alt};
    border: 1px solid {border};
    border-radius: {radius_badge}px;
    padding: 3px 8px;
    font-size: {type_caption}pt;
    font-weight: 600;
}}

QTableView#dashboardSearchMapTable,
QTableView#recordedMetricsTable,
QTableView#bulkPixelTable,
QListWidget#contactSheetCaptures {{
    background: {surface};
    alternate-background-color: {surface_alt};
    border: 1px solid {border};
    border-radius: {radius_card}px;
    color: {text};
    gridline-color: {border};
    selection-background-color: {accent_soft};
    selection-color: {text_strong};
}}

QTableView#dashboardSearchMapTable::item,
QTableView#recordedMetricsTable::item,
QTableView#bulkPixelTable::item {{
    padding: 5px 8px;
}}

/* Ticks choose the rows here, so there is no selection. Focus marks the tick the
   keyboard reaches. Without these two rules the Windows 11 style fills one cell;
   :hover does not match a disabled item, so :disabled needs its own rule. */
QTableView#bulkPixelTable::item:hover,
QTableView#bulkPixelTable::item:disabled {{
    background: transparent;
}}

/* Capture widgets own their padding and size hints. Delegate padding would
   subtract space from those widgets and clip group labels and controls. */
QListWidget#contactSheetCaptures::item {{
    padding: 0px;
}}

QListWidget#contactSheetCaptures::item:selected {{
    background: {selection};
    color: {selection_text};
}}

/* One field pattern (polish batch 6): 32 px, 12 px text inset, ``ui.widgets.field``. */
QLineEdit#treeSearch,
QLineEdit#viewerFilter,
QLineEdit[fieldPattern="true"] {{
    background: {surface};
    border: 1px solid {border};
    border-radius: {radius_field}px;
    color: {text};
    padding: 0 8px 0 12px;
    min-height: {field_inner}px;
}}

QTreeWidget#projectTree,
QTreeWidget#viewerList {{
    background: {panel};
    border: 1px solid transparent;
    alternate-background-color: transparent;
    padding: 4px 6px;
}}

QTreeWidget#projectTree::item,
QTreeWidget#viewerList::item {{
    min-height: 30px;
    border-radius: {radius_control}px;
    padding: 5px 8px;
}}

QPushButton#contextClearFilter,
QPushButton#secondaryAction,
QToolButton#inlineLink,
QToolButton#tableLink {{
    border: 1px solid transparent;
}}

QTreeWidget#viewerList::item {{
    min-height: 44px;
}}

/* The panel owns the common filter/list gutter; keep the scrollbar inside it. */
QTreeWidget#viewerList {{
    padding: 0;
}}

/* Stacked over Context, the list shares Context's surface (D9 V4, board 8
   S1); its border stays reserved for the keyboard-focus outline. */
QTreeWidget#viewerList[stacked="true"] {{
    background: {background};
}}

/* Hover on these two views is painted by their delegates, faded by
   ``ui.motion.ItemHoverAnimator``. The generic :hover rule would otherwise
   paint a second, snapping layer per column and over the branch area. */
QTreeWidget#projectTree::item:hover,
QTreeWidget#viewerList::item:hover {{
    background: transparent;
}}

/* The main project tree paints its selection as one row-wide fill in its
   delegate (plan C9). Per-column ``::item:selected`` fills drew the name and
   the badge as two rounded cells with a seam between them, and
   ``show-decoration-selected`` added a third block over the expander. Only
   the main tree carries the property and the object name; the report
   dialog's tree has its own (below). */
QTreeWidget#projectTree[paintsRowSelection="true"] {{
    show-decoration-selected: 0;
}}

QTreeWidget#projectTree[paintsRowSelection="true"]::item:selected {{
    background: transparent;
    color: {selection_text};
}}

/* The report dialog's tick tree (plan B4) keeps the generic tree card and
   has no selection. ``ReportScopeTree.drawRow`` paints its hover as one
   row-wide fill, so the per-column :hover fill, which left seams, is off. */
QTreeWidget#reportScopeTree::item {{
    min-height: 24px;  /* 34 px rows (plan B6, board 1) */
    border-radius: {radius_control}px;
    padding: 5px 8px;
}}

/* The report dialog (plan B6, board 2b): the tree and the "In this report"
   pane are two cards with one border and one fill, so their edges match. */
QTreeWidget#reportScopeTree,
QScrollArea#reportPreview {{
    background: {surface};
    border: 1px solid {border};
    border-radius: {radius_panel}px;
}}

QWidget#reportPreviewContent {{
    background: {surface};
}}

QWidget#reportPreviewBody {{
    background: transparent;
}}

QLabel#reportPreviewTitle {{
    color: {text_strong};
    font-weight: 600;
}}

QLabel#reportPreviewItem {{
    color: {text};
}}

QLabel#reportPreviewCount {{
    color: {text_strong};
    font-weight: 600;
}}

QLabel#reportPreviewBullet {{
    color: {accent};
}}

QLabel#reportPreviewCaption,
QLabel#reportPreviewLead {{
    color: {text_muted};
    font-size: {type_caption}pt;
}}

/* The switch to a folder report (Q8) is said, not made silently. */
QLabel#reportPreviewLead[notice="true"] {{
    background: {accent_soft};
    border: 1px solid {accent};
    border-radius: {radius_control}px;
    color: {text_strong};
    font-size: {type_body}pt;
    padding: 6px 8px;
}}

QFrame#reportPreviewRule {{
    background: {border};
    border: 0;
}}

QTreeWidget#reportScopeTree::item:hover {{
    background: transparent;
}}

/* No native focus rectangle: the tree paints the ring on its current row. */
QTreeWidget#reportScopeTree:focus {{
    outline: 0;
}}

QTabWidget::pane {{
    border: 0;
    background: {background};
}}

QTabBar::tab {{
    background: {surface};
    color: {text_muted};
    border: 0;
    border-bottom: 2px solid transparent;
    padding: 10px 14px;
    margin-right: 2px;
    font-weight: 600;
}}

QTabBar::tab:selected {{
    background: {background};
    color: {text_strong};
    border-bottom: 2px solid {accent};
}}

/* The main tab bar (#mainTabBar) paints its own tab fills and a sliding
   underline on springs, and takes only each tab's label from these rules
   (plan F5.3, ui/widgets/sliding_tab_bar.py). The fills and underline are
   for any other tab bar. */

/* A list's band row stands level with the main tab bar and takes the tabs'
   resting fill, so the status segments read as part of the strip
   (ui/viewer/list_chrome.py ListBandRow). */
QWidget#listBand {{
    background: {surface};
}}

QTabBar QToolButton {{
    background: {surface_alt};
    color: {text};
    border: 1px solid {control_border};
    border-radius: {radius_control}px;
    margin: 2px;
    padding: 0;
}}

QTabBar QToolButton:hover {{
    background: {accent_soft};
    border-color: {accent};
}}

QLabel#mutedLabel {{
    color: {text_muted};
}}

/* CardFrame draws one border, including rest/link/focus, so translucent
   colours never stack over a second QSS border during a transition. */
QFrame#dashboardCard[cardFeedback="true"],
QFrame#atlasTile[cardFeedback="true"] {{
    border-color: transparent;
}}

/* A warning in the context panel: the dashboard's tone, as a callout (C1).
   Tone rules follow at the end of the sheet. */
QFrame#metaCallout {{
    background: {surface_alt};
    border: 1px solid {border};
    border-radius: {radius_card}px;
}}

QLabel#metaCalloutTitle {{
    color: {text_strong};
    font-weight: 600;
}}

QLabel#metaCalloutDetail,
QLabel#metaValueDetail {{
    color: {text_muted};
    font-size: {type_caption}pt;
}}

QFrame#warningGroup {{
    background: {surface_alt};
    border: 1px solid {border};
    border-radius: {radius_card}px;
}}

QGraphicsView {{
    background: {canvas};
    border: 0;
    border-radius: 0;
}}

QSplitter#workArea,
QWidget#workAreaLeft,
QWidget#listColumn,
QWidget#listSlot,
QWidget#contextShell,
QWidget#contextSlot,
QWidget#projectPanel,
QWidget#viewerListPanel,
QWidget#viewerCanvasShell,
QWidget#tabPage,
QWidget#sessionDashboard,
QWidget#dashboardContent,
QWidget#dashboardViewport,
QWidget#metadataPanel,
QWidget#metadataBody,
QWidget#metadataViewport,
QTabWidget#mainTabs,
QTabWidget#mainTabs::pane,
QScrollArea#dashboardScroll,
QScrollArea#metadataScroll {{
    background: {background};
}}

/* Context folded to one line under Image settings (polish batch 8, A11). */
QWidget#contextFold {{
    background: {background};
    border-top: 1px solid {border};
}}
"""

"""Movie export: the film button joined to the rate button, the export dialog and the progress window."""

TEMPLATE = """\
/* The rate and film buttons are one bordered group with a hairline between
   them: the movie starts with this rate. The cells drop their own borders. */
QFrame#tomogramRateGroup {{
    background: {canvas_panel};
    border: 1px solid {canvas_border_strong};
    border-radius: {radius_control}px;
}}
QFrame#tomogramRateGroup QPushButton#tomogramRate {{
    background: transparent;
    border: 1px solid transparent;
}}
/* QSS sizes replace sizes set in code. Both cells are 28 px, the toolbar
   cell: 26 px of content inside a 1 px border. */
QFrame#tomogramRateGroup QPushButton {{
    padding-top: 0;
    padding-bottom: 0;
    min-height: {control_inner}px;
    max-height: {control_inner}px;
}}
QPushButton#tomogramFilm {{
    background: transparent;
    color: {canvas_text};
    border: 1px solid transparent;
    border-radius: {radius_control}px;
    padding: 0;
    min-width: 0;
}}
QFrame#tomogramRateGroup QPushButton#tomogramRate:hover,
QPushButton#tomogramFilm:hover {{
    background: {canvas_surface_alt};
}}

/* Room for the whole timeline handle (see the Image settings sliders). */
QSlider#movieScrubber {{
    min-height: {slider_room}px;
}}

/* The export dialog of board 3: the page background, a panel-coloured footer bar. */
QDialog#movieDialog,
QScrollArea#movieSettingsScroll,
QWidget#movieSettings {{
    background: {background};
    border: 0;
}}
QDialog#movieProgress {{
    background: {panel};
    border: 0;
}}
QFrame#movieFooter {{
    background: {panel};
    border: 0;
    border-top: 1px solid {border};
}}
/* Board 3b: a section is a card with one line; the open one has the stronger outline. One fill for both,
   so that nothing but the fold changes as a section opens. The whole line is a button. */
QWidget#movieSection {{
    background: {surface};
    border: 1px solid {border};
    border-radius: {radius_card}px;
}}
QWidget#movieSection[open="true"] {{
    border-color: {border_strong};
}}
QAbstractButton#movieSectionLine {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {radius_card}px;
}}
QAbstractButton#movieSectionLine:hover {{
    background: {surface_hi};
}}
QLabel#movieSectionText {{
    color: {text_strong};
}}
QLabel#movieResultName {{
    color: {text_strong};
    font-weight: 600;
}}
/* Under the timeline: the plane strong, the time muted. */
QLabel#movieReadoutPlane {{
    color: {text_strong};
    font-weight: 600;
}}
QLabel#movieReadoutTime {{
    color: {text_muted};
}}
QLabel#movieHint {{
    color: {text_muted};
}}
QLabel#movieNote {{
    color: {text_muted};
}}
QLabel#movieNote[kind="error"] {{
    color: {chart_red};
}}
QLabel#movieNote[kind="warning"] {{
    color: {chart_amber};
}}
/* Typed values and choices: one height and one outline down the settings. */
QWidget#movieSettings QAbstractSpinBox,
QWidget#movieSettings QLineEdit,
QWidget#movieSettings QComboBox {{
    background: {panel};
    border: 1px solid {border_strong};
    border-radius: {radius_control}px;
    color: {text_strong};
    padding: 0 6px;
}}
QWidget#movieSettings QComboBox QLineEdit {{
    border: 0;
    padding: 0;
    background: transparent;
}}
QWidget#movieSettings QAbstractSpinBox:disabled,
QWidget#movieSettings QLineEdit:disabled {{
    background: transparent;
    border-color: {border};
    color: {text_muted};
}}
/* Board 3's segments: as wide as their text, the height of a field. */
QWidget#movieSettings QToolButton#segmentButton {{
    padding: 0 4px;
}}
/* Outlined buttons: First, Middle, Last (icons), Change and Swap; Hold here has the accent outline. */
QPushButton#movieStepButton,
QPushButton#movieOutlineButton,
QPushButton#movieHoldHere,
QToolButton#movieSwap {{
    background: transparent;
    border: 1px solid {border_strong};
    border-radius: {radius_control}px;
    color: {text};
    padding: 0 10px;
    min-height: {control_inner}px;  /* 28 px, as the settings' fields */
}}
QToolButton#movieSwap {{
    padding: 0;
}}
/* First, Middle and Last are square icon buttons. */
QPushButton#movieStepButton {{
    padding: 0;
    min-width: {control_inner}px;
    max-width: 28px;
}}
QPushButton#movieHoldHere {{
    border-color: {accent_line};
    color: {text_strong};
}}
QPushButton#movieStepButton:hover,
QPushButton#movieOutlineButton:hover,
QPushButton#movieHoldHere:hover,
QToolButton#movieSwap:hover {{
    background: {surface_hi};
}}
QPushButton#movieStepButton:disabled,
QPushButton#movieOutlineButton:disabled,
QPushButton#movieHoldHere:disabled {{
    background: transparent;
    border-color: {border};
    color: {text_muted};
}}
/* What the picture shows: on has the accent outline and a check mark. */
QToolButton#movieShowChip {{
    background: transparent;
    border: 1px solid {border_strong};
    border-radius: {radius_control}px;
    color: {text_muted};
    padding: 0 10px;
}}
QToolButton#movieShowChip:hover {{
    background: {surface_hi};
    color: {text};
}}
QToolButton#movieShowChip:checked {{
    background: {accent_soft};
    border-color: {accent_line};
    color: {text_strong};
}}
QToolButton#movieShowChip:disabled {{
    background: transparent;
    border-color: {border};
    color: {text_muted};
}}
/* A hold at a chosen frame; dashed while the movie does not use it. */
QFrame#movieHoldChip {{
    background: {surface};
    border: 1px solid {border_strong};
    border-radius: {radius_control}px;
}}
QWidget#movieSettings QFrame#movieHoldChip QAbstractSpinBox {{
    padding: 0 4px;
}}
QFrame#movieHoldChip[unused="true"] {{
    border-style: dashed;
}}
QToolButton#movieChipRemove,
QToolButton#movieQuickRates {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {radius_badge}px;
    color: {text_muted};
    padding: 0 4px;
}}
QToolButton#movieChipRemove:hover,
QToolButton#movieQuickRates:hover {{
    color: {text_strong};
    border-color: {border_strong};
}}
QToolButton#movieQuickRates::menu-indicator {{
    image: none;
    width: 0;
}}
"""

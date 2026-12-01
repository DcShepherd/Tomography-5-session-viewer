"""Approved Help copy, projected from context-specific existing vocabulary."""
from tomography_session_browser.domain.folder_type import ReadAs
from tomography_session_browser.presentation.atlas_colouring import METRIC_MODES, STATUS, TAGS, TOMOGRAM, mode_name
from tomography_session_browser.presentation.folder_type import (
    CHANGE_SELECTION, DO_NOT_LOAD_FOLDER, READ_BY_WARP_NAMES, SELECT_AGAIN, selection_text,
)
from tomography_session_browser.presentation.help_content import HelpPage, HelpSection
from tomography_session_browser.presentation.project_tree import PROJECT_BADGE_MEANINGS, SESSION_BADGE_MEANINGS
from tomography_session_browser.presentation.stack_choice import NOT_NOW, QUESTION_TITLE, SESSION_AND_PROJECT, SESSION_ONLY
from tomography_session_browser.presentation.status_meanings import VALIDATION_MEANINGS, ROW_MEANINGS, ATLAS_MARKER_MEANINGS
from tomography_session_browser.presentation.viewer_entries import PROJECT_STACKS_LABEL
from tomography_session_browser.services.item_status import display_status_label
from tomography_session_browser.services.status_taxonomy import acquisition_state

#: Words that the widgets show, defined in ``ui/`` (which this layer cannot
#: import). ``tests/test_help_content.py`` pins each one to its widget.
HIDE_LIST = "Hide list"
SHOW_LIST = "Show list"
OVERLAYS = "Overlays"
CUSTOMISE = "Customise"
CLUSTER_POSITIONS = "Cluster nearby positions"
NAME_TAGS_ROW = "Name tags"
PRESET_STANDARD = "Standard"
PRESET_POSITIONS_ONLY = "Positions only"
PRESET_CLEAN_IMAGE = "Clean image"
PRESET_CUSTOM = "Custom"

START_SECTIONS = (
    HelpSection("start.intro", HelpPage.START, "Review a collection, then follow the evidence.",
        ("Load a Tomography 5 session folder, or a Warp, IMOD, AreTomo3, Scipion job or reconstruction folder. You can load several at once.",)),
    HelpSection("start.load", HelpPage.START, "1 · Load your folders",
        ("Select folders in Load sessions, or drop them onto Project. A folder that cannot be loaded is explained; the other loaded data remains available.",)),
    HelpSection("start.scope", HelpPage.START, "2 · Select what to review",
        ("Use Project to select a session, sample or processing folder. The active tab stays in place. Summary gives you the selected scope's findings; image tabs let you inspect the evidence.",)),
    HelpSection("start.links", HelpPage.START, "3 · Follow a verified relationship",
        ("Use Linked or Go to to open a related item. When no unique destination can be verified, the action explains why. Back returns to the view you left.",)),
    HelpSection("start.observations", HelpPage.START, "4 · Keep observations and export",
        ("In Tomograms, add tags, optional counts and notes to a separate project file. A snapshot stays on the current tomogram; use the navigation controls to move on. Reports export the sessions and processing folders you select. A report with tomograms also includes their tags, counts and notes.",)),
    HelpSection("start.help", HelpPage.START, "Help stays open while you work",
        ("F1 opens Keyboard and mouse at your active tab. Search covers all four Help pages.",)),
)

FILES_SECTIONS = (
    HelpSection("files.intro", HelpPage.FILES, "Your source folders stay unchanged.",
        ("Save reports, exported images, snapshots, contact sheets, movies, tag projects and CSV files outside every loaded acquisition and processing folder.",)),
    HelpSection("files.tags", HelpPage.FILES, "Tag projects and app preferences",
        ("Tags and notes live in a separate versioned JSON file. Select an existing parent folder; backups and recovery copies stay beside the project. Folder bindings and preferences belong to the app's profile, never a source folder.",)),
    HelpSection("files.captures", HelpPage.FILES, "Snapshots and contact sheets",
        ("Select an existing output folder. Snapshots reserve a unique filename. A contact sheet requires a new filename and does not replace an existing PDF. Both use the captured view and its recorded rendering recipe.",)),
    HelpSection("files.movies", HelpPage.FILES, "Tomogram movies",
        ("Export movie (Ctrl+E) saves the planes of the view as it was when the dialog opened. Save an H.264 MP4 file, PNG frames, or both. A movie never replaces a file; with PNG frames, its folder also holds a manifest of the rendering recipe.",
         "In the list, the film shows the number of saved movies of a tomogram. Click it, or right-click the row and select Movies, to see the movies, newest first, 12 on each page. Each row shows the date and the size of the movie, \"Frames folder\" for PNG frames, or \"Not found: moved or deleted\" when the app cannot find it. Open plays the movie, and the folder button opens its folder. The list does not change or delete a movie file.",
         "The dialog keeps your settings for each tomogram until you close the app, also if you click Cancel. All versions of a tomogram share them, so you can export again at another quality, or make a matched movie of another version. Plane numbers and holds apply only if the two versions have the same grid; if not, the dialog says so.",
         "MP4 export needs FFmpeg with the H.264 encoder (libx264), for example the conda-forge GPL build. On Linux, install it in the app's environment. On Windows and macOS, install it in its own environment and add its program folder to PATH. The README has the commands. Without FFmpeg, you can save PNG frames. The app never downloads FFmpeg.")),
    HelpSection("files.reports", HelpPage.FILES, "Reports and PNG images",
        ("The report selection controls what enters the PDF. Reports may create missing parent folders. PNG export asks before replacing an image.",
         "A report with linked tomograms, and a folder report, include review tags, counts and notes as they were when the report dialog opened, also unsaved edits. Notes print as you wrote them, with any names or paths in them. An acquisition report without tomograms and a contact sheet include no tags or notes.")),
    HelpSection("files.save-failure", HelpPage.FILES, "When saving fails",
        ("Keep the window open. Your edits stay available for Retry all or a project-specific Save as. Details and Copy preserve the diagnostic text. A saved project with a failed folder binding still needs attention.",)),
    HelpSection("files.moved", HelpPage.FILES, "When a folder has moved",
        ("Find moved folder reviews its recorded matches before reconnecting tag observations. Equal geometry does not prove identical voxels. This action does not move files or establish an acquisition link.",)),
    HelpSection("files.rules", HelpPage.FILES, "Different exports keep their own file rules",
        ("Source-folder protection applies to all of them; choosing a destination does not change scientific data, calibration or report scope.",)),
)

PROJECT_EXPLANATIONS = {
    "PR": "A loaded Warp, IMOD, AreTomo3, Scipion or reconstruction folder.",
    "LS": "A group with an atlas screening session and linked data collections.",
    "AT": "The group currently contains atlas screening without a linked data collection.",
    "DC": "A data collection without a linked atlas session in the current project.",
    "!": "The atlas relationship has not resolved to one destination. Review its explanation.",
}
SESSION_EXPLANATIONS = {
    "AT": "The session itself is atlas screening, including when it belongs to a linked group.",
    "DC": "The session contains acquisition data. Its group describes any atlas relationship.",
}


def _words(names: list[str]) -> str:
    """"a, b and c"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


COLOUR_BY_MODES = tuple(mode_name(mode) for mode in (STATUS, TOMOGRAM, TAGS, *METRIC_MODES))

#: The features added since 1.2.1 (P3; review T19), on the Reading page.
FEATURE_SECTIONS = (
    HelpSection("reading.stacks", HelpPage.READING, "Project stacks", (
        "A Warp or IMOD project can hold the tilt stack of each series that it aligned. The app shows these "
        f"project stacks on the Tilt series tab, under a “{PROJECT_STACKS_LABEL}” heading or under their folder. "
        "Dual-axis IMOD, AreTomo3 and Scipion folders give no project stacks.",
        f"When a project stack and a session tilt series are the same series, the app asks “{QUESTION_TITLE}” "
        f"after the load. Select “{SESSION_ONLY}” or “{SESSION_AND_PROJECT}”. “{NOT_NOW}” shows the session only, "
        "and the app asks again after a restart.",
        "The app keeps your selection for that project in its own settings. The files do not change. To change "
        f"the selection, use “{CHANGE_SELECTION}” on the “Tilt series” line in the project's Context.")),
    HelpSection("reading.read-as", HelpPage.READING, "Read as and Denoised lines", (
        "When the app cannot find the type of a folder of MRC files, it asks you. You can read the folder as "
        "tilt series or tomograms, or not load it. Context then shows, for example, "
        f"“Read as: {selection_text(ReadAs.TOMOGRAMS)}”. “Your selection” means that you selected it. "
        "No file in the folder records it.",
        f"“{CHANGE_SELECTION}” on that line reads the folder again as the other type, asks again at the next load "
        f"(“{SELECT_AGAIN}”), or removes the folder (“{DO_NOT_LOAD_FOLDER}”). The app asks before it removes a folder.",
        f"A Warp project with two folders of denoised tomograms has a “Denoised” line with the same “{CHANGE_SELECTION}” action.",
        f"“{READ_BY_WARP_NAMES}” means that no Warp project folder holds these files. Links to tilt series, "
        "CTF data and frame data are then not available.",
        "The app keeps each selection in its own settings. The files do not change.")),
    HelpSection("reading.frame-ruler", HelpPage.READING, "The frame ruler under a tilt series", (
        "The ruler shows one tick for each frame, at its recorded tilt angle. The numbers at the ends are the "
        "first and last angles. The tall mark is 0°. It is not a frame. If the angles are missing, or do not "
        "agree with the frames, the ruler counts frames, with frame 1 at the left.",
        "Click or drag on the ruler to select the nearest frame. Left and Right move one frame from all of the "
        "tab. Page Down and Page Up do the same on the ruler and the image. When you hold a key, the image "
        "follows it, in frame order.",
        "A filled disc shows the frame on the image. A ring shows a frame that is loading. A bar then shows the "
        "frame that is on the image.",
        "The readout shows the frame and its angle, for example “18 / 35 · -0.01°”. A line under the readout "
        "shows warnings. Its tooltip gives the details.")),
    HelpSection("reading.list", HelpPage.READING, "The list beside the image tabs", (
        "The list shows the items of the selected scope. Its segments show only the items with one status, "
        "for example Failed or Complete. A segment with no items is hidden. When the words do not fit, each "
        "segment shows a symbol and a count.",
        "Drag the edge of the list to change its width. All tabs use this width until you close the app. "
        "On the list, Page Up and Page Down move one page.",
        f"When the list has one item, “{HIDE_LIST}” puts the item on one row above the image, with its name and "
        f"a status pill. Point to the pill to see what the status means. “{SHOW_LIST}” shows the list again. "
        "Each tab keeps this until you close the app.")),
    HelpSection("reading.atlas-groups", HelpPage.READING, "Groups of batch positions on the Atlas", (
        "When you zoom out, batch positions near each other join into a group. The group shows a count. "
        "When you zoom in, groups divide again.",
        "Click a group to zoom in on it. At the maximum zoom, a click opens a list of the group's positions. "
        "Select one to select that position.",
        "A selected position that joins a group gives its selection mark to the group. To stop the groups, "
        f"clear “{CLUSTER_POSITIONS}” in {OVERLAYS}, under {CUSTOMISE}.")),
    HelpSection("reading.overlays", HelpPage.READING, "Overlays and Colour by", (
        f"{OVERLAYS} sets what shows on the image. “{PRESET_STANDARD}” shows maps, positions and labels. "
        f"“{PRESET_POSITIONS_ONLY}” shows batch positions and their numbers. “{PRESET_CLEAN_IMAGE}” shows no "
        f"overlays, legend or scale bar. “{CUSTOMISE}” sets each layer. When your layers agree with no preset, "
        f"the panel shows “{PRESET_CUSTOM}”. On search maps, overviews and search tiles, “{NAME_TAGS_ROW}” "
        "shows the full batch name beside each position. It is off at the start.",
        "On the Atlas, Colour by in the Positions card sets what the marker colours show: "
        f"{_words(list(COLOUR_BY_MODES))}. A mode with no data is not available. Its tooltip tells you why. "
        "The colour key at the bottom explains each colour.",
        "When the Atlas has more than one data collection, “From” selects the collections whose positions show. "
        "A chip shows when you hide a collection.",
        "The app does not keep these settings after you close it. Colour by stays when you change the scope, "
        "and returns to Status for a new project.")),
    HelpSection("reading.arrival", HelpPage.READING, "After a jump", (
        "After a jump with Linked or Go to, the status bar says what opened and from which item. If the app "
        "cannot highlight one exposure area, it says why.",
        "If a filter hides the item, the app clears the filter and says so. Back returns to the view you left.")),
)


def help_sections() -> tuple[HelpSection, ...]:
    reading = [HelpSection("reading.intro", HelpPage.READING, "Read each mark in its context",
        ("A project group's badge describes its relationship. A session row's badge describes the session itself.",))]
    reading.extend(HelpSection(f"reading.project.{badge}", HelpPage.READING, f"{meaning} · project group",
        (PROJECT_EXPLANATIONS[badge],), badge) for badge, meaning in PROJECT_BADGE_MEANINGS.items())
    reading.extend(HelpSection(f"reading.session.{badge}", HelpPage.READING, f"{meaning} · session row",
        (SESSION_EXPLANATIONS[badge],), badge) for badge, meaning in SESSION_BADGE_MEANINGS.items())
    reading.append(HelpSection("reading.inferred", HelpPage.READING, "Inferred failed groups",
        ("Failed tilt series with no recorded batch link can form name-inferred groups within their grid. These groups are shown separately from the recorded Batch positions count. This grouping does not create a verified acquisition link.",)))
    reading.append(HelpSection("reading.context", HelpPage.READING, "Read a status in its context",
        ("Tilt-series validation, image-list row status and atlas-marker status keep their existing vocabulary and definitions. An unknown planned frame count and a missing image are different findings.",
         "Unresolved relationships keep their explanation. Help does not choose an atlas, batch or other destination on your behalf.")))
    reading.append(HelpSection("reading.alignment", HelpPage.READING, "Alignment from a Scipion alignment job",
        ("Load a Scipion reconstruction job and its Etomo or fiducial alignment job. The app compares the tilt angles and transforms that each job recorded. When exactly one alignment job agrees with a reconstruction, its residual and positioning thickness show on that tomogram, with the job name. When two jobs agree, or the values differ, the app shows the reason and uses no job. When the reconstruction has no readable .tlt or .xf and one alignment job has the series, you can select ‘Confirm by name’ on the warning. Values from that job then have a ‘By name’ tag. An Etomo job adds no tomograms. When all its series link, the job has no row of its own in Project: the reconstruction row names it, and reloads and removes it.",)))
    reading.extend(FEATURE_SECTIONS)
    for prefix, heading, meanings, label in (
        ("validation", "Tilt-series validation", VALIDATION_MEANINGS, display_status_label),
        ("row", "Image-list rows", ROW_MEANINGS, display_status_label),
        ("marker", "Atlas batch-position markers", ATLAS_MARKER_MEANINGS, acquisition_state),
    ):
        reading.extend(HelpSection(f"reading.{prefix}.{status.value}", HelpPage.READING,
            f"{heading} · {label(status)}", (meaning,)) for status, meaning in meanings.items())
    keyboard = HelpSection("keyboard.intro", HelpPage.KEYBOARD, "Controls follow their context",
        ("Choose a tab to see its controls. Editors and open menus keep their own keys. Common image controls apply to every eligible image tab.",))
    return (*START_SECTIONS, *reading, keyboard, *FILES_SECTIONS)

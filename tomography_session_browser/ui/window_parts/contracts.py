"""Explicit widget references and component dependencies for the window."""
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from tomography_session_browser.ui.window_parts.link_review import LinkReviewController
from typing import (
    Callable,
)
from PySide6.QtGui import (
    QAction,
)
from PySide6.QtWidgets import (
    QDockWidget,
    QProgressBar,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QWidget,
)
from tomography_session_browser.ui.shell.chrome import (
    ShellChrome,
)
from tomography_session_browser.ui.shell.theme_switch import (
    ThemeSwitch,
)
from tomography_session_browser.ui.report_flow import (
    ReportFlow,
)
from tomography_session_browser.ui.dashboard_host import (
    DashboardHost,
)
from tomography_session_browser.ui.viewer.viewer_tab import ViewerTab
from tomography_session_browser.ui.tomograms.tab import TomogramTab
from tomography_session_browser.ui.shell.side_column import SideColumn
from tomography_session_browser.ui.shell.work_area import WorkArea
from tomography_session_browser.ui.branding import (
    TitleBarLockup,
)
from tomography_session_browser.ui.widgets.panel_drawer import (
    PanelDrawer,
)
from tomography_session_browser.ui.widgets.context_header import (
    ContextHeader,
)
from tomography_session_browser.ui.widgets.loading_overlay import (
    LoadingOverlay,
)
from tomography_session_browser.ui.widgets.toast import (
    Toast,
)
from tomography_session_browser.ui.dashboard.widget import SessionDashboard
from tomography_session_browser.ui.widgets.load_receipt import LoadReceipt
from tomography_session_browser.ui.widgets.session_drop import (
    SessionDropTarget,
    SessionDropOverlay,
)
from tomography_session_browser.ui.context.panel import (
    ContextPanel,
)
from tomography_session_browser.ui.project_tree.panel import (
    ProjectTreePanel,
)

from typing import (
    TYPE_CHECKING,
)
from tomography_session_browser.ui.widgets.metadata_panel import (
    MetadataPanel,
)
from PySide6.QtWidgets import (
    QLineEdit,
)

if TYPE_CHECKING:
    from tomography_session_browser.ui.window_parts.shell import WindowShell
    from tomography_session_browser.ui.window_parts.loading import SessionLoading
    from tomography_session_browser.ui.window_parts.scopes import ScopeQueries
    from tomography_session_browser.ui.window_parts.dashboard import DashboardInteraction
    from tomography_session_browser.ui.window_parts.project import ProjectActions
    from tomography_session_browser.ui.window_parts.project_stacks import ProjectStackActions
    from tomography_session_browser.ui.window_parts.history import HistoryController
    from tomography_session_browser.ui.window_parts.context import ContextController
    from tomography_session_browser.ui.window_parts.viewers import ViewerCoordinator
    from tomography_session_browser.ui.window_parts.navigation import MarkerNavigation

class WindowUi:
    side_column: SideColumn
    context_shell: QWidget
    drop_receipt_wrap: QWidget
    project_drop_target: SessionDropTarget
    theme_actions: list[QAction]
    toolbar_spacer: QWidget
    viewer_tabs: dict[str, ViewerTab]
    review_tabs: dict[str, ViewerTab | TomogramTab]
    tomogram_tab: TomogramTab
    back_action: QAction
    filter_action: QAction
    brand_label: TitleBarLockup
    context_dock: QDockWidget
    context_drawer: PanelDrawer
    project_drawer: PanelDrawer
    context_header: ContextHeader
    context_panel: MetadataPanel
    context_panel_action: QAction
    drop_receipt: LoadReceipt
    forward_action: QAction
    loading_overlay: LoadingOverlay
    loading_progress: QProgressBar
    main_toolbar: QToolBar
    open_action: QAction
    project_badge_legend: QWidget
    project_dock: QDockWidget
    project_drop_hint: QWidget
    project_drop_overlay: SessionDropOverlay
    project_filter: QLineEdit
    project_panel_action: QAction
    refresh_action: QAction
    report_action: QAction
    session_dashboard: SessionDashboard
    status_runtime: QWidget
    tabs: QTabWidget
    work_area: WorkArea
    theme_action: QAction
    toast: Toast
    tree: QTreeWidget
    connections: list[Callable[[], None]]

    def __init__(self) -> None:
        self.connections = []
        self.viewer_tabs = {}
        self.review_tabs = {}
        self.theme_actions = []

class WindowParts:
    from tomography_session_browser.ui.window_parts.tag_projects import TagProjects
    tag_projects: TagProjects
    link_review: LinkReviewController
    project_stacks: ProjectStackActions
    shell: WindowShell
    loading: SessionLoading
    scopes: ScopeQueries
    dashboard: DashboardInteraction
    project: ProjectActions
    history: HistoryController
    context: ContextController
    viewers: ViewerCoordinator
    navigation: MarkerNavigation
    chrome: ShellChrome
    theme: ThemeSwitch
    report: ReportFlow
    dashboard_host: DashboardHost
    project_panel: ProjectTreePanel
    context_panel: ContextPanel

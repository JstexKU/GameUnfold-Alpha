import signal
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gameunfold.storage import profile_backup, profile_restore
from gameunfold.storage.database import initialize
from gameunfold.storage.paths import Paths
from gameunfold.ui.add_game import AddGameDialog
from gameunfold.ui.analysis import AnalysisPage
from gameunfold.ui.branding import NavigationDelegate, application_icon, brand_pixmap
from gameunfold.ui.controller import ControllerNavigation
from gameunfold.ui.diagnostics import DiagnosticsPage
from gameunfold.ui.downloads import DownloadsPage
from gameunfold.ui.gpu import GPUPage
from gameunfold.ui.hardware import HardwarePage
from gameunfold.ui.home import HomePage
from gameunfold.ui.icons import outline_icon
from gameunfold.ui.keyboard import KeyboardAccess
from gameunfold.ui.launch import LaunchPage
from gameunfold.ui.library import LibraryPage
from gameunfold.ui.prefix import PrefixPage
from gameunfold.ui.profile_backup import ProfileBackupPanel, run_operation
from gameunfold.ui.proton import ProtonPage
from gameunfold.ui.steam import SteamPage
from gameunfold.ui.storage import StoragePage
from gameunfold.ui.theme import (
    THEMES,
    TOUCH_STYLE,
    WINDOW_STYLE,
    PaletteDialog,
    ThemeEditor,
    build_palette,
    load_custom,
    palette_colors,
    semantic_style,
)
from gameunfold.ui.theme_collection import (
    load_collection,
    read_theme,
    save_collection,
    validate_name,
    write_theme,
)
from gameunfold.ui.tools import ToolsPage

PAGES = [
    ("Home", "Главная"), ("Library", "Библиотека"),
    ("Downloads", "Загрузки"), ("Installations", "Установки"),
    ("Proton", "Proton"), ("Hardware", "Оборудование"),
    ("Storage", "Хранилище"), ("Diagnostics", "Диагностика"),
    ("Graphics", "Графика"), ("Test launch", "Тестовый запуск"),
    ("Prefixes", "Префиксы"), ("Settings", "Настройки"), ("Tools", "Инструменты"), ("Steam", "Steam"),
]


PAGE_IDS = ("home", "library", "downloads", "installations", "proton", "hardware",
            "storage", "diagnostics", "graphics", "launch", "prefixes", "settings", "tools", "steam")
PAGE_INDEX = {key: index for index, key in enumerate(PAGE_IDS)}
BASIC_NAV = frozenset(("home", "library", "downloads", "storage", "tools", "settings"))
NAV_LAYOUTS = (
    ("auto", "Automatic", "Автоматически"),
    ("full", "Full sidebar", "Полное меню"),
    ("compact", "Compact sidebar", "Компактное меню"),
)
COMPACT_NAV_WIDTH = 960
NAV_GROUPS = (
    (("Games", "Игры"), ("home", "library", "steam", "downloads", "installations")),
    (("Management", "Управление"), ("storage", "proton", "prefixes")),
    (("Advanced tools", "Расширенные инструменты"), ("tools", "hardware", "diagnostics", "graphics", "launch")),
    (("Application", "Приложение"), ("settings",)),
)


class Window(QMainWindow):
    def __init__(self, settings: QSettings, database=None, *, handheld=False, profile_paths=None):
        super().__init__()
        self.settings = settings
        self.profile_paths = profile_paths
        self.profile_export = None
        self.profile_restore_request = None
        self.handheld = bool(handheld)
        self._normal_geometry = None
        self.return_page = None
        self.custom_theme = load_custom(settings)
        self.theme_collection = load_collection(settings)
        self.system_palette = QPalette(QApplication.palette())
        self.setWindowTitle("GameUnfold")
        self.setWindowIcon(application_icon())
        self._navigation_ready = False
        self.compact_navigation = False
        self.resize(1050, 680)
        root = QWidget()
        root.setObjectName("gameunfoldRoot")
        root.setAutoFillBackground(True)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)
        self.sidebar = QWidget()
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(0, 0, 0, 0)
        self.brand_row = QWidget()
        brand_layout = QHBoxLayout(self.brand_row)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(5)
        self.brand_mark = QLabel()
        self.brand_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.brand_mark.setAccessibleName("GameUnfold")
        self.brand_mark.setToolTip("GameUnfold")
        self.brand = QLabel("GameUnfold")
        self.brand.setStyleSheet("font-size: 19px; font-weight: bold; padding: 0px")
        brand_layout.addWidget(self.brand_mark)
        brand_layout.addWidget(self.brand)
        brand_layout.addStretch(1)
        side.addWidget(self.brand_row)
        self.nav = QListWidget()
        self.nav.setObjectName("navigation")
        self.navigation_delegate = NavigationDelegate(self.nav)
        self.nav.setItemDelegate(self.navigation_delegate)
        self.nav.setMinimumWidth(180)
        self.nav.setMaximumWidth(260)
        self.nav.setUniformItemSizes(False)
        self.nav.setSpacing(2)
        self.nav.setIconSize(QSize(22, 22))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_rows = {}
        self.nav_headers = {}
        self.advanced_navigation = settings.value("ui/advanced_navigation", False, type=bool)
        side.addWidget(self.nav)
        self.navigation_mode = QPushButton()
        self.navigation_mode.clicked.connect(self.toggle_navigation_mode)
        side.addWidget(self.navigation_mode)
        self.exit_fullscreen = QPushButton()
        self.exit_fullscreen.clicked.connect(lambda: self.set_fullscreen(False))
        self.exit_fullscreen.hide()
        side.addWidget(self.exit_fullscreen)
        layout.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.downloads = DownloadsPage()
        self.analysis = AnalysisPage(settings)
        self.downloads.analysis_callback = self.analyze_download
        self.hardware = HardwarePage()
        self.diagnostics = DiagnosticsPage()
        self.graphics = GPUPage(settings)
        self.proton = ProtonPage(settings)
        self.launch = LaunchPage(settings)
        self.library = LibraryPage(
            settings, database or Paths.discover().data / "library.sqlite3", self.play_library_game,
        )
        self.storage = StoragePage(
            self.library.library.path, self.proton.root, lambda: self.proton.custom, self.downloads.root,
            self.proton.preferred, downloads=self.downloads,
        )
        self.proton.library = self.library.library
        self.storage.open_runner = self.open_storage_runner
        self.proton.removal_blocked = lambda: self.launch.busy or self.prefixes.busy or self.analysis.busy
        self.analysis.library = self.library.library
        self.analysis.imported = self.show_imported_game
        self.prefixes = PrefixPage(self.library.library, settings, self.play_library_game)
        self.launch.runner_removal_busy = self.analysis.runner_removal_busy = (
            lambda: self.proton.busy and self.proton.operation == "remove"
        )
        self.launch.resolve_game = self.find_game
        self.launch.record_session = self.library.library.record_session
        self.launch.record_compatibility = self.library.compatibility.record
        self.launch.profile_for = self.library.compatibility.profile
        self.launch.overlay_for = self.library.compatibility.overlay
        self.launch.environment_for = self.library.environment.get
        self.launch.record_telemetry = self.library.telemetry.record
        self.library.active_key = lambda: self.launch.active_game_key
        self.library.launch_busy = lambda: self.launch.busy
        self.prefixes.launch_busy = lambda: self.launch.busy
        self.launch.save_locations = self.prefixes.save_locations
        self.launch.save_backups = self.prefixes.save_backups
        self.library.real_gpus = lambda: self.graphics.gpus
        self.library.navigate_launch_help = self.show_page
        self.library.steam_context = lambda: self.current_page() == "library"
        self.library.open_prefix = self.show_game_prefix
        self.launch.session_changed.connect(self.library.refresh)
        self.launch.launch_completed.connect(self.return_from_launch)
        self.home = HomePage(
            self.library.library, self.proton.preferred, self.show_page, self.show_home_game,
            compatibility=self.library.compatibility, cover_cache=self.library.cover_cache,
            steam_records=self.library.steam_records,
        )
        self.home.add_game_button.clicked.connect(self.add_game)
        self.home.resume_game = self.resume_home_game
        self.hardware.snapshot_changed.connect(self.home.set_hardware)
        self.storage.report_changed.connect(self.home.set_storage)
        self.launch.monitor_snapshot_changed.connect(self.home.set_gpu)
        self.launch.monitor_snapshot_changed.connect(self.hardware.set_gpu)
        self.library.add_game_button.clicked.connect(self.add_game)
        for widget in (
            self.home, self.library, self.downloads, self.analysis, self.proton,
            self.hardware, self.storage, self.diagnostics, self.graphics, self.launch, self.prefixes,
        ):
            self.stack.addWidget(widget)
        page = QWidget()
        settings_layout = QVBoxLayout(page)
        self.settings_heading = QLabel()
        self.settings_heading.setStyleSheet("font-size: 26px; font-weight: bold")
        settings_layout.addWidget(self.settings_heading)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        sections = QVBoxLayout(body)
        scroll.setWidget(body)
        settings_layout.addWidget(scroll, 1)
        general = QFrame()
        general.setObjectName("dashboardPanel")
        general_layout = QVBoxLayout(general)
        self.general_heading = QLabel()
        self.general_heading.setObjectName("sectionHeading")
        general_layout.addWidget(self.general_heading)
        form = QFormLayout()
        general_layout.addLayout(form)
        sections.addWidget(general)
        self.language = QComboBox()
        self.language.addItem("English", "en")
        self.language.addItem("Русский", "ru")
        self.theme = QComboBox()
        for key, en, _ru in THEMES:
            self.theme.addItem(en, key)
        for name in sorted(self.theme_collection, key=str.casefold):
            self.theme.addItem(name, "user:" + name)
        self.language.setCurrentIndex(max(0, self.language.findData(
            settings.value("language", "en")
        )))
        self.theme.setCurrentIndex(max(0, self.theme.findData(
            settings.value("theme", "system") if self.custom_theme or
            settings.value("theme") != "custom" else "system"
        )))
        self.language_label = QLabel()
        self.theme_label = QLabel()
        form.addRow(self.language_label, self.language)
        self.advanced_menu_check = QCheckBox()
        self.advanced_menu_check.setChecked(self.advanced_navigation)
        self.advanced_menu_check.toggled.connect(self.set_advanced_navigation)
        general_layout.addWidget(self.advanced_menu_check)
        self.navigation_layout_label = QLabel()
        self.navigation_layout = QComboBox()
        for key, en, _ru in NAV_LAYOUTS:
            self.navigation_layout.addItem(en, key)
        stored_layout = str(settings.value("ui/navigation_layout", "auto"))
        self.navigation_layout.setCurrentIndex(max(0, self.navigation_layout.findData(stored_layout)))
        form.addRow(self.navigation_layout_label, self.navigation_layout)
        self.navigation_layout.currentIndexChanged.connect(self.navigation_layout_changed)
        self.touch_controls = QCheckBox()
        self.touch_controls.setChecked(settings.value("ui/touch_controls", False, type=bool))
        self.touch_controls.toggled.connect(self.touch_controls_changed)
        general_layout.addWidget(self.touch_controls)
        self.controller_enabled = QCheckBox()
        self.controller_enabled.setChecked(settings.value("ui/controller_enabled", False, type=bool))
        general_layout.addWidget(self.controller_enabled)
        self.controller_status = QLabel()
        self.controller_status.setWordWrap(True)
        general_layout.addWidget(self.controller_status)
        self.controller = ControllerNavigation(self, self.render_controller_status)
        self.controller_enabled.toggled.connect(self.controller_changed)
        self.keyboard_enabled = QCheckBox()
        self.keyboard_enabled.setChecked(settings.value("ui/screen_keyboard", False, type=bool))
        general_layout.addWidget(self.keyboard_enabled)
        self.keyboard_access = KeyboardAccess(self)
        self.keyboard_enabled.toggled.connect(self.keyboard_changed)
        self.fullscreen_button = QPushButton()
        self.fullscreen_button.clicked.connect(self.toggle_fullscreen)
        general_layout.addWidget(self.fullscreen_button)
        self.handheld_hint = QLabel()
        self.handheld_hint.setWordWrap(True)
        self.handheld_hint.setVisible(self.handheld)
        general_layout.addWidget(self.handheld_hint)
        self.fullscreen_shortcut = QShortcut(QKeySequence("F11"), self)
        self.fullscreen_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self.fullscreen_shortcut.activated.connect(self.toggle_fullscreen)
        appearance = QFrame()
        appearance.setObjectName("dashboardPanel")
        appearance_layout = QVBoxLayout(appearance)
        self.appearance_heading = QLabel()
        self.appearance_heading.setObjectName("sectionHeading")
        appearance_layout.addWidget(self.appearance_heading)
        appearance_form = QFormLayout()
        appearance_form.addRow(self.theme_label, self.theme)
        appearance_layout.addLayout(appearance_form)
        self.theme_hint = QLabel()
        self.theme_hint.setWordWrap(True)
        appearance_layout.addWidget(self.theme_hint)
        self.theme_tools_toggle = QPushButton()
        self.theme_tools_toggle.setCheckable(True)
        appearance_layout.addWidget(self.theme_tools_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.theme_tools_panel = QWidget()
        theme_tools = QVBoxLayout(self.theme_tools_panel)
        theme_tools.setContentsMargins(0, 0, 0, 0)
        self.edit_theme_button = QPushButton()
        self.edit_theme_button.clicked.connect(self.edit_theme)
        theme_tools.addWidget(self.edit_theme_button)
        self.import_theme_button = QPushButton()
        self.export_theme_button = QPushButton()
        self.delete_theme_button = QPushButton()
        self.import_theme_button.clicked.connect(self.import_theme)
        self.export_theme_button.clicked.connect(self.export_theme)
        self.delete_theme_button.clicked.connect(self.delete_theme)
        transfers = QHBoxLayout()
        for button in (self.import_theme_button, self.export_theme_button):
            transfers.addWidget(button)
        theme_tools.addLayout(transfers)
        theme_tools.addWidget(self.delete_theme_button)
        appearance_layout.addWidget(self.theme_tools_panel)
        self.theme_tools_toggle.toggled.connect(self.set_theme_tools_expanded)
        self.theme_tools_panel.hide()
        sections.addWidget(appearance)
        self.profile_backup = ProfileBackupPanel(
            profile_paths or Paths.discover(), self.request_profile_export,
            export_available=profile_paths is not None,
            request_restore=self.request_profile_restore if profile_paths is not None else None,
        )
        sections.addWidget(self.profile_backup)
        self.developer_settings_toggle = QPushButton()
        self.developer_settings_toggle.setCheckable(True)
        sections.addWidget(self.developer_settings_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.developer_settings_panel = QFrame()
        self.developer_settings_panel.setObjectName("dashboardPanel")
        developer = QVBoxLayout(self.developer_settings_panel)
        self.developer_settings_hint = QLabel()
        self.developer_settings_hint.setWordWrap(True)
        developer.addWidget(self.developer_settings_hint)
        self.palette_button = QPushButton()
        self.palette_button.clicked.connect(self.show_palette)
        developer.addWidget(self.palette_button)
        sections.addWidget(self.developer_settings_panel)
        self.developer_settings_toggle.toggled.connect(self.set_developer_settings_expanded)
        self.developer_settings_panel.hide()
        sections.addStretch()
        self.stack.addWidget(page)
        self.tools = ToolsPage(self.show_page)
        self.stack.addWidget(self.tools)
        self.steam_records = self.library.steam_records
        self.steam = SteamPage(self.steam_records)
        self.steam.open_library = lambda: self.show_page("library")
        self.stack.addWidget(self.steam)
        self.nav.currentRowChanged.connect(self.navigation_changed)
        self.language.currentIndexChanged.connect(self.refresh_language)
        self.theme.currentIndexChanged.connect(self.refresh_theme)
        self.library.play_button.setProperty("primaryAction", True)
        self.downloads.analysis_button.setProperty("primaryAction", True)
        self.storage.scan_button.setProperty("primaryAction", True)
        self.setStyleSheet(WINDOW_STYLE)
        self.refresh_language()
        self.refresh_theme()
        geometry = settings.value("geometry")
        if isinstance(geometry, QByteArray):
            self.restoreGeometry(geometry)
        self._navigation_ready = True
        self.apply_navigation_layout(force=True)
        if self.controller_enabled.isChecked():
            self.controller.start()
        self.keyboard_access.set_enabled(self.effective_keyboard)

    @property
    def effective_keyboard(self):
        return self.handheld or self.keyboard_enabled.isChecked()

    def toggle_fullscreen(self):
        if QApplication.activeModalWidget() is None and QApplication.activePopupWidget() is None:
            self.set_fullscreen(not self.isFullScreen())

    def set_fullscreen(self, enabled):
        if bool(enabled) == self.isFullScreen():
            return
        if enabled:
            self._normal_geometry = self.saveGeometry()
            self.showFullScreen()
        else:
            self.showNormal()
            if self._normal_geometry is not None:
                self.restoreGeometry(self._normal_geometry)
                self._normal_geometry = None
        self.update_fullscreen_controls()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "fullscreen_button"):
            self.update_fullscreen_controls()

    def update_fullscreen_controls(self):
        self.fullscreen_button.setText(self.theme_text(
            "Exit fullscreen (F11)" if self.isFullScreen() else "Fullscreen (F11)",
            "Выйти из полноэкранного режима (F11)" if self.isFullScreen() else "Полноэкранный режим (F11)",
        ))
        self.exit_fullscreen.setText("↙" if self.compact_navigation else self.fullscreen_button.text())
        self.exit_fullscreen.setToolTip(self.fullscreen_button.text())
        self.exit_fullscreen.setAccessibleName(self.fullscreen_button.text())
        self.exit_fullscreen.setVisible(self.isFullScreen())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._navigation_ready:
            self.apply_navigation_layout()

    def navigation_layout_changed(self):
        self.settings.setValue("ui/navigation_layout", self.navigation_layout.currentData())
        self.settings.sync()
        if self._navigation_ready:
            self.apply_navigation_layout(force=True)

    def apply_navigation_layout(self, *, force=False):
        mode = self.navigation_layout.currentData()
        compact = mode == "compact" or (
            mode == "auto" and (self.handheld or self.width() < COMPACT_NAV_WIDTH)
        )
        if compact == self.compact_navigation and not force:
            return
        self.compact_navigation = compact
        self.sidebar.setMinimumWidth(0)
        self.sidebar.setMaximumWidth(16777215)
        self.nav.setMinimumWidth(0)
        self.nav.setMaximumWidth(16777215)
        self.navigation_delegate.compact = compact
        if compact:
            self.sidebar.setFixedWidth(64)
            self.brand.hide()
            self.brand_mark.setFixedSize(64, 48)
            self.nav.setIconSize(QSize(26, 26))
        else:
            self.sidebar.setMaximumWidth(260)
            self.nav.setMinimumWidth(180)
            self.nav.setMaximumWidth(260)
            self.brand.show()
            self.brand_mark.setFixedSize(52, 48)
            self.nav.setIconSize(QSize(22, 22))
        self.brand_mark.setPixmap(brand_pixmap(compact, self.brand_mark.devicePixelRatioF()))
        self.brand.setToolTip("GameUnfold")
        self.update_navigation_visibility()
        self.nav.doItemsLayout()
        self.nav.viewport().update()
        self.update_fullscreen_controls()

    def add_game(self):
        dialog = AddGameDialog(self, self.language.currentData() == "ru")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.route_add_game(dialog.source, dialog.source_path)

    def route_add_game(self, source, path=None):
        if source in ("exe", "folder"):
            if self.library.busy or self.library.close_when_done:
                return
            self.library.close_game_page()
            self.show_page("library")
            if source == "exe":
                if path:
                    self.library.edit_dialog(Path(path).stem, path)
                else:
                    self.library.import_exe()
            else:
                self.library.import_folder()
        elif source in ("installer", "archive"):
            if self.analysis.busy or self.analysis.close_when_done:
                return
            self.show_page("installations")
            if source == "installer":
                if path:
                    self.analysis.enqueue(Path(path).parent)
                else:
                    self.analysis.choose_folder()
            else:
                if path:
                    self.analysis.choose_archive(initial=path)
                else:
                    self.analysis.choose_archive()
        elif source == "steam":
            self.show_page("steam")
        elif source == "download":
            self.show_page("downloads")

    def analyze_download(self, folder, show=False):
        accepted = self.analysis.enqueue(folder)
        if accepted and show:
            self.show_page("installations")
        return accepted

    def resume_home_game(self, game_id):
        if self.library.busy or self.library.close_when_done or self.library.launch_busy():
            return
        self.show_home_game(game_id)
        game = self.library.selected()
        if game is not None and game.id == game_id and self.library.play_button.isEnabled():
            self.library.play_game()

    def show_home_game(self, game_id):
        self.library.search.clear()
        self.library.favorites.setChecked(False)
        self.show_imported_game(game_id)
        game = self.library.selected()
        if game is not None and game.id == game_id:
            self.library.open_game_page()

    def show_imported_game(self, game_id):
        self.library.close_game_page()
        if self.library.source_filter.currentData() == "steam":
            self.library.source_filter.setCurrentIndex(0)
        self.show_page("library")
        self.library.refresh()
        row = next((i for i, game in enumerate(self.library.games) if game.id == game_id), -1)
        if row >= 0:
            self.library.list.setCurrentRow(row)

    def show_game_prefix(self, game):
        if self.prefixes.busy:
            return
        self.show_page("prefixes")
        self.prefixes.refresh()
        row = next((i for i, g in enumerate(self.prefixes.games) if g.id == game.id), -1)
        self.prefixes.list.setCurrentRow(row)
        self.prefixes.open_prefix()

    def find_game(self, key):
        return next((g for g in self.library.library.list() if g.prefix_key == key), None)

    def play_library_game(self, game, runner, executable=None, winetricks=()):
        if self.launch.busy or self.prefixes.busy or self.launch.runner_removal_busy():
            self.library.fail(self.library.tr_text("Launch is busy", "Запуск уже выполняется"))
            return
        origin = self.current_page()
        if self.launch.launch_exe(
            executable or game.executable, runner, game.gamemode and not winetricks,
            game.mangohud and not winetricks, game=game, winetricks=winetricks,
        ):
            ordinary = (not winetricks and (executable or game.executable) == game.executable
                        and origin in ("library", "home"))
            self.return_page = origin if ordinary else None
            if ordinary:
                self.library.status.setText(self.library.tr_text(
                    "Game launch in progress. See Test launch for controls and logs.",
                    "Игра запускается. Управление и журналы — в разделе тестового запуска.",
                ))
            else:
                self.show_page("launch")

    def return_from_launch(self, clean_exit):
        origin, self.return_page = self.return_page, None
        if origin is not None and not self.launch.close_when_done:
            self.library.status.setText(self.launch.status.text())
            if not clean_exit and self.current_page() != "launch":
                self.library.fail(self.library.tr_text(
                    "Launch stopped or failed. See Test launch for details.",
                    "Запуск остановлен или завершился ошибкой. Подробности — в тестовом запуске.",
                ))
        if (clean_exit and origin is not None and self.current_page() == "launch"
                and not self.launch.close_when_done):
            self.show_page(origin)
            self.nav.setFocus(Qt.FocusReason.OtherFocusReason)

    def open_storage_runner(self, path):
        self.proton.focus_runner(path)
        if self.current_page() == "proton":
            self.proton.refresh()
        else:
            self.show_page("proton")

    def current_page(self):
        index = self.stack.currentIndex()
        return PAGE_IDS[index] if 0 <= index < len(PAGE_IDS) else "home"

    def show_page(self, key):
        row = self.nav_rows[key]
        self.nav.item(row).setHidden(False)
        self.nav.setCurrentRow(row)

    def toggle_navigation_mode(self):
        self.set_advanced_navigation(not self.advanced_navigation)

    def set_advanced_navigation(self, enabled):
        self.advanced_navigation = bool(enabled)
        self.advanced_menu_check.blockSignals(True)
        self.advanced_menu_check.setChecked(self.advanced_navigation)
        self.advanced_menu_check.blockSignals(False)
        self.settings.setValue("ui/advanced_navigation", self.advanced_navigation)
        self.settings.sync()
        self.update_navigation_visibility()

    def update_navigation_visibility(self):
        current = self.current_page()
        visible = set(PAGE_IDS) if self.advanced_navigation else BASIC_NAV | {current}
        ru = self.language.currentData() == "ru"
        for key, row in self.nav_rows.items():
            item = self.nav.item(row)
            label = PAGES[PAGE_INDEX[key]][int(ru)]
            item.setHidden(key not in visible)
            item.setText("" if self.compact_navigation else label)
            item.setToolTip(label)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, label)
        for label, keys in NAV_GROUPS:
            header = self.nav_headers[label]
            header.setHidden(self.compact_navigation or not any(key in visible for key in keys))
            if keys[0] == "tools" and not self.advanced_navigation:
                header.setText("Помощь и инструменты" if ru else "Help and tools")
            else:
                header.setText(label[int(ru)])
        if self.advanced_navigation:
            self.navigation_mode.setText("Обычное меню" if ru else "Simplify menu")
            self.navigation_mode.setToolTip(
                "Скрыть дополнительные разделы меню" if ru else "Hide extra navigation entries"
            )
        else:
            self.navigation_mode.setText("Расширенное меню" if ru else "Show advanced menu")
            self.navigation_mode.setToolTip(
                "Показать все разделы приложения" if ru else "Show all application sections"
            )
        self.navigation_mode.setAccessibleName(self.navigation_mode.text())
        if self.compact_navigation:
            self.navigation_mode.setText("−" if self.advanced_navigation else "+")

    def navigation_changed(self, row):
        item = self.nav.item(row) if row >= 0 else None
        key = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if key not in PAGE_INDEX:
            return
        index = PAGE_INDEX[key]
        self.stack.setCurrentIndex(index)
        self.update_navigation_visibility()
        self.page_changed(index)

    def rebuild_navigation(self, ru):
        current = self.current_page()
        self.nav.blockSignals(True)
        self.nav.clear()
        self.nav_rows.clear()
        self.nav_headers.clear()
        for label, keys in NAV_GROUPS:
            header = QListWidgetItem(label[int(ru)])
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            font = header.font()
            font.setBold(True)
            header.setFont(font)
            self.nav.addItem(header)
            self.nav_headers[label] = header
            for key in keys:
                item = QListWidgetItem(PAGES[PAGE_INDEX[key]][int(ru)])
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setIcon(outline_icon(key, QApplication.palette()))
                self.nav_rows[key] = self.nav.count()
                self.nav.addItem(item)
        self.show_page(current)
        self.update_navigation_visibility()
        self.nav.blockSignals(False)

    def page_changed(self, index):
        if index == 0:
            self.home.refresh()
        elif index == 1:
            self.library.refresh()
        elif index == 4:
            self.proton.refresh()
        elif index == 5:
            self.hardware.refresh()
        elif index == 7:
            self.diagnostics.refresh()
        elif index == 8:
            self.graphics.refresh()
        elif index == 9:
            self.launch.refresh()
        elif index == 10:
            self.prefixes.refresh()
        elif PAGE_IDS[index] == "steam":
            self.steam.load_saved()
            self.steam.render()

    def refresh_language(self):
        ru = self.language.currentData() == "ru"
        self.settings.setValue("language", self.language.currentData())
        self.rebuild_navigation(ru)
        self.downloads.set_language(ru)
        self.analysis.set_language(ru)
        self.hardware.set_language(ru)
        self.diagnostics.set_language(ru)
        self.graphics.set_language(ru)
        self.proton.set_language(ru)
        self.storage.set_language(ru)
        self.launch.set_language(ru)
        self.library.set_language(ru)
        self.prefixes.set_language(ru)
        self.home.set_language(ru)
        self.tools.set_language(ru)
        self.steam.set_language(ru)
        self.profile_backup.set_language(ru)
        self.settings_heading.setText("Настройки" if ru else "Settings")
        self.general_heading.setText("Общие" if ru else "General")
        self.appearance_heading.setText("Оформление" if ru else "Appearance")
        self.advanced_menu_check.setText("Показывать расширенное меню" if ru else "Show advanced menu")
        self.touch_controls.setText("Увеличенные элементы для сенсорного экрана" if ru else "Larger touch controls")
        self.touch_controls.setToolTip(self.theme_text(
            "Increase control sizes without changing the color theme.",
            "Увеличить элементы управления без изменения цветовой темы.",
        ))
        self.controller_enabled.setText("Управление геймпадом" if ru else "Gamepad navigation")
        self.controller_enabled.setToolTip(self.theme_text(
            "Optional SDL2 controller input; disable if Steam Input already maps a gamepad to keys.",
            "Ввод через SDL2; отключи, если Steam Input уже преобразует кнопки в клавиши.",
        ))
        self.render_controller_status(self.controller.status)
        self.keyboard_enabled.setText("Экранная клавиатура" if ru else "On-screen keyboard")
        self.handheld_hint.setText(self.theme_text(
            "Handheld session: larger controls, screen keyboard and compact automatic menu. "
            "Saved desktop preferences are unchanged. Steam Input or optional SDL2 input can be used.",
            "Портативный сеанс: крупные элементы, экранная клавиатура и компактное автоматическое меню. "
            "Настройки ПК не изменены. Можно использовать Steam Input или необязательный ввод SDL2.",
        ))
        self.update_fullscreen_controls()
        self.keyboard_enabled.setToolTip(self.theme_text(
            "In editable text fields: keyboard icon, F8 or gamepad X. Apply text separately.",
            "В полях ввода: значок клавиатуры, F8 или X на геймпаде. Текст применяется отдельно.",
        ))
        self.language_label.setText("Язык" if ru else "Language")
        self.navigation_layout_label.setText("Вид меню" if ru else "Menu layout")
        for i, (_, en, russian) in enumerate(NAV_LAYOUTS):
            self.navigation_layout.setItemText(i, russian if ru else en)
        self.theme_label.setText("Тема" if ru else "Theme")
        self.theme_hint.setText(self.theme_text(
            "Changes apply immediately. Custom themes can be created or imported below.",
            "Изменения применяются сразу. Ниже можно создать или импортировать свою тему.",
        ))
        self.developer_settings_hint.setText(self.theme_text(
            "Inspect the active palette and its color roles.",
            "Просмотр текущей палитры и назначения цветов.",
        ))
        self.set_theme_tools_expanded(self.theme_tools_toggle.isChecked())
        self.set_developer_settings_expanded(self.developer_settings_toggle.isChecked())
        for i, (_, en, russian) in enumerate(THEMES):
            self.theme.setItemText(i, russian if ru else en)
        self.palette_button.setText("Инспектор палитры" if ru else "Palette inspector")
        self.edit_theme_button.setText("Создать / изменить тему" if ru else "Create / edit theme")
        self.import_theme_button.setText("Импорт темы" if ru else "Import theme")
        self.export_theme_button.setText("Экспорт темы" if ru else "Export theme")
        self.delete_theme_button.setText("Удалить пользовательскую тему" if ru else "Delete saved theme")
        self.refresh_accessibility()
        self.settings.sync()

    def refresh_accessibility(self):
        for label, widget in (
            (self.language_label, self.language), (self.theme_label, self.theme),
            (self.navigation_layout_label, self.navigation_layout),
            (self.launch.exe_label, self.launch.exe), (self.launch.runner_label, self.launch.runner),
            (self.graphics.choice_label, self.graphics.choice), (self.graphics.mode_label, self.graphics.mode),
        ):
            label.setBuddy(widget)
            widget.setAccessibleName(label.text())
        for widget, en, ru in (
            (self.nav, "Application navigation", "Навигация приложения"),
            (self.library.search, "Search game library", "Поиск в библиотеке игр"),
            (self.library.list, "Game library", "Библиотека игр"),
            (self.library.source_filter, "Game source", "Источник игр"),
            (self.library.order, "Game sort order", "Сортировка игр"),
            (self.library.view, "Library display mode", "Вид библиотеки"),
            (self.home.recent, "Recently played games", "Недавние игры"),
            (self.home.favorites, "Favorite games", "Избранные игры"),
            (self.downloads.table, "Download tasks", "Задачи загрузки"),
            (self.analysis.history, "Installation analysis history", "История анализа установок"),
            (self.analysis.output, "Installation analysis report", "Отчёт анализа установки"),
            (self.steam.search, "Search Steam games", "Поиск игр Steam"),
            (self.steam.table, "Discovered Steam games", "Найденные игры Steam"),
            (self.steam.issues, "Steam scan warnings", "Предупреждения поиска Steam"),
            (self.storage.categories, "Storage categories", "Категории хранилища"),
            (self.storage.details, "Storage paths", "Каталоги хранилища"),
            (self.storage.filesystems, "Filesystems", "Файловые системы"),
            (self.storage.cleanup, "Cleanup candidates", "Кандидаты очистки"),
            (self.proton.installed_list, "Installed Proton versions", "Установленные версии Proton"),
            (self.proton.provider, "Proton release source", "Источник релизов Proton"),
            (self.proton.release_list, "Available Proton releases", "Доступные релизы Proton"),
            (self.prefixes.list, "Game environments", "Игровые окружения"),
            (self.hardware.output, "Hardware report", "Отчёт оборудования"),
            (self.diagnostics.output, "Diagnostics report", "Отчёт диагностики"),
            (self.graphics.output, "Graphics configuration report", "Отчёт конфигурации графики"),
            (self.launch.monitor_view, "GPU evidence report", "Отчёт наблюдений GPU"),
            (self.launch.output, "Launch log", "Журнал запуска"),
        ):
            widget.setAccessibleName(self.theme_text(en, ru))

    def set_theme_tools_expanded(self, expanded):
        self.theme_tools_panel.setVisible(expanded)
        self.theme_tools_toggle.setText(self.theme_text(
            "Hide custom theme tools" if expanded else "Custom theme tools",
            "Скрыть инструменты тем" if expanded else "Пользовательские темы",
        ))

    def set_developer_settings_expanded(self, expanded):
        self.developer_settings_panel.setVisible(expanded)
        self.developer_settings_toggle.setText(self.theme_text(
            "Hide developer tools" if expanded else "Developer tools",
            "Скрыть инструменты разработчика" if expanded else "Инструменты разработчика",
        ))

    def theme_data(self):
        key = self.theme.currentData()
        if key.startswith("user:"):
            return "custom", self.theme_collection.get(key[5:])
        return key, self.custom_theme

    def theme_text(self, en, ru):
        return ru if self.language.currentData() == "ru" else en

    def theme_error(self, error):
        QMessageBox.warning(self, "GameUnfold", str(error))

    def show_palette(self):
        mode, custom = self.theme_data()
        dialog = PaletteDialog(
            self, mode, QApplication.palette(), self.language.currentData() == "ru", custom,
        )
        dialog.exec()

    def store_named_theme(self, name, colors):
        name = validate_name(name)
        updated = dict(self.theme_collection)
        updated[name] = colors
        save_collection(self.settings, updated)
        self.theme_collection = updated
        key = "user:" + name
        if self.theme.findData(key) < 0:
            self.theme.addItem(name, key)
        self.theme.setCurrentIndex(self.theme.findData(key))
        self.refresh_theme()

    def confirm_replace_theme(self, name):
        return name not in self.theme_collection or QMessageBox.question(
            self, "GameUnfold",
            self.theme_text("Replace saved theme? ", "Заменить сохранённую тему? ") + name,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def edit_theme(self):
        mode, custom = self.theme_data()
        colors = palette_colors(mode, QApplication.palette(), custom)
        dialog = ThemeEditor(self, colors, self.system_palette, self.language.currentData() == "ru")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        key = self.theme.currentData()
        name, accepted = QInputDialog.getText(
            self, "GameUnfold", self.theme_text("Theme name", "Название темы"),
            text=key[5:] if key.startswith("user:") else self.theme.currentText(),
        )
        if not accepted:
            return
        try:
            name = validate_name(name)
            if self.confirm_replace_theme(name):
                self.store_named_theme(name, dialog.colors)
        except ValueError as error:
            self.theme_error(error)

    def import_theme(self):
        path, _ = QFileDialog.getOpenFileName(self, self.import_theme_button.text(), "", "JSON (*.json)")
        if not path:
            return
        try:
            name, colors = read_theme(path)
            if self.confirm_replace_theme(name):
                self.store_named_theme(name, colors)
        except (OSError, ValueError, TypeError, RecursionError) as error:
            self.theme_error(error)

    def export_theme(self):
        path, _ = QFileDialog.getSaveFileName(
            self, self.export_theme_button.text(), "", "JSON (*.json)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        mode, custom = self.theme_data()
        try:
            write_theme(path, self.theme.currentText(), palette_colors(mode, QApplication.palette(), custom))
        except (OSError, ValueError, TypeError) as error:
            self.theme_error(error)

    def delete_theme(self):
        key = self.theme.currentData()
        if not key.startswith("user:"):
            return
        name = key[5:]
        if QMessageBox.question(
            self, "GameUnfold", self.theme_text("Delete saved theme? ", "Удалить сохранённую тему? ") + name,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        updated = dict(self.theme_collection)
        updated.pop(name, None)
        save_collection(self.settings, updated)
        self.theme_collection = updated
        self.theme.setCurrentIndex(self.theme.findData("system"))
        self.theme.removeItem(self.theme.findData(key))

    def refresh_theme(self):
        key = self.theme.currentData()
        self.settings.setValue("theme", key)
        mode, custom = self.theme_data()
        app = QApplication.instance()
        palette = build_palette(mode, self.system_palette, custom)
        app.setPalette(palette)
        self.setPalette(palette)
        self.apply_control_style(mode, custom, palette)
        for page_id, row in self.nav_rows.items():
            self.nav.item(row).setIcon(outline_icon(page_id, palette))
        self.delete_theme_button.setEnabled(key.startswith("user:"))
        self.delete_theme_button.setVisible(key.startswith("user:"))
        self.settings.sync()

    def keyboard_changed(self, checked):
        self.settings.setValue("ui/screen_keyboard", bool(checked))
        self.settings.sync()
        self.keyboard_access.set_enabled(self.effective_keyboard)

    def controller_changed(self, checked):
        self.settings.setValue("ui/controller_enabled", bool(checked))
        self.settings.sync()
        if checked:
            self.controller.start()
        else:
            self.controller.stop()
        self.render_controller_status(self.controller.status)

    def render_controller_status(self, status):
        messages = {
            "disabled": ("Gamepad input disabled.", "Ввод с геймпада отключён."),
            "unavailable": ("SDL2 unavailable. Keyboard and mouse still work.",
                            "SDL2 недоступна. Клавиатура и мышь работают."),
            "waiting": ("Waiting for a compatible controller.", "Ожидание совместимого геймпада."),
            "connected": ("Controller connected.", "Геймпад подключён."),
        }
        text = self.theme_text(*messages[status])
        if self.controller_enabled.isChecked():
            text += "\n" + self.theme_text(
                "D-pad: move; LB/RB: focus; A: activate; B: back; X: on-screen keyboard (if enabled). "
                "Move focus before confirming a dialog. Use keyboard for menus.",
                "Крестовина: навигация; LB/RB: фокус; A: действие; B: назад; X: экранная клавиатура (если включена). "
                "Перед подтверждением диалога перемести фокус. Для меню используй клавиатуру.",
            )
        self.controller_status.setText(text)

    def touch_controls_changed(self, checked):
        self.settings.setValue("ui/touch_controls", bool(checked))
        self.settings.sync()
        mode, custom = self.theme_data()
        self.apply_control_style(mode, custom, QApplication.palette())

    def apply_control_style(self, mode, custom, palette):
        style = WINDOW_STYLE if mode == "system" else semantic_style(
            palette_colors(mode, palette, custom),
        )
        if self.handheld or self.touch_controls.isChecked():
            style += TOUCH_STYLE
        self.setStyleSheet(style)

    def background_pages(self):
        return (self.hardware, self.diagnostics, self.graphics, self.proton,
                self.launch, self.library, self.prefixes, self.analysis, self.storage, self.steam)

    def request_profile_export(self, destination):
        if self.profile_paths is None or any(page.busy for page in self.background_pages()):
            QMessageBox.warning(self, "GameUnfold", self.theme_text(
                "Finish active operations before creating a backup.",
                "Заверши активные операции перед созданием копии.",
            ))
            return
        self.profile_export = destination
        if not self.close():
            self.profile_export = None

    def request_profile_restore(self, source, safety, pin):
        if self.profile_paths is None or any(page.busy for page in self.background_pages()):
            QMessageBox.warning(self, "GameUnfold", self.theme_text(
                "Finish active operations before restoring.",
                "Заверши активные операции перед восстановлением.",
            ))
            return
        self.profile_restore_request = (source, safety, pin)
        if not self.close():
            self.profile_restore_request = None

    def closeEvent(self, event):
        pages = self.background_pages()
        if any(page.busy for page in pages):
            for page in pages:
                page.close_when_done = True
            self.proton.cancel()
            self.launch.cancel()
            self.analysis.cancel()
            self.storage.cancel()
            self.steam.cancel()
            event.ignore()
            return
        self.keyboard_access.set_enabled(False)
        self.controller.stop()
        self.downloads.shutdown()
        self.settings.setValue(
            "geometry", self._normal_geometry if self._normal_geometry is not None else self.saveGeometry(),
        )
        self.settings.sync()
        super().closeEvent(event)


def main():
    handheld = "--handheld" in sys.argv[1:]
    app = QApplication([arg for index, arg in enumerate(sys.argv) if index == 0 or arg != "--handheld"])
    app.setApplicationName("GameUnfold")
    app.setWindowIcon(application_icon())
    app.setOrganizationName("GameUnfold")
    paths = Paths.discover()
    paths.prepare()
    try:
        with profile_restore.profile_lock(paths):
            return run_launcher(app, paths, handheld)
    except (OSError, ValueError):
        # A pending transaction must be recovered before opening the library.
        QMessageBox.warning(app.activeWindow(), "GameUnfold",
                            "Profile is locked or restoration is incomplete. "
                            "Close other instances. See GU-042 rollback instructions.\n"
                            "Профиль занят или восстановление не завершено. "
                            "Закрой другие экземпляры. См. инструкцию GU-042.")
        return 1


def run_launcher(app, paths, handheld):
    database = paths.data / "library.sqlite3"
    try:
        initialize(database)
    except (sqlite3.Error, RuntimeError):
        QMessageBox.critical(
            None, "GameUnfold",
            "Could not open the game library. Keep a copy of library.sqlite3 and see "
            "the profile recovery instructions.\n\n"
            "Не удалось открыть библиотеку игр. Сохраните копию library.sqlite3 "
            "и обратитесь к инструкции по восстановлению профиля.",
        )
        return 1
    settings = QSettings(str(paths.config / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, database, handheld=handheld, profile_paths=paths)
    QTimer.singleShot(0, window.downloads.connect_engine)
    # Let Python handle terminal interrupts without interrupting Qt widget callbacks.
    interrupted = False

    def request_exit(_signum, _frame):
        nonlocal interrupted
        interrupted = True

    def poll_exit():
        if interrupted:
            window.close()

    previous = signal.signal(signal.SIGINT, request_exit)
    timer = QTimer(app)
    timer.timeout.connect(poll_exit)
    timer.start(100)
    try:
        window.show()
        if handheld:
            window.set_fullscreen(True)
        result = app.exec()
        timer.stop()
        destination = window.profile_export
        restore = window.profile_restore_request
        ru = window.language.currentData() == "ru"
        if (destination is not None or restore is not None) and not interrupted and result == 0:
            # Close handlers flushed settings and stopped workers; destroy the UI before export.
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            del settings
            app.setQuitOnLastWindowClosed(False)
            if restore is not None:
                count = run_operation(lambda: profile_restore.restore_locked(paths, *restore),
                                      ru, restoring=True)
            else:
                count = run_operation(lambda: profile_backup.create(paths, destination), ru)
            if count is None:
                return 1
        return 130 if interrupted else result
    finally:
        timer.stop()
        signal.signal(signal.SIGINT, previous)

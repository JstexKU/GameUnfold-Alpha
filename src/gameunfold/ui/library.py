"""Import existing local games without touching their files."""
import json
import sqlite3
from dataclasses import replace
from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QProcess,
    QProcessEnvironment,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QDesktopServices, QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gameunfold.graphics.selection import plan_gpu
from gameunfold.hardware.probe import detect_gpus
from gameunfold.library import health
from gameunfold.library.compatibility import Compatibility, appid
from gameunfold.library.covers import (
    MAX_BULK_COVERS,
    CoverCache,
    CoverUnavailable,
    download_missing_covers,
    missing_cover_ids,
    preferred_cover,
)
from gameunfold.library.environment import GameEnvironment
from gameunfold.library.local import Library, filter_games, scan_folder
from gameunfold.library.manual_metadata import LocalMetadata, ManualMetadata, effective
from gameunfold.library.metadata import MetadataCache, search, search_term
from gameunfold.library.steam_covers import local_cover
from gameunfold.library.steam_records import SteamRecords
from gameunfold.library.telemetry import Telemetry
from gameunfold.runners.adaptive_apply import commit as commit_adaptive
from gameunfold.runners.adaptive_apply import history as adaptive_history
from gameunfold.runners.adaptive_apply import prepare as prepare_adaptive
from gameunfold.runners.adaptive_preview import preview
from gameunfold.runners.gamemode_diagnostics import diagnostic_lines
from gameunfold.runners.overlay import METRICS, POSITIONS, Overlay, tool_status
from gameunfold.runners.preflight import game_checks
from gameunfold.runners.profiles import MODES, Profile
from gameunfold.runners.profiles import resolve as resolve_profile
from gameunfold.runners.proton import Proton, discover, managed_root, valid_proton
from gameunfold.runners.recommend import recommend, recommend_new
from gameunfold.runners.releases import managed_lock
from gameunfold.runners.rollback import preview as rollback_preview
from gameunfold.runners.rollback import restore as rollback_restore
from gameunfold.runners.steam import clients as steam_clients
from gameunfold.runners.steam import dispatch as dispatch_steam
from gameunfold.storage.log_inventory import inventory
from gameunfold.storage.paths import Paths
from gameunfold.ui.benchmark import BenchmarkDialog
from gameunfold.ui.covers import normalize_cover
from gameunfold.ui.environment import EnvironmentDialog
from gameunfold.ui.icons import outline_icon
from gameunfold.ui.launch import LaunchThread
from gameunfold.ui.library_health import LibraryHealthDialog
from gameunfold.ui.metadata import LocalMetadataDialog, confirm_metadata, local_text
from gameunfold.ui.page_layout import fit_dialog, scrollable_layout
from gameunfold.ui.posters import SOURCE_ROLE, PosterDelegate
from gameunfold.ui.rollback import RollbackHistoryDialog
from gameunfold.ui.rollback import confirm as confirm_rollback
from gameunfold.ui.telemetry import TelemetryDialog

METADATA_TIMEOUT = object()
COVER_UNAVAILABLE = object()


def cover_icon(path):
    if not path:
        return QIcon()
    source = Path(path)
    try:
        if not source.is_file() or source.stat().st_size > 20 * 1024**2:
            return QIcon()
    except OSError:
        return QIcon()
    return image_icon(QImageReader(str(source)))


def image_icon(reader):
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 32_000_000:
        return QIcon()
    size.scale(QSize(200, 280), Qt.AspectRatioMode.KeepAspectRatio)
    reader.setScaledSize(size)
    image = reader.read()
    return QIcon(QPixmap.fromImage(image)) if not image.isNull() else QIcon()


def steam_cover_icon(game):
    raw = local_cover(game)
    if raw is None:
        return QIcon()
    buffer = QBuffer()
    buffer.setData(QByteArray(raw))
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return QIcon()
    return image_icon(QImageReader(buffer))


class GameDialog(QDialog):
    def __init__(
        self, parent, title, executable, runner="", gamemode=False, mangohud=False,
        gpu="", arguments="",
    ):
        super().__init__(parent)
        self.tr_text = parent.tr_text
        self.setWindowTitle(self.tr_text("Game properties", "Свойства игры"))
        outer = QVBoxLayout(self)
        self.form_scroll = QScrollArea()
        self.form_scroll.setWidgetResizable(True)
        self.form_scroll.setFrameShape(QFrame.Shape.NoFrame)
        panel = QWidget()
        self.form_scroll.setWidget(panel)
        outer.addWidget(self.form_scroll, 1)
        layout = QFormLayout(panel)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.title = QLineEdit(title)
        self.exe = QLineEdit(executable)
        self.runner = QComboBox()
        self.runner.addItem(self.tr_text("Use default Proton", "Proton по умолчанию"), "")
        for item in parent.runner_options():
            self.runner.addItem(f"{item.name} [{item.source}]", str(item.path))
        if self.runner.findData(runner) < 0:
            self.runner.addItem(runner, runner)
        self.runner.setCurrentIndex(self.runner.findData(runner))
        self.gpu = QComboBox()
        for label, value in (
            (self.tr_text("Global preference", "Общие настройки"), ""),
            (self.tr_text("Automatic", "Автоматически"), "auto"),
            (self.tr_text("System default", "Выбор системы"), "system"),
        ):
            self.gpu.addItem(label, value)
        for device in parent.gpu_options():
            self.gpu.addItem(f"{device.name} [{device.pci}]", device.pci)
        if self.gpu.findData(gpu) < 0:
            self.gpu.addItem(gpu, gpu)
        self.gpu.setCurrentIndex(self.gpu.findData(gpu))
        self.arguments = QLineEdit(arguments)
        self.arguments.setPlaceholderText('--example "value with spaces"')
        self.gamemode = QCheckBox("GameMode")
        self.gamemode.setChecked(gamemode)
        self.mangohud = QCheckBox("MangoHud")
        self.mangohud.setChecked(mangohud)
        layout.addRow(self.tr_text("Title", "Название"), self.title)
        for field, label, callback in (
            (self.exe, self.tr_text("Executable", "Исполняемый файл"), self.choose_exe),
            (self.runner, "Proton", self.choose_runner),
        ):
            row = QHBoxLayout()
            row.addWidget(field, 1)
            button = QPushButton(self.tr_text("Browse", "Выбрать"))
            button.clicked.connect(callback)
            row.addWidget(button)
            layout.addRow(label, row)
        layout.addRow("GPU", self.gpu)
        self.proton_hint = QLabel()
        self.proton_hint.setWordWrap(True)
        layout.addRow(self.proton_hint)
        self.suggest_proton = QPushButton(self.tr_text("Suggest Proton", "Предложить Proton"))
        self.suggest_proton.clicked.connect(self.suggest_runner)
        layout.addRow(self.suggest_proton)
        layout.addRow(self.tr_text("Launch arguments", "Аргументы запуска"), self.arguments)
        layout.addRow(self.gamemode)
        layout.addRow(self.mangohud)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(parent.tr_text("OK", "ОК"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(parent.tr_text("Cancel", "Отмена"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)
        fit_dialog(self, 680, 500)

    def suggest_runner(self):
        parent = self.parent()
        result = recommend_new(
            parent.runner_options(), parent.gpu_options(),
            self.gpu.currentData() or str(parent.settings.value("graphics/preferred", "auto")),
            str(parent.settings.value("proton/default", "")),
        )
        if result.blocked or not result.choices:
            self.proton_hint.setText(self.tr_text(
                "No suggestion. Check Graphics and Proton manager.",
                "Нет рекомендации. Проверь разделы «Графика» и Proton.",
            ))
            return
        choice = result.choices[0]
        path = str(choice.path)
        if self.runner.findData(path) < 0:
            self.runner.addItem(choice.name, path)
        self.runner.setCurrentIndex(self.runner.findData(path))
        self.proton_hint.setText(self.tr_text(
            "Initial suggestion only; compatibility not verified. Save to apply.",
            "Начальная рекомендация; совместимость не проверена. Сохрани для применения.",
        ))

    def choose_exe(self):
        value, _ = QFileDialog.getOpenFileName(
            self, self.tr_text("Select EXE", "Выбрать EXE"),
            self.exe.text(), "Windows (*.exe *.EXE)",
        )
        if value:
            self.exe.setText(value)

    def choose_runner(self):
        value = QFileDialog.getExistingDirectory(self, "Proton", self.runner.currentData())
        if value:
            if self.runner.findData(value) < 0:
                self.runner.addItem(value, value)
            self.runner.setCurrentIndex(self.runner.findData(value))

    def values(self):
        return (
            self.title.text(), self.exe.text(), self.runner.currentData() or None,
            self.gamemode.isChecked(), self.mangohud.isChecked(),
        )


class BulkCoverThread(LaunchThread):
    progress = Signal(int, int)


class LibraryPage(QWidget):
    def __init__(self, settings, database, play):
        super().__init__()
        self.navigate_launch_help = lambda _page: None
        self.settings = settings
        self.library = Library(database)
        self.steam_records = SteamRecords(Path(database).with_suffix(".steam.sqlite3"))
        self.all_steam = ()
        self.visible_steam = ()
        self.steam_error = ""
        self.steam_context = lambda: True
        self.steam_request = None
        self.steam_choices = None
        self.compatibility = Compatibility(Path(database).with_suffix(".compat.sqlite3"))
        self.telemetry = Telemetry(Path(database).with_suffix(".telemetry.sqlite3"))
        self.metadata = MetadataCache(Path(database).with_suffix(".metadata.sqlite3"))
        self.manual_metadata = ManualMetadata(Path(database).with_suffix(".manual-metadata.sqlite3"))
        self.environment = GameEnvironment(Path(database).with_suffix(".environment.sqlite3"))
        self.card_metadata = {}
        self.metadata_retry = None
        self.cover_cache = CoverCache(Paths.discover().cache / "steam-covers")
        self.bulk_cover_result = None
        self.compat_key = None
        self.compat_result = None
        self.play = play
        self.games = []
        self.all_games = []
        self.active_key = lambda: None
        self.launch_busy = lambda: False
        self.open_prefix = None
        self.real_gpus = lambda: ()
        self.ru = False
        self.thread = None
        self.close_when_done = False
        self.scan_result = None
        outer = QVBoxLayout(self)
        self.views = QStackedWidget()
        outer.addWidget(self.views, 1)
        self.browse_page = QWidget()
        self.views.addWidget(self.browse_page)
        self.detail_key = None
        self.steam_detail = None
        self.compact_cards = False
        self.layout_band = None
        self.detail_icons = {}
        self.browse_scroll, layout = scrollable_layout(self.browse_page)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.search = QLineEdit()
        self.source_filter = QComboBox()
        for key in ("all", "local", "steam"):
            self.source_filter.addItem(key, key)
        self.order = QComboBox()
        for key in ("title", "recent", "time"):
            self.order.addItem(key, key)
        self.view = QComboBox()
        for key in ("grid", "list"):
            self.view.addItem(key, key)
        self.view.setCurrentIndex(max(0, self.view.findData(
            settings.value("library/view", "grid")
        )))
        self.favorites = QCheckBox()
        self.list = QListWidget()
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setWordWrap(True)
        self.list.setSpacing(4)
        self.list.setMinimumHeight(200)
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(PosterDelegate(self.list))
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.hide()
        self.selection_summary = QLabel()
        self.selection_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.selection_summary.setWordWrap(True)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.add = QPushButton()
        self.folder = QPushButton()
        self.edit = QPushButton()
        self.remove_button = QPushButton()
        self.add_game_button = QPushButton()
        self.add_game_button.setProperty("primaryAction", True)
        self.play_button = QPushButton()
        self.refresh_button = QPushButton()
        self.favorite_button = QPushButton()
        self.cover_button = QPushButton()
        self.steam_cover_button = QPushButton()
        self.bulk_cover_button = QPushButton()
        self.health_button = QPushButton()
        self.bulk_cover_cancel = QPushButton()
        self.clear_cover = QPushButton()
        self.open_folder = QPushButton()
        self.prefix_button = QPushButton()
        self.log_button = QPushButton()
        self.compat_button = QPushButton()
        self.appid_button = QPushButton()
        self.metadata_button = QPushButton()
        self.compat_refresh_button = QPushButton()
        self.recommend_button = QPushButton()
        self.profile_button = QPushButton()
        self.environment_button = QPushButton()
        self.overlay_button = QPushButton()
        self.tools_button = QPushButton()
        self.overlay_logs_button = QPushButton()
        self.telemetry_button = QPushButton()
        self.log_usage_button = QPushButton()
        self.benchmark_button = QPushButton()
        self.count_label = QLabel()
        self.empty_label = QLabel()
        self.empty_label.setWordWrap(True)
        self.detail_button = QPushButton()
        self.steam_play = QPushButton()
        self.steam_play.setProperty("primaryAction", True)
        self.steam_play.clicked.connect(self.play_steam)
        self.steam_remove = QPushButton()
        self.steam_remove.clicked.connect(self.remove_steam)
        self.steam_button = QPushButton()
        self.steam_button.clicked.connect(lambda: self.navigate_launch_help("steam"))
        self.steam_warning = QLabel()
        self.steam_warning.setTextFormat(Qt.TextFormat.PlainText)
        self.steam_warning.setWordWrap(True)
        self.advanced_button = QPushButton()
        self.advanced_button.setCheckable(True)
        self.advanced = QTabWidget()
        self.browse_header = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.browse_header.addWidget(self.heading, 1)
        self.browse_header_actions = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.browse_header_actions.addWidget(self.add_game_button)
        self.import_menu_button = QPushButton()
        self.import_menu = QMenu(self.import_menu_button)
        self.import_actions = {}
        for key, button in (("exe", self.add), ("folder", self.folder)):
            button.hide()
            action = self.import_menu.addAction(key)
            action.triggered.connect(lambda _checked=False, source=button: source.click())
            self.import_actions[key] = action
        self.import_menu_button.setMenu(self.import_menu)
        self.browse_header_actions.addWidget(self.import_menu_button)
        self.browse_header_actions.addWidget(self.refresh_button)
        self.browse_header.addLayout(self.browse_header_actions)
        layout.addLayout(self.browse_header)
        self.filters = QGridLayout()
        self.filter_widgets = (self.search, self.source_filter, self.order, self.view, self.favorites)
        for index, widget in enumerate(self.filter_widgets):
            self.filters.addWidget(widget, 0, index)
        layout.addLayout(self.filters)
        layout.addWidget(self.count_label)
        bulk_actions = QHBoxLayout()
        bulk_actions.addWidget(self.health_button)
        bulk_actions.addWidget(self.bulk_cover_button)
        bulk_actions.addWidget(self.bulk_cover_cancel)
        bulk_actions.addStretch()
        layout.addLayout(bulk_actions)
        layout.addWidget(self.steam_warning)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.selection_summary)
        self.steam_actions = QGridLayout()
        self.steam_action_widgets = (self.steam_play, self.steam_button, self.steam_remove)
        for index, button in enumerate(self.steam_action_widgets):
            self.steam_actions.addWidget(button, 0, index)
        layout.addLayout(self.steam_actions)
        self.browse_actions = QGridLayout()
        self.browse_action_widgets = (
            self.play_button, self.favorite_button, self.detail_button, self.advanced_button,
        )
        for index, button in enumerate(self.browse_action_widgets):
            self.browse_actions.addWidget(button, 0, index)
        self.play_button.setMinimumHeight(36)
        layout.addLayout(self.browse_actions)
        for buttons in (
            (self.edit, self.open_folder, self.cover_button, self.steam_cover_button, self.clear_cover,
             self.metadata_button, self.remove_button),
            (self.compat_button, self.appid_button, self.compat_refresh_button,
             self.recommend_button, self.profile_button, self.prefix_button),
            (self.overlay_button, self.tools_button, self.overlay_logs_button,
             self.telemetry_button, self.log_usage_button, self.benchmark_button, self.log_button),
        ):
            page = QWidget()
            column = QVBoxLayout(page)
            for index in range(0, len(buttons), 2):
                row = QHBoxLayout()
                for button in buttons[index:index + 2]:
                    row.addWidget(button)
                column.addLayout(row)
            self.advanced.addTab(page, "")
        layout.addWidget(self.advanced)
        layout.addWidget(self.note)
        outer.addWidget(self.status)
        self.build_game_page()
        self.build_steam_page()
        self.detail_button.clicked.connect(self.open_game_page)
        self.list.itemDoubleClicked.connect(lambda _item: self.open_game_page())
        self.advanced.hide()
        self.note.hide()
        self.advanced_button.toggled.connect(self.advanced.setVisible)
        self.advanced_button.toggled.connect(self.note.setVisible)
        self.add.clicked.connect(self.import_exe)
        self.folder.clicked.connect(self.import_folder)
        self.edit.clicked.connect(self.edit_game)
        self.remove_button.clicked.connect(self.remove_game)
        self.play_button.clicked.connect(self.play_game)
        self.refresh_button.clicked.connect(self.refresh)
        self.list.currentRowChanged.connect(self.controls)
        self.favorite_button.clicked.connect(self.toggle_favorite)
        self.cover_button.clicked.connect(self.choose_cover)
        self.steam_cover_button.clicked.connect(self.download_steam_cover)
        self.health_button.clicked.connect(self.check_library_health)
        self.bulk_cover_button.clicked.connect(self.download_bulk_covers)
        self.bulk_cover_cancel.clicked.connect(self.cancel_bulk_covers)
        self.clear_cover.clicked.connect(self.remove_cover)
        self.open_folder.clicked.connect(self.show_folder)
        self.prefix_button.clicked.connect(self.show_prefix)
        self.log_button.clicked.connect(self.show_log)
        self.compat_button.clicked.connect(self.show_compatibility)
        self.appid_button.clicked.connect(self.choose_appid)
        self.metadata_button.clicked.connect(self.show_metadata)
        self.compat_refresh_button.clicked.connect(self.refresh_compatibility)
        self.recommend_button.clicked.connect(self.choose_recommended_runner)
        self.profile_button.clicked.connect(self.choose_profile)
        self.environment_button.clicked.connect(self.edit_environment)
        self.overlay_button.clicked.connect(self.choose_overlay)
        self.tools_button.clicked.connect(self.check_tools)
        self.overlay_logs_button.clicked.connect(self.open_overlay_logs)
        self.telemetry_button.clicked.connect(self.show_telemetry)
        self.log_usage_button.clicked.connect(self.show_log_usage)
        self.benchmark_button.clicked.connect(self.show_benchmarks)
        self.search.textChanged.connect(self.populate)
        self.source_filter.currentIndexChanged.connect(self.populate)
        self.order.currentIndexChanged.connect(self.populate)
        self.favorites.toggled.connect(self.populate)
        self.view.currentIndexChanged.connect(self.change_view)
        self.set_language(False)
        self.change_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "steam_cover"):
            self.reflow(event.size().width())

    def reflow(self, width):
        band = 0 if width < 520 else 1 if width < 850 else 2
        if band == self.layout_band:
            return
        self.layout_band = band
        self.compact_cards = band < 2
        horizontal = QBoxLayout.Direction.LeftToRight
        vertical = QBoxLayout.Direction.TopToBottom
        self.browse_header.setDirection(horizontal if band == 2 else vertical)
        self.browse_header_actions.setDirection(vertical if band == 0 else horizontal)
        for widget in self.filter_widgets:
            self.filters.removeWidget(widget)
        if band == 2:
            for index, widget in enumerate(self.filter_widgets):
                self.filters.addWidget(widget, 0, index)
        else:
            self.filters.addWidget(self.search, 0, 0, 1, 2)
            for index, widget in enumerate(self.filter_widgets[1:]):
                self.filters.addWidget(widget, 1 + index // 2, index % 2)
        for layout, widgets in (
            (self.browse_actions, self.browse_action_widgets),
            (self.steam_actions, self.steam_action_widgets),
        ):
            columns = len(widgets) if band == 2 else 2
            for index, widget in enumerate(widgets):
                layout.removeWidget(widget)
                layout.addWidget(widget, index // columns, index % columns)
        self.apply_card_sizes()
        for cover in (self.game_cover, self.steam_cover):
            cover.setFixedSize(QSize(108, 144) if self.compact_cards else QSize(156, 208))
            icon = self.detail_icons.get(cover)
            if icon is not None:
                cover.setPixmap(icon.pixmap(cover.size()))

    def detail_layout(self, page):
        outer = QVBoxLayout(page)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        panel = QWidget()
        scroll.setWidget(panel)
        outer.addWidget(scroll)
        layout = QVBoxLayout(panel)
        layout.setSpacing(12)
        return layout

    def detail_hero(self, layout, *, cover_controls=False):
        frame = QFrame()
        frame.setObjectName("gameHero")
        row = QHBoxLayout(frame)
        row.setContentsMargins(16, 16, 16, 16)
        row.setSpacing(16)
        cover = QLabel()
        cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover.setObjectName("gameHeroCover")
        cover.setFixedSize(156, 208)
        if cover_controls:
            self.cover_actions_layout = QVBoxLayout()
            self.cover_actions_layout.addWidget(cover, 0, Qt.AlignmentFlag.AlignHCenter)
            row.addLayout(self.cover_actions_layout)
        else:
            row.addWidget(cover, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        source = QLabel()
        source.setObjectName("gameHeroSource")
        source.setTextFormat(Qt.TextFormat.PlainText)
        source.setWordWrap(True)
        column.addWidget(source)
        title = QLabel()
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 26px; font-weight: bold")
        column.addWidget(title)
        summary = QLabel()
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setWordWrap(True)
        column.addWidget(summary)
        column.addStretch()
        row.addLayout(column, 1)
        layout.addWidget(frame)
        return cover, source, title, summary, column

    def detail_action(self, source, layout, *, primary=False):
        action = QPushButton()
        if primary:
            action.setProperty("primaryAction", True)
            action.setMinimumHeight(42)
        action.clicked.connect(lambda _checked=False: self.run_game_action(source))
        layout.addWidget(action)
        self.game_actions.append((source, action))
        return action

    def build_game_page(self):
        self.game_page = QWidget()
        layout = self.detail_layout(self.game_page)
        self.back_button = QPushButton()
        self.back_button.clicked.connect(self.close_game_page)
        layout.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignLeft)
        (self.game_cover, self.game_source, self.game_title,
         self.game_summary, hero) = self.detail_hero(layout, cover_controls=True)
        self.game_actions = []
        self.game_play = self.detail_action(self.play_button, hero, primary=True)
        self.detail_action(self.favorite_button, hero)
        for source in (self.steam_cover_button, self.cover_button, self.clear_cover):
            self.detail_action(source, self.cover_actions_layout)
        self.cover_actions_layout.addStretch()
        self.quick_gamemode = QCheckBox("GameMode")
        self.quick_mangohud = QCheckBox("MangoHud")
        for control in (self.quick_gamemode, self.quick_mangohud):
            hero.addWidget(control)
            control.clicked.connect(self.save_quick_tools)
        self.quick_tools_note = QLabel()
        self.quick_tools_note.setWordWrap(True)
        hero.addWidget(self.quick_tools_note)
        self.game_notice = QLabel()
        self.game_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.game_notice.setWordWrap(True)
        hero.addWidget(self.game_notice)
        self.game_notice.hide()
        self.game_settings_button = QPushButton()
        self.game_settings_button.setCheckable(True)
        layout.addWidget(self.game_settings_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.game_tabs = QTabWidget()
        layout.addWidget(self.game_tabs)
        for index, buttons in enumerate((
            (self.metadata_button,),
            (self.compat_button, self.appid_button, self.compat_refresh_button,
             self.recommend_button),
            (self.profile_button, self.environment_button, self.overlay_button, self.tools_button,
             self.overlay_logs_button, self.telemetry_button, self.benchmark_button),
            (self.edit, self.open_folder, self.prefix_button, self.cover_button, self.steam_cover_button,
             self.clear_cover, self.log_button, self.log_usage_button, self.remove_button),
        )):
            tab = QWidget()
            column = QVBoxLayout(tab)
            if index == 0:
                self.game_description = QLabel()
                self.game_description.setTextFormat(Qt.TextFormat.PlainText)
                self.game_description.setWordWrap(True)
                column.addWidget(self.game_description)
                self.readiness_button = QPushButton()
                self.readiness_button.clicked.connect(self.check_game_readiness)
                column.addWidget(self.readiness_button)
                self.game_readiness = QLabel()
                self.game_readiness.setTextFormat(Qt.TextFormat.PlainText)
                self.game_readiness.setWordWrap(True)
                column.addWidget(self.game_readiness)
            elif index == 3:
                self.game_technical = QLabel()
                self.game_technical.setTextFormat(Qt.TextFormat.PlainText)
                self.game_technical.setWordWrap(True)
                self.game_technical.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                column.addWidget(self.game_technical)
            for source in buttons:
                self.detail_action(source, column)
            column.addStretch()
            self.game_tabs.addTab(tab, "")
        self.game_settings_button.toggled.connect(self.set_game_settings_expanded)
        self.set_game_settings_expanded(False)
        layout.addStretch()
        self.views.addWidget(self.game_page)

    def set_game_settings_expanded(self, expanded):
        if not expanded:
            self.game_tabs.setCurrentIndex(0)
        for index in range(1, self.game_tabs.count()):
            self.game_tabs.setTabVisible(index, expanded)
        self.game_tabs.tabBar().setVisible(expanded)
        self.game_settings_button.setText(self.tr_text(
            "Hide game settings" if expanded else "Game settings and tools",
            "Скрыть настройки игры" if expanded else "Настройки и инструменты игры",
        ))

    def build_steam_page(self):
        self.steam_page = QWidget()
        layout = self.detail_layout(self.steam_page)
        self.steam_back = QPushButton()
        self.steam_back.clicked.connect(self.close_game_page)
        layout.addWidget(self.steam_back, 0, Qt.AlignmentFlag.AlignLeft)
        (self.steam_cover, self.steam_source, self.steam_title,
         self.steam_info, hero) = self.detail_hero(layout)
        self.steam_detail_play = QPushButton()
        self.steam_detail_play.setProperty("primaryAction", True)
        self.steam_detail_play.setMinimumHeight(42)
        self.steam_detail_play.clicked.connect(self.play_steam)
        hero.addWidget(self.steam_detail_play)
        self.steam_location = QLabel()
        self.steam_location.setTextFormat(Qt.TextFormat.PlainText)
        self.steam_location.setWordWrap(True)
        self.steam_location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.steam_settings_button = QPushButton()
        self.steam_settings_button.setCheckable(True)
        layout.addWidget(self.steam_settings_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.steam_details_panel = QFrame()
        self.steam_details_panel.setObjectName("dashboardPanel")
        details = QVBoxLayout(self.steam_details_panel)
        details.addWidget(self.steam_location)
        self.steam_detail_remove = QPushButton()
        self.steam_detail_remove.clicked.connect(self.remove_steam)
        details.addWidget(self.steam_detail_remove, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.steam_details_panel)
        self.steam_settings_button.toggled.connect(self.set_steam_settings_expanded)
        self.set_steam_settings_expanded(False)
        layout.addStretch()
        self.views.addWidget(self.steam_page)

    def set_steam_settings_expanded(self, expanded):
        self.steam_details_panel.setVisible(expanded)
        self.steam_settings_button.setText(self.tr_text(
            "Hide Steam details" if expanded else "Steam details and management",
            "Скрыть сведения Steam" if expanded else "Сведения и управление Steam",
        ))

    def open_game_page(self):
        game = self.selected()
        steam = self.selected_steam()
        if self.busy or self.close_when_done:
            return
        if steam is not None:
            self.detail_key = None
            self.steam_detail = steam
            self.steam_settings_button.setChecked(False)
            self.views.setCurrentWidget(self.steam_page)
            self.controls()
            return
        if game is None:
            return
        self.steam_detail = None
        self.detail_key = game.prefix_key
        self.game_readiness.clear()
        self.game_settings_button.setChecked(False)
        self.game_tabs.setCurrentIndex(0)
        self.views.setCurrentWidget(self.game_page)
        self.controls()

    def close_game_page(self):
        self.steam_detail = None
        self.detail_key = None
        self.game_readiness.clear()
        self.views.setCurrentWidget(self.browse_page)

    def check_game_readiness(self):
        game = self.selected()
        if (game is None or game.prefix_key != self.detail_key or self.busy
                or self.close_when_done or self.launch_busy()):
            return
        try:
            checks = self.launch_checks(game)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.game_readiness.setText(str(error))
            return
        state, report = self.readiness_report(checks)
        self.game_readiness.setText(state + "\n" + self.tr_text(
            "Preview only; actual game compatibility is unknown.",
            "Предварительная проверка; совместимость игры неизвестна.",
        ))
        QMessageBox.information(self, self.readiness_button.text(), report)

    def launch_checks(self, game):
        return game_checks(
            game, game.runner or str(self.settings.value("proton/default", "")),
            Paths.discover().data / "prefixes" / "games", self.gpu_options(),
            str(self.settings.value("graphics/preferred", "auto")),
            self.compatibility.profile(game.prefix_key),
        )

    def readiness_report(self, checks):
        labels = {
            "exe": "EXE", "umu": "UMU", "proton": "Proton", "gpu": "GPU",
            "arguments": self.tr_text("Arguments", "Аргументы"),
            "profile": self.tr_text("Profile", "Профиль"),
            "prefix": self.tr_text("Prefix", "Префикс"),
        }
        statuses = {
            "ok": self.tr_text("Ready", "Готово"),
            "warning": self.tr_text("Review", "Проверить"),
            "blocked": self.tr_text("Blocked", "Заблокировано"),
        }
        state = "blocked" if any(item.status == "blocked" for item in checks) else (
            "warning" if any(item.status == "warning" for item in checks) else "ok"
        )
        report = "\n".join(
            f"{labels[item.key]}: {statuses[item.status]} {item.detail}" for item in checks
        )
        return statuses[state], report

    def show_launch_blockers(self, checks, report):
        routes = {
            "exe": ("Properties", "Свойства", self.edit_game),
            "umu": ("Diagnostics", "Диагностика", lambda: self.navigate_launch_help("diagnostics")),
            "proton": ("Proton manager", "Менеджер Proton", lambda: self.navigate_launch_help("proton")),
            "gpu": ("Graphics", "Графика", lambda: self.navigate_launch_help("graphics")),
            "arguments": ("Properties", "Свойства", self.edit_game),
            "profile": ("Performance profile", "Профиль производительности", self.choose_profile),
            "prefix": ("Prefix manager", "Менеджер префиксов", self.show_prefix),
        }
        dialog = QMessageBox(self)
        dialog.setWindowTitle(self.tr_text("Launch blocked", "Запуск заблокирован"))
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(report)
        dialog.setIcon(QMessageBox.Icon.Warning)
        actions = {}
        for item in checks:
            if item.status == "blocked" and item.key in routes:
                en, ru, callback = routes[item.key]
                label = self.tr_text(en, ru)
                if label not in actions:
                    actions[label] = (dialog.addButton(label, QMessageBox.ButtonRole.ActionRole), callback)
        close = dialog.addButton(QMessageBox.StandardButton.Close)
        dialog.setDefaultButton(close)
        dialog.exec()
        for button, callback in actions.values():
            if dialog.clickedButton() == button:
                callback()
                break

    def run_game_action(self, button):
        self.controls()
        game = self.selected()
        if self.detail_key and game and game.prefix_key == self.detail_key and button.isEnabled():
            button.click()
            self.controls()

    def save_quick_tools(self):
        game = self.selected()
        if (game is None or game.prefix_key != self.detail_key or self.busy
                or self.close_when_done or self.launch_busy()):
            self.controls()
            return
        try:
            self.library.set_tools(game.id, game.prefix_key,
                                   self.quick_gamemode.isChecked(), self.quick_mangohud.isChecked())
            self.refresh()
            self.list.setCurrentRow(next(
                (i for i, item in enumerate(self.games) if item.id == game.id), -1
            ))
            self.status.setText(self.tr_text("Saved", "Сохранено"))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))
            self.controls()

    def update_game_page(self, game):
        if self.detail_key is None:
            return
        if game is None or game.prefix_key != self.detail_key:
            self.close_game_page()
            return
        self.readiness_button.setEnabled(not self.busy and not self.close_when_done and not self.launch_busy())
        for control, value in ((self.quick_gamemode, game.gamemode),
                               (self.quick_mangohud, game.mangohud)):
            control.setChecked(value)
            control.setEnabled(not self.busy and not self.close_when_done and not self.launch_busy())
        self.quick_tools_note.setText(self.tr_text(
            "Saved per game. Performance profiles may override these options.",
            "Сохраняется для игры. Профиль производительности может переопределить эти настройки.",
        ))
        self.game_title.setText(game.title)
        self.game_source.setText(self.tr_text("Local game", "Локальная игра"))
        hours, minutes = divmod(game.play_seconds // 60, 60)
        timing = self.tr_text(f"Recorded play time: {hours} h {minutes:02d} min",
                              f"Учтённое время игры: {hours} ч {minutes:02d} мин")
        self.game_summary.setText(timing)
        self.game_technical.setText(self.details.text())
        data = self.card_metadata.get(game.prefix_key)
        self.game_description.setText(
            data.description if data and data.description else
            self.tr_text("No description available", "Описание пока недоступно")
        )
        item = self.list.currentItem()
        if item is not None:
            icon = item.icon()
            if icon.isNull():
                icon = outline_icon("game", self.palette())
            self.detail_icons[self.game_cover] = icon
            self.game_cover.setPixmap(icon.pixmap(self.game_cover.size()))
        else:
            self.detail_icons.pop(self.game_cover, None)
            self.game_cover.clear()
        for source, action in self.game_actions:
            action.setText(source.text())
            action.setEnabled(source.isEnabled())

    @property
    def busy(self):
        return self.thread is not None

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_language(self, ru):
        self.ru = ru
        self.health_button.setText(self.tr_text("Library health…", "Состояние библиотеки…"))
        self.bulk_cover_button.setText(self.tr_text("Download missing covers…", "Скачать недостающие обложки…"))
        self.bulk_cover_cancel.setText(self.tr_text("Cancel", "Отмена"))
        self.environment_button.setText(self.tr_text("Environment variables…", "Переменные окружения…"))
        self.add_game_button.setText(self.tr_text("Add game…", "Добавить игру…"))
        self.import_menu_button.setText(self.tr_text("Import options", "Варианты импорта"))
        self.readiness_button.setText(self.tr_text("Check launch readiness…", "Проверить готовность к запуску…"))
        self.game_readiness.clear()
        self.set_game_settings_expanded(self.game_settings_button.isChecked())
        self.set_steam_settings_expanded(self.steam_settings_button.isChecked())
        for widget, en, russian in (
            (self.heading, "Game library", "Библиотека игр"),
            (self.add, "Add game (EXE)", "Добавить игру (EXE)"),
            (self.folder, "Scan folder", "Поиск в папке"),
            (self.edit, "Properties", "Свойства"),
            (self.remove_button, "Remove record", "Удалить запись"),
            (self.refresh_button, "Refresh", "Обновить"),
            (self.play_button, "Play", "Играть"),
            (self.cover_button, "Set cover", "Обложка"),
            (self.steam_cover_button, "Download Steam cover…", "Скачать обложку Steam…"),
            (self.clear_cover, "Clear cover", "Убрать обложку"),
            (self.open_folder, "Game folder", "Папка игры"),
            (self.prefix_button, "Prefix", "Префикс"),
            (self.log_button, "Last log", "Последний лог"),
            (self.compat_button, "Compatibility", "Совместимость"),
            (self.appid_button, "Steam AppID", "Steam AppID"),
            (self.metadata_button, "Game metadata…", "Метаданные игры…"),
            (self.compat_refresh_button, "Fetch ProtonDB", "Получить ProtonDB"),
            (self.recommend_button, "Recommend Proton…", "Подобрать Proton…"),
            (self.profile_button, "Performance profile…", "Профиль производительности…"),
            (self.overlay_button, "MangoHud settings…", "Настройки MangoHud…"),
            (self.tools_button, "Check tools", "Проверить инструменты"),
            (self.overlay_logs_button, "FPS logs", "Журналы FPS"),
            (self.telemetry_button, "Telemetry…", "Телеметрия…"),
            (self.log_usage_button, "Log storage…", "Хранилище журналов…"),
            (self.benchmark_button, "Benchmarks…", "Бенчмарки…"),
        ):
            widget.setText(self.tr_text(en, russian))
        self.import_actions["exe"].setText(self.add.text())
        self.import_actions["folder"].setText(self.folder.text())
        self.note.setText(self.tr_text(
            "Import only references existing files. Removing a record never deletes files or saves.",
            "Импорт сохраняет ссылки на файлы. Удаление записи не удаляет игры или сохранения.",
        ))
        self.detail_button.setText(self.tr_text("Details", "Подробнее"))
        self.back_button.setText(self.tr_text("Back to library", "Назад в библиотеку"))
        for index, (en, russian) in enumerate((
            ("Overview", "Обзор"), ("Compatibility", "Совместимость"),
            ("Performance", "Производительность"), ("Management", "Управление"),
        )):
            self.game_tabs.setTabText(index, self.tr_text(en, russian))
        self.advanced_button.setText(self.tr_text("More tools", "Другие инструменты"))
        for index, (en, russian) in enumerate((
            ("Game management", "Управление игрой"),
            ("Compatibility", "Совместимость"),
            ("Performance and logs", "Производительность и журналы"),
        )):
            self.advanced.setTabText(index, self.tr_text(en, russian))
        self.steam_play.setText(self.tr_text("Play via Steam", "Играть через Steam"))
        self.steam_detail_play.setText(self.steam_play.text())
        self.steam_back.setText(self.tr_text("Back to library", "Назад в библиотеку"))
        self.steam_remove.setText(self.tr_text("Remove Steam reference", "Удалить ссылку Steam"))
        self.steam_detail_remove.setText(self.steam_remove.text())
        self.steam_button.setText(self.tr_text("Open Steam discovery", "Открыть раздел Steam"))
        for index, pair in enumerate((("All sources", "Все источники"),
                                      ("Local games", "Локальные игры"), ("Steam", "Steam"))):
            self.source_filter.setItemText(index, pair[int(ru)])
        self.search.setPlaceholderText(self.tr_text("Search games", "Поиск игр"))
        self.favorites.setText(self.tr_text("Favorites only", "Избранное"))
        for i, pair in enumerate((
            ("Name", "Название"), ("Last launch", "Последний запуск"), ("Play time", "Время игры"),
        )):
            self.order.setItemText(i, pair[int(ru)])
        self.view.setItemText(0, self.tr_text("Grid", "Сетка"))
        self.view.setItemText(1, self.tr_text("List", "Список"))
        self.populate()

    def selected(self):
        row = self.list.currentRow()
        return self.games[row] if 0 <= row < len(self.games) else None

    def selected_steam(self):
        row = self.list.currentRow() - len(self.games)
        return self.visible_steam[row] if 0 <= row < len(self.visible_steam) else None

    def controls(self):
        game = self.selected()
        steam = self.selected_steam()
        idle = not self.busy and not self.close_when_done
        self.health_button.setEnabled(idle and not self.launch_busy())
        bulk_active = isinstance(self.thread, BulkCoverThread)
        self.bulk_cover_button.setEnabled(idle and not self.launch_busy()
                                          and bool(self.all_games or self.all_steam))
        self.bulk_cover_cancel.setVisible(bulk_active)
        self.bulk_cover_cancel.setEnabled(bulk_active and not self.thread.isInterruptionRequested())
        for button in (self.add, self.folder, self.refresh_button, self.add_game_button,
                       self.import_menu_button):
            button.setEnabled(idle)
        for action in self.import_actions.values():
            action.setEnabled(idle)
        for button in (self.edit, self.remove_button):
            button.setEnabled(idle and game is not None)
        available = bool(game and game.executable and Path(game.executable).is_file())
        active = self.active_key()
        self.detail_button.setEnabled(idle and (game is not None or steam is not None))
        for button in (self.play_button, self.favorite_button, self.advanced_button):
            button.setVisible(steam is None)
        if steam is not None:
            self.advanced_button.setChecked(False)
        self.steam_play.setVisible(steam is not None)
        self.steam_play.setEnabled(idle and steam is not None and not self.steam_error)
        self.steam_remove.setVisible(steam is not None)
        self.steam_remove.setEnabled(idle and steam is not None and not self.steam_error)
        self.steam_button.setVisible(steam is not None)
        self.steam_button.setEnabled(idle and steam is not None)
        self.play_button.setEnabled(idle and available and not self.launch_busy())
        self.recommend_button.setEnabled(idle and available and not self.launch_busy())
        self.profile_button.setEnabled(idle and available and not self.launch_busy())
        self.environment_button.setEnabled(idle and game is not None and not self.launch_busy())
        self.overlay_button.setEnabled(idle and available and not self.launch_busy())
        self.tools_button.setEnabled(idle)
        self.overlay_logs_button.setEnabled(idle and bool(game and game.last_log))
        self.telemetry_button.setEnabled(idle and game is not None)
        self.log_usage_button.setEnabled(idle and not self.launch_busy())
        self.benchmark_button.setEnabled(idle and game is not None and not self.launch_busy())
        self.remove_button.setEnabled(idle and game is not None and game.prefix_key != active)
        self.edit.setEnabled(idle and game is not None and game.prefix_key != active)
        for button in (self.favorite_button, self.cover_button, self.clear_cover,
                       self.open_folder, self.prefix_button, self.log_button):
            button.setEnabled(idle and game is not None)
        self.favorite_button.setText(self.tr_text("Unfavorite", "Из избранного")
                                     if game and game.favorite else
                                     self.tr_text("Favorite", "В избранное"))
        self.clear_cover.setEnabled(idle and bool(game and game.cover))
        self.steam_cover_button.setEnabled(idle and game is not None and not self.launch_busy())
        for button in (self.compat_button, self.appid_button, self.compat_refresh_button):
            button.setEnabled(idle and game is not None)
        self.metadata_button.setEnabled(idle and game is not None and not self.launch_busy())
        self.open_folder.setEnabled(idle and available)
        self.log_button.setEnabled(idle and bool(game and game.last_log))
        if game:
            runner = game.runner or self.tr_text("Default Proton", "Proton по умолчанию")
            warning = "" if available else self.tr_text("\nEXE missing", "\nEXE недоступен")
            last = datetime.fromtimestamp(game.last_played).strftime("%Y-%m-%d %H:%M") if (
                game.last_played is not None
            ) else self.tr_text("Never", "Ни разу")
            timing = self.tr_text("UMU time", "Время UMU")
            hours, remainder = divmod(game.play_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            duration = (f"{hours} ч {minutes:02d} мин {seconds:02d} с" if self.ru
                        else f"{hours} h {minutes:02d} min {seconds:02d} s")
            running = self.tr_text(" • Launch active", " • Запуск активен") if (
                active == game.prefix_key
            ) else ""
            self.details.setText(
                f"{game.executable or '-'}\nProton: {runner} | GPU: {game.gpu or 'default'}\n"
                f"{timing}: {duration} | {last}{running}{warning}"
            )
            self.selection_summary.setText(
                f"{game.title} · {self.tr_text('Play time', 'Время игры')}: {duration}"
                + running + warning
            )
            data = self.card_metadata.get(game.prefix_key)
            if data:
                summary = " · ".join(filter(None, (data.developers, data.genres, data.release_date)))
                if summary:
                    self.details.setText(self.details.text() + "\n" + summary[:300])
        elif steam is not None:
            self.selection_summary.setText(
                steam.name + self.tr_text(" · Managed by Steam", " · Управляется Steam")
            )
            self.details.setText(
                f"Steam | AppID: {steam.app_id}\n{steam.directory}\n"
                + self.tr_text("Steam manages this installation and its launch.",
                               "Установкой и запуском управляет Steam.")
            )
        else:
            self.details.clear()
            self.selection_summary.clear()
        self.selection_summary.setVisible(game is not None or steam is not None)
        notice = ""
        if game is not None:
            if not available:
                notice = self.tr_text("Game executable is missing", "Файл запуска игры недоступен")
            elif active == game.prefix_key:
                notice = self.tr_text("Game launch is active", "Запуск игры выполняется")
        self.game_notice.setText(notice)
        self.game_notice.setVisible(bool(notice))
        self.update_game_page(game)
        if self.steam_detail is not None:
            if steam != self.steam_detail:
                self.close_game_page()
            else:
                self.steam_title.setText(steam.name)
                self.steam_source.setText("Steam")
                self.steam_info.setText(self.tr_text(
                    "Steam manages the installation and launch.",
                    "Установкой и запуском управляет Steam.",
                ))
                self.steam_location.setText(
                    f"AppID: {steam.app_id}\n"
                    + self.tr_text("Installation: ", "Установка: ") + str(steam.directory)
                    + "\n" + self.tr_text("Library: ", "Библиотека: ") + str(steam.library)
                )
                self.steam_detail_play.setEnabled(self.steam_play.isEnabled())
                self.steam_detail_remove.setEnabled(self.steam_remove.isEnabled())
                item = self.list.currentItem()
                if item is not None:
                    icon = item.icon()
                    if icon.isNull():
                        icon = outline_icon("steam", self.palette())
                    self.detail_icons[self.steam_cover] = icon
                    self.steam_cover.setPixmap(icon.pixmap(self.steam_cover.size()))

    def start_steam_client(self, argv, environment):
        process = QProcess()
        env = QProcessEnvironment()
        for key, value in environment.items():
            env.insert(key, value)
        process.setProcessEnvironment(env)
        process.setProgram(argv[0])
        process.setArguments(list(argv[1:]))
        process.setWorkingDirectory(str(Path.home()))
        process.setStandardInputFile(QProcess.nullDevice())
        process.setStandardOutputFile(QProcess.nullDevice())
        process.setStandardErrorFile(QProcess.nullDevice())
        result = process.startDetached()
        # PySide bindings may return a bool or a (success, pid) tuple.
        return result[0] if isinstance(result, tuple) else result

    def play_steam(self):
        game = self.selected_steam()
        if (game is None or self.busy or self.close_when_done
                or not self.steam_context() or not self.steam_play.isEnabled()):
            return
        self.steam_request = (game, self.views.currentWidget())
        self.steam_choices = None
        self.thread = LaunchThread(lambda _cancel, _started: steam_clients(), self)
        self.thread.result.connect(self.accept_steam_clients)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finish_steam_clients)
        self.status.setText(self.tr_text("Checking Steam clients…", "Проверка клиентов Steam…"))
        self.controls()
        self.thread.start()

    def accept_steam_clients(self, choices):
        self.steam_choices = choices

    def finish_steam_clients(self):
        request, choices = self.steam_request, self.steam_choices
        self.steam_request = self.steam_choices = None
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        if request is None or choices is None:
            return
        game, view = request
        if not self.steam_launch_current(game, view):
            self.status.setText(self.tr_text("Steam request cancelled.", "Запрос Steam отменён."))
            return
        self.confirm_steam_client(game, view, choices)

    def steam_launch_current(self, game, view):
        return (not self.busy and not self.close_when_done and self.steam_context()
                and self.views.currentWidget() is view and self.selected_steam() == game
                and self.steam_play.isEnabled())

    def confirm_steam_client(self, game, view, choices):
        if not choices:
            self.fail(self.tr_text("No supported Steam client found.", "Клиент Steam не найден."))
            return
        labels = {"native": "Steam (native)", "flatpak": "Steam (Flatpak)"}
        client = choices[0]
        if len(choices) > 1:
            label, accepted = QInputDialog.getItem(
                self, "Steam", self.tr_text("Select client", "Выбрать клиент"),
                [labels[item.kind] for item in choices], 0, False,
            )
            if not accepted:
                return
            client = next((item for item in choices if labels[item.kind] == label), None)
            if client is None:
                return
        if not self.steam_launch_current(game, view):
            return
        prompt = self.tr_text(
            "Send launch request to Steam? Steam controls the game, downloads and Proton. "
            "GameUnfold cannot track or stop this session.",
            "Передать запрос запуска Steam? Steam управляет игрой, загрузками и Proton. "
            "GameUnfold не отслеживает и не останавливает эту сессию.",
        ) + f"\n\nAppID: {game.app_id}\n{labels[client.kind]}"
        if QMessageBox.question(
            self, "Steam", prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        if not self.steam_launch_current(game, view):
            return
        try:
            dispatch_steam(self.steam_records, game, client, self.start_steam_client)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))
            return
        self.status.setText(self.tr_text(
            "Request sent to Steam client; game start is not verified.",
            "Запрос передан клиенту Steam; запуск игры не подтверждён.",
        ))

    def remove_steam(self):
        game = self.selected_steam()
        if game is None or not self.steam_remove.isEnabled():
            return
        if QMessageBox.question(
            self, self.heading.text(),
            self.tr_text("Remove only the GameUnfold Steam reference? Games and saves stay installed.",
                         "Удалить только ссылку Steam из GameUnfold? Игра и сохранения останутся.")
            + f"\n\nAppID: {game.app_id}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        if self.selected_steam() != game or not self.steam_remove.isEnabled():
            return
        try:
            if not self.steam_records.remove(game):
                raise ValueError("Steam reference changed; refresh the library")
        except (OSError, ValueError, sqlite3.Error) as error:
            self.fail(str(error))
            return
        self.close_game_page()
        self.refresh()
        self.status.setText(self.tr_text("Steam reference removed.", "Ссылка Steam удалена."))

    def refresh(self, *_args):
        if self.busy or self.close_when_done:
            return
        prior = self.selected()
        try:
            self.all_games = self.library.list()
        except (OSError, sqlite3.Error, RuntimeError) as error:
            self.fail(str(error))
            return
        try:
            self.all_steam = self.steam_records.list()
            self.steam_error = ""
        except (OSError, sqlite3.Error, ValueError) as error:
            self.all_steam = ()
            self.steam_error = str(error)
        self.populate(prior=prior)

    def populate(self, *_args, prior=None):
        prior = prior or self.selected()
        prior_steam = self.selected_steam()
        source = self.source_filter.currentData()
        self.games = filter_games(
            self.all_games, self.search.text(), self.favorites.isChecked(),
            self.order.currentData(),
        )
        if source == "steam":
            self.games = []
        query = self.search.text().strip().casefold()
        self.visible_steam = tuple(
            game for game in self.all_steam
            if source != "local" and not self.favorites.isChecked()
            and (query in game.name.casefold() or query in str(game.app_id))
        )
        locale = "russian" if self.ru else "english"
        try:
            mappings = self.compatibility.mappings()
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            mappings = {}
        try:
            remote = self.metadata.catalog(
                (mappings[g.prefix_key] for g in self.games if g.prefix_key in mappings), locale,
            )
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            remote = {}
        try:
            manual = self.manual_metadata.all()
        except (OSError, ValueError, TypeError, sqlite3.Error):
            manual = {}
        total = len(self.all_games) + len(self.all_steam)
        shown = len(self.games) + len(self.visible_steam)
        self.count_label.setText(self.tr_text("Showing: ", "Показано: ") + f"{shown} / {total}")
        self.steam_warning.setText(
            self.tr_text("Steam references unavailable: ", "Ссылки Steam недоступны: ") + self.steam_error
            if self.steam_error else ""
        )
        self.steam_warning.setVisible(bool(self.steam_error))
        self.empty_label.setText(self.tr_text(
            "No matching games. Change the filters." if total else
            "Your library is empty. Add a local or Steam game.",
            "Нет подходящих игр. Измени фильтры." if total else
            "Библиотека пуста. Добавь локальную игру или игру Steam.",
        ))
        self.empty_label.setVisible(not shown)
        self.card_metadata = {}
        self.list.blockSignals(True)
        self.list.clear()
        for game in self.games:
            try:
                source = preferred_cover(game, mappings, self.cover_cache, locale)
            except (OSError, ValueError):
                source = game.cover
            icon = cover_icon(source)
            title = ("★ " if game.favorite else "") + game.title
            if game.prefix_key == self.active_key():
                title += self.tr_text(" • Active", " • Запуск")
            data = effective(manual.get(game.prefix_key), remote.get(mappings.get(game.prefix_key)))
            self.card_metadata[game.prefix_key] = data
            subtitle = " · ".join(filter(None, (data.genres, data.release_date)))
            if subtitle:
                title += "\n" + subtitle[:100]
            source_label = self.tr_text("Local", "Локальная")
            item = QListWidgetItem(icon, title + "\n" + source_label)
            item.setData(Qt.ItemDataRole.UserRole, game.id)
            item.setData(SOURCE_ROLE, source_label)
            # Tooltips accept rich text; use only the trusted local text escaped as HTML.
            item.setToolTip(escape(game.title + "\n" + local_text(data, self.ru)).replace("\n", "<br>"))
            self.list.addItem(item)
        for game in self.visible_steam:
            icon = steam_cover_icon(game)
            if icon.isNull():
                try:
                    icon = cover_icon(self.cover_cache.cached(game.app_id, locale))
                except (OSError, ValueError):
                    pass
            item = QListWidgetItem(icon, f"{game.name}\nSteam · {game.app_id}")
            item.setData(Qt.ItemDataRole.UserRole, game.app_id)
            item.setData(SOURCE_ROLE, "Steam")
            item.setToolTip(escape(f"{game.name}\n{game.directory}").replace("\n", "<br>"))
            self.list.addItem(item)
        if shown:
            row = next((i for i, g in enumerate(self.games) if prior and g.id == prior.id), -1)
            if row < 0 and prior_steam is not None:
                row = next((len(self.games) + i for i, g in enumerate(self.visible_steam)
                            if g == prior_steam), -1)
            self.list.setCurrentRow(max(0, row))
        self.list.blockSignals(False)
        self.controls()

    def change_view(self, *_args):
        grid = self.view.currentData() == "grid"
        self.list.setViewMode(QListView.ViewMode.IconMode if grid else QListView.ViewMode.ListMode)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setFlow(QListView.Flow.LeftToRight if grid else QListView.Flow.TopToBottom)
        self.list.setWrapping(grid)
        self.apply_card_sizes()
        self.settings.setValue("library/view", self.view.currentData())
        self.settings.sync()

    def apply_card_sizes(self):
        grid = self.view.currentData() == "grid"
        if grid:
            self.list.setIconSize(QSize(104, 144) if self.compact_cards else QSize(132, 180))
            self.list.setGridSize(QSize(132, 208) if self.compact_cards else QSize(160, 254))
        else:
            self.list.setIconSize(QSize(44, 60))
            self.list.setGridSize(QSize())

    def runner_options(self):
        try:
            raw = json.loads(str(self.settings.value("proton/custom", "[]")))
            custom = tuple(Path(p) for p in raw if isinstance(p, str) and Path(p).is_absolute())
        except (TypeError, ValueError):
            custom = ()
        return discover(managed_root(), custom)

    def gpu_options(self):
        return self.real_gpus() or detect_gpus(Path("/sys"), {})

    def update_metadata(self, operation):
        game = self.selected()
        if game is None:
            return
        try:
            operation(game)
            self.refresh()
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def toggle_favorite(self):
        self.update_metadata(
            lambda game: self.library.set_favorite(game.prefix_key, not game.favorite)
        )

    def bulk_cover_candidates(self, locale):
        return missing_cover_ids(
            self.library.list(), self.steam_records.list(), self.compatibility.mappings(),
            self.cover_cache, locale, lambda game: not steam_cover_icon(game).isNull(),
        )

    def download_bulk_covers(self):
        if self.busy or self.launch_busy() or self.close_when_done:
            return
        locale = "russian" if self.ru else "english"
        try:
            candidates = self.bulk_cover_candidates(locale)
            if not candidates:
                self.status.setText(self.tr_text("No missing linked covers.",
                                                "Нет недостающих привязанных обложек."))
                return
            keys = candidates[:MAX_BULK_COVERS]
            prompt = self.tr_text(
                f"Download up to {len(keys)} missing covers from Steam ({len(candidates)} total)? "
                "Only public AppIDs are sent. Manual and cached covers are kept.",
                f"Скачать до {len(keys)} недостающих обложек Steam (всего {len(candidates)})? "
                "Передаются только публичные AppID. Пользовательские обложки и кэш сохраняются.",
            )
            if QMessageBox.question(
                self, self.bulk_cover_button.text(), prompt,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            # Never send newly discovered IDs that were not in the confirmed batch.
            current = set(self.bulk_cover_candidates(locale))
            keys = tuple(key for key in keys if key in current)
            if not keys:
                return
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))
            return
        self.bulk_cover_result = None

        def work(cancel, _started):
            return download_missing_covers(
                keys, locale, self.cover_cache, self.metadata, normalize_cover,
                cancel, thread.progress.emit,
            )

        thread = BulkCoverThread(work, self)
        self.thread = thread
        thread.progress.connect(self.bulk_cover_progress)
        thread.result.connect(self.accept_bulk_covers)
        thread.failed.connect(self.fail)
        thread.finished.connect(self.finish_bulk_covers)
        self.bulk_cover_progress(0, len(keys))
        self.controls()
        thread.start()

    def bulk_cover_progress(self, done, total):
        if isinstance(self.thread, BulkCoverThread) and not self.thread.isInterruptionRequested():
            self.status.setText(self.tr_text(f"Downloading covers: {done}/{total}",
                                            f"Загрузка обложек: {done}/{total}"))

    def cancel_bulk_covers(self):
        if isinstance(self.thread, BulkCoverThread):
            self.thread.requestInterruption()
            self.status.setText(self.tr_text("Cancelling cover downloads…", "Отмена загрузки обложек…"))
            self.controls()

    def accept_bulk_covers(self, result):
        self.bulk_cover_result = result

    def finish_bulk_covers(self):
        self.thread.deleteLater()
        self.thread = None
        result, self.bulk_cover_result = self.bulk_cover_result, None
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        self.refresh()
        if result is None:
            return
        failed = len(result.failures)
        message = self.tr_text(
            f"Covers: downloaded {result.downloaded}, skipped {result.skipped}, "
            f"failed {failed}, remaining in batch {result.remaining}.",
            f"Обложки: загружено {result.downloaded}, пропущено {result.skipped}, "
            f"ошибок {failed}, осталось в партии {result.remaining}.",
        )
        if result.cancelled:
            message += self.tr_text(" Cancelled.", " Отменено.")
        if failed:
            message += "\n" + "\n".join(f"AppID {key}: {error}" for key, error in result.failures[:5])
        self.status.setText(message)

    def download_steam_cover(self):
        game = self.selected()
        if not game or self.busy or self.launch_busy() or self.close_when_done:
            return
        try:
            expected = self.compatibility.mapping(game.prefix_key)
            value, ok = QInputDialog.getText(
                self, self.steam_cover_button.text(),
                self.tr_text("Steam AppID of this game", "Steam AppID этой игры"),
                text=str(expected or ""),
            )
            if not ok or self.busy or self.launch_busy() or self.close_when_done:
                return
            key = appid(value)
            if self.selected() != game or self.compatibility.mapping(game.prefix_key) != expected:
                raise ValueError("Game or Steam AppID changed; review again")
            locale = "russian" if self.ru else "english"
            saved = self.metadata.cached(key, locale)
            self.start_metadata_task((game, expected, locale), "cover", (key, saved[0].header if saved else None))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def choose_cover(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr_text("Choose cover", "Выбрать обложку"), "",
            "Images (*.png *.jpg *.jpeg *.webp)",
        )
        if path:
            if cover_icon(path).isNull():
                self.fail(self.tr_text(
                    "Invalid image", "Изображение недоступно или слишком большое",
                ))
                return
            self.update_metadata(lambda game: self.library.set_cover(game.prefix_key, Path(path)))

    def remove_cover(self):
        self.update_metadata(lambda game: self.library.set_cover(game.prefix_key, None))

    def show_folder(self):
        game = self.selected()
        if game and game.executable:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(game.executable).parent)))

    def show_prefix(self):
        game = self.selected()
        if game and self.open_prefix:
            self.open_prefix(game)

    def show_log(self):
        game = self.selected()
        if game and game.last_log:
            path = Path(game.last_log)
            root = Paths.discover().state / "logs"
            if path.is_file() and path.resolve().is_relative_to(root.resolve()):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            else:
                self.fail(self.tr_text("Log unavailable", "Журнал недоступен"))

    def show_benchmarks(self):
        game = self.selected()
        if not game or self.busy or self.launch_busy() or self.close_when_done:
            return
        title = self.benchmark_button.text()
        try:
            previous = self.telemetry.comparisons(game.prefix_key)
            new = self.tr_text("New comparison", "Новое сравнение")
            options = [new] + [f"#{row['id']} — {row['scene']}" for row in previous]
            journal = self.tr_text("Applied optimization history", "История применённых оптимизаций")
            options.append(journal)
            selected, ok = QInputDialog.getItem(self, title, title, options, 0, False)
            if not ok or selected not in options:
                return
            if selected == journal:
                self.show_adaptive_history(game)
                return
            if selected != new:
                row = previous[options.index(selected) - 1]
                result = self.telemetry.comparison(game.prefix_key, row["id"])
                self.open_benchmark_result(game, result)
                return
            sessions = self.telemetry.history(game.prefix_key)
            chosen = []
            for side in ("A", "B"):
                candidates = [row for row in sessions if not chosen
                              or row["launch"] != chosen[0][0]]
                if not candidates:
                    raise ValueError(self.tr_text(
                        "Two recorded launches are required.", "Нужны два записанных запуска.",
                    ))
                labels = [
                    f"{datetime.fromtimestamp(row['started']):%Y-%m-%d %H:%M:%S} | "
                    f"{row['outcome']} | {Path(row['launch']).name}" for row in candidates
                ]
                label, ok = QInputDialog.getItem(self, title, side, labels, 0, False)
                if not ok or label not in labels:
                    return
                launch = candidates[labels.index(label)]["launch"]
                session = self.telemetry.session(game.prefix_key, launch)
                records = [item["file"] for item in session["measurements"]["records"]]
                if not records:
                    raise ValueError(self.tr_text(
                        "No measurements in selected session.", "Нет измерений в выбранной записи.",
                    ))
                name, ok = QInputDialog.getItem(self, title, side + ": CSV", records, 0, False)
                if not ok or name not in records:
                    return
                chosen.append((launch, records.index(name)))
            scene, ok = QInputDialog.getText(self, title, self.tr_text(
                "Scene / route / resolution / graphics settings",
                "Сцена / маршрут / разрешение / настройки графики",
            ))
            if not ok:
                return
            confirmed = QMessageBox.question(
                self, title, self.tr_text(
                    "Were both recordings made in the same scene, resolution, graphics settings "
                    "and comparable background conditions? No saves a descriptive comparison only.",
                    "Обе записи сделаны в одной сцене, с тем же разрешением, настройками "
                    "графики и сопоставимой фоновой нагрузкой? Нет — только описательное сравнение.",
                ), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
            )
            if confirmed == QMessageBox.StandardButton.Cancel:
                return
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            result = self.telemetry.save_comparison(
                game.prefix_key, *chosen[0], *chosen[1], scene,
                confirmed == QMessageBox.StandardButton.Yes,
            )
            self.open_benchmark_result(game, result)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def open_benchmark_result(self, game, result):
        series = self.telemetry.adaptive_history(game.prefix_key, result)
        dialog = BenchmarkDialog(self, result, self.ru, series)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if self.busy or self.launch_busy() or self.close_when_done:
            return
        current = next((g for g in self.library.list() if g.id == game.id), None)
        if current != game:
            self.fail(self.tr_text("Game changed; review again.", "Игра изменилась; повтори проверку."))
            return
        profile = self.compatibility.profile(game.prefix_key)
        overlay = self.compatibility.overlay(game.prefix_key)
        default = str(self.settings.value("proton/default", ""))
        preference = str(self.settings.value("graphics/preferred", "auto"))
        self.adaptive_snapshot = (game, profile, overlay, default, preference, result, series)
        self.adaptive_result = None
        self.thread = LaunchThread(
            lambda cancel, _started: preview(
                result, series, game, default, profile, overlay, preference, cancel,
            ), self,
        )
        self.thread.result.connect(self.accept_adaptive_preview)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finish_adaptive_preview)
        self.status.setText(self.tr_text("Checking benchmark evidence…", "Проверка данных бенчмарка…"))
        self.controls()
        self.thread.start()

    def accept_adaptive_preview(self, result):
        self.adaptive_result = result

    def finish_adaptive_preview(self):
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        result = self.adaptive_result
        snapshot = self.adaptive_snapshot
        game, profile, overlay, default, preference, reference, series = snapshot
        self.adaptive_result = self.adaptive_snapshot = None
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        if result is None:
            return
        try:
            current = next((g for g in self.library.list() if g.id == game.id), None)
            if (self.launch_busy() or current != game
                    or self.compatibility.profile(game.prefix_key) != profile
                    or self.compatibility.overlay(game.prefix_key) != overlay
                    or str(self.settings.value("proton/default", "")) != default
                    or str(self.settings.value("graphics/preferred", "auto")) != preference):
                self.fail(self.tr_text("Settings changed; review again.", "Настройки изменились."))
                return
            messages = {
                "ready": ("Recorded configuration matches at check time.",
                          "Конфигурация совпала на момент проверки."),
                "already_current": ("Already using the tested candidate.",
                                    "Проверенный вариант уже используется."),
                "stale_baseline": ("Current configuration differs from the tested baseline.",
                                   "Текущая конфигурация отличается от исходного теста."),
                "stale_candidate": ("The candidate no longer matches the tested configuration.",
                                    "Рекомендуемая конфигурация больше не совпадает с тестом."),
                "unsupported": ("Unsupported settings change.", "Изменение не поддерживается."),
                "unavailable": ("Cannot verify current hardware or files.",
                                "Не удалось проверить оборудование или файлы."),
                "cancelled": ("Check cancelled.", "Проверка отменена."),
                "no_consensus": ("No repeated recommendation.", "Нет устойчивой рекомендации."),
            }
            message = self.tr_text(*messages[result.reason])
            if result.changes:
                message += "\n" + "\n".join(
                    f"{name}: {before} → {after}" for name, before, after in result.changes
                )
            message += "\n" + self.tr_text(
                "Read-only preview. No changes saved. No game launched. Recheck before applying.",
                "Только предпросмотр. Настройки не сохранены, игра не запущена. Нужна новая проверка перед применением.",
            )
            self.status.setText(self.tr_text(*messages[result.reason]))
            if result.reason != "ready":
                QMessageBox.information(self, self.benchmark_button.text(), message)
                return
            prompt = self.tr_text("Game: ", "Игра: ") + game.title + "\n\n" + message
            prompt += "\n\n" + self.tr_text(
                "Save this one setting for this game? The previous value will be journaled. "
                "No game or prefix will be changed now; a Proton change uses the existing "
                "prefix manager on the next launch.",
                "Сохранить этот параметр только для данной игры? Прежнее значение попадёт в журнал. "
                "Сейчас файлы игры и префикс не изменятся; при смене Proton менеджер префикса "
                "сработает при следующем запуске.",
            )
            confirmation = QMessageBox(self)
            confirmation.setWindowTitle(self.benchmark_button.text())
            confirmation.setIcon(QMessageBox.Icon.Question)
            confirmation.setTextFormat(Qt.TextFormat.PlainText)
            confirmation.setText(prompt)
            confirmation.setStandardButtons(
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            confirmation.setDefaultButton(QMessageBox.StandardButton.No)
            if confirmation.exec() != QMessageBox.StandardButton.Yes:
                return
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            self.adaptive_snapshot = snapshot
            self.adaptive_result = None
            self.thread = LaunchThread(
                lambda cancel, _started: prepare_adaptive(
                    reference, series, result, game, default, profile, overlay, preference, cancel,
                ), self,
            )
            self.thread.result.connect(self.accept_adaptive_preview)
            self.thread.failed.connect(self.fail)
            self.thread.finished.connect(self.finish_adaptive_apply)
            self.status.setText(self.tr_text("Rechecking before save…", "Повторная проверка перед сохранением…"))
            self.controls()
            self.thread.start()
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def finish_adaptive_apply(self):
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        prepared = self.adaptive_result
        game, profile, overlay, default, preference, reference, series = self.adaptive_snapshot
        self.adaptive_result = self.adaptive_snapshot = None
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        if prepared is None:
            return
        try:
            if (self.launch_busy()
                    or str(self.settings.value("proton/default", "")) != default
                    or str(self.settings.value("graphics/preferred", "auto")) != preference):
                raise ValueError("Launch settings changed; review again")
            commit_adaptive(self.library, self.compatibility, self.telemetry, game, profile,
                            overlay, reference, series, prepared, managed_root())
            self.refresh()
            self.status.setText(self.tr_text(
                "Optimization saved; previous value journaled.",
                "Оптимизация сохранена; прежнее значение записано в журнал.",
            ))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def show_adaptive_history(self, game):
        title = self.tr_text("Optimization history", "История оптимизаций")
        while not (self.busy or self.launch_busy() or self.close_when_done):
            rows = adaptive_history(self.library, self.compatibility, game.prefix_key)
            dialog = RollbackHistoryDialog(self, rows, self.ru)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            row = dialog.selected()
            if not row or row["rollback_status"] != "review":
                return
            try:
                if self.busy or self.launch_busy() or self.close_when_done:
                    return
                current = next((g for g in self.library.list() if g.id == game.id), None)
                if current is None or current.prefix_key != game.prefix_key:
                    raise ValueError("Game changed; review again")
                default = str(self.settings.value("proton/default", ""))
                plan = rollback_preview(
                    self.library, self.compatibility, row["source"], row["id"],
                    game.prefix_key, default,
                )
                if not confirm_rollback(self, title, current.title, plan, self.ru):
                    continue
                if self.busy or self.launch_busy() or self.close_when_done:
                    return
                if str(self.settings.value("proton/default", "")) != default:
                    raise ValueError("Global Proton changed; review again")
                rollback_restore(self.library, self.compatibility, plan, default, managed_root())
                self.refresh()
                self.status.setText(self.tr_text(
                    "Previous setting restored.", "Предыдущая настройка восстановлена.",
                ))
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
                self.fail(str(error))
                box = QMessageBox(self)
                box.setWindowTitle(title)
                box.setIcon(QMessageBox.Icon.Warning)
                box.setTextFormat(Qt.TextFormat.PlainText)
                box.setText(str(error))
                box.exec()

    def show_telemetry(self):
        game = self.selected()
        if not game or self.busy or self.launch_busy():
            return
        try:
            sessions = self.telemetry.history(game.prefix_key)
            if not sessions:
                QMessageBox.information(self, self.telemetry_button.text(), self.tr_text(
                    "No recorded sessions. Enable local recording before a primary game launch.",
                    "Нет записей. Включи локальную запись перед запуском игры из библиотеки.",
                ))
                return
            labels = [
                f"{datetime.fromtimestamp(row['started']):%Y-%m-%d %H:%M:%S} | "
                f"{row['outcome']} | {Path(row['launch']).name}" for row in sessions
            ]
            label, ok = QInputDialog.getItem(
                self, self.telemetry_button.text(), self.tr_text("Session", "Запуск"),
                labels, 0, False,
            )
            if ok and label in labels:
                session = self.telemetry.session(
                    game.prefix_key, sessions[labels.index(label)]["launch"],
                )
                TelemetryDialog(self, session, self.ru).exec()
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def open_overlay_logs(self):
        game = self.selected()
        if not game or not game.last_log:
            return
        try:
            folder = Path(game.last_log).with_suffix(".mangohud")
            root = Paths.discover().state / "logs"
            if folder.is_symlink() or not folder.is_dir() or not (
                folder.resolve().is_relative_to(root.resolve())
            ):
                raise ValueError(self.tr_text(
                    "No recording directory for last launch.", "Нет каталога записи последнего запуска.",
                ))
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        except (OSError, ValueError, RuntimeError) as error:
            self.fail(str(error))

    def show_log_usage(self):
        if self.busy or self.close_when_done or self.launch_busy():
            return
        root = Paths.discover().state / "logs"
        self.log_usage_result = None
        self.thread = LaunchThread(lambda cancel, _started: inventory(root, cancel), self)
        self.thread.result.connect(self.accept_log_usage)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finish_log_usage)
        self.controls()
        self.thread.start()

    def accept_log_usage(self, result):
        self.log_usage_result = result

    def finish_log_usage(self):
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        result = self.log_usage_result
        if result is None:
            return
        labels = {
            "launch": ("Launch logs", "Журналы запуска"),
            "reports": ("GPU reports", "Отчёты GPU"),
            "telemetry": ("MangoHud records", "Записи MangoHud"),
            "proton": ("Proton logs", "Журналы Proton"),
        }
        lines = [
            f"{self.tr_text(*labels[key])}: {result[key]['files']} | "
            f"{result[key]['bytes'] / 1024**2:.2f} MiB"
            for key in labels
        ]
        if result["limited"]:
            lines.append(self.tr_text("Partial inventory", "Неполный подсчёт"))
        lines.append(self.tr_text(
            "Logical file sizes; no files were deleted.",
            "Логический размер файлов; ничего не удалено.",
        ))
        QMessageBox.information(self, self.log_usage_button.text(), "\n".join(lines))

    def check_tools(self):
        if self.busy or self.close_when_done:
            return
        self.tool_result = None
        self.thread = LaunchThread(lambda _cancel, _started: tool_status(), self)
        self.thread.result.connect(self.accept_tool_status)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finish_tool_status)
        self.status.setText(self.tr_text("Checking tools…", "Проверка инструментов…"))
        self.controls()
        self.thread.start()

    def accept_tool_status(self, result):
        self.tool_result = result

    def finish_tool_status(self):
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        if self.tool_result is not None:
            result = self.tool_result
            lines = [
                name + ": " + (self.tr_text("found", "найден") if result[name] else
                               self.tr_text("missing", "не найден"))
                for name in ("mangohud", "gamemoderun", "gamemoded")
            ]
            lines.append(f"GameMode: {result['status']} | {result['detail']}")
            if result.get("gamemoded"):
                lines.extend(diagnostic_lines(result.get("host", {}), self.tr_text))
            lines.append(self.tr_text(
                "Global status only; actual game integration is not verified.",
                "Общий статус; работа внутри игры не подтверждена.",
            ))
            self.status.setText("\n".join(lines))

    def choose_overlay(self):
        game = self.selected()
        if not game or self.busy or self.launch_busy() or self.close_when_done:
            return
        try:
            old = self.compatibility.overlay(game.prefix_key)
            dialog = QDialog(self)
            dialog.setWindowTitle(self.overlay_button.text())
            layout = QFormLayout(dialog)
            enabled = QCheckBox(self.tr_text("Custom settings", "Свои настройки"))
            enabled.setChecked(old.enabled)
            layout.addRow(enabled)
            position = QComboBox()
            for value in POSITIONS:
                position.addItem(value, value)
            position.setCurrentIndex(POSITIONS.index(old.position))
            layout.addRow(self.tr_text("Position", "Позиция"), position)
            size = QSpinBox()
            size.setRange(12, 48)
            size.setValue(old.font_size)
            layout.addRow(self.tr_text("Font size", "Размер шрифта"), size)
            checks = {}
            for metric in METRICS:
                check = QCheckBox(metric)
                check.setChecked(metric in old.metrics)
                checks[metric] = check
                layout.addRow(check)
            record = QCheckBox(self.tr_text(
                "Record locally for 120 s (visible HUD required)",
                "Локальная запись 120 с (нужен видимый HUD)",
            ))
            record.setChecked(old.record)
            layout.addRow(record)
            note = QLabel(self.tr_text(
                "Enable MangoHud in game properties and choose a compatible performance profile. "
                "Without custom settings, visible HUD uses GameUnfold's basic metrics, not host config. "
                "Saving does not launch the game. No automatic uploads.",
                "Включи MangoHud в свойствах игры и выбери совместимый профиль. "
                "Без своих настроек видимый HUD использует базовые метрики GameUnfold, "
                "а не конфигурацию системы. Сохранение не запускает игру. Автоотправки нет.",
            ))
            note.setWordWrap(True)
            layout.addRow(note)
            buttons = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            )
            buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.tr_text("Save", "Сохранить"))
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr_text("Cancel", "Отмена"))
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addRow(buttons)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            overlay = Overlay(
                enabled.isChecked(), position.currentData(), size.value(),
                tuple(metric for metric, check in checks.items() if check.isChecked()),
                record.isChecked() and enabled.isChecked(),
            )
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            with managed_lock(managed_root()):
                current = next((g for g in self.library.list() if g.id == game.id), None)
                if current != game or self.compatibility.overlay(game.prefix_key) != old:
                    raise ValueError("Game or overlay settings changed; review again")
                self.compatibility.set_overlay(game.prefix_key, overlay)
            self.status.setText(self.tr_text("MangoHud settings saved.", "Настройки MangoHud сохранены."))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def edit_environment(self):
        game = self.selected()
        if not game or self.busy or self.launch_busy() or self.close_when_done:
            return
        try:
            expected = self.environment.get(game.prefix_key)
            dialog = EnvironmentDialog(expected, self.ru, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            if (self.selected() != game or self.busy or self.launch_busy()
                    or self.close_when_done):
                raise ValueError("Game changed; review again")
            if dialog.entries != expected:
                self.settings.remove("launch/trusted/" + game.prefix_key)
            self.environment.save(self.library, game, expected, dialog.entries)
            self.status.setText(self.tr_text("Saved", "Сохранено"))
        except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def choose_profile(self):
        game = self.selected()
        if not game or self.busy or self.launch_busy() or self.close_when_done:
            return
        try:
            old = self.compatibility.profile(game.prefix_key)
            labels = [
                self.tr_text("Custom (existing settings)", "Пользовательский (свои настройки)"),
                self.tr_text("Automatic", "Автоматический"),
                self.tr_text("Performance (GameMode)", "Производительность (GameMode)"),
                self.tr_text("Balanced (60 FPS)", "Сбалансированный (60 FPS)"),
                self.tr_text("Power saving (30 FPS)", "Энергосбережение (30 FPS)"),
                self.tr_text("Compatibility (no wrappers)", "Совместимость (без обёрток)"),
            ]
            label, ok = QInputDialog.getItem(
                self, self.profile_button.text(),
                self.tr_text("Per-game policy", "Политика запуска игры"),
                labels, MODES.index(old.mode), False,
            )
            if not ok or label not in labels:
                return
            mode = MODES[labels.index(label)]
            fps = None
            if mode == "custom":
                limits = ["Default", "30", "40", "45", "60", "90", "120", "144", "165", "240", "360"]
                if old.fps is not None and str(old.fps) not in limits:
                    limits.append(str(old.fps))
                value, ok = QInputDialog.getItem(
                    self, self.profile_button.text(),
                    self.tr_text("Optional FPS limit (MangoHud)", "Лимит FPS (MangoHud)"),
                    limits, limits.index(str(old.fps)) if old.fps is not None else 0, True,
                )
                if not ok:
                    return
                fps = None if value == "Default" else int(value)
            profile = Profile(mode, fps)
            preference = str(self.settings.value("graphics/preferred", "auto"))
            gpu = plan_gpu(tuple(self.gpu_options()), game.gpu or preference)
            if gpu.method == "blocked":
                raise ValueError("GPU selection blocked: " + gpu.reason)
            effective = resolve_profile(profile, game, gpu.gpu)
            message = (
                f"{labels[MODES.index(effective.mode)]}\n"
                f"GameMode: {effective.gamemode}\nMangoHud: {effective.mangohud}\n"
                f"FPS: {effective.fps or '-'}"
            )
            message += "\n" + self.tr_text(
                "Save only this game's profile? FPS limiting depends on MangoHud support.",
                "Сохранить профиль только этой игры? Лимит FPS зависит от поддержки MangoHud.",
            )
            if QMessageBox.question(
                self, self.profile_button.text(), message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            with managed_lock(managed_root()):
                current = next((g for g in self.library.list() if g.id == game.id), None)
                if current != game or self.compatibility.profile(game.prefix_key) != old:
                    raise ValueError("Game or profile changed; review again")
                self.compatibility.set_profile(game.prefix_key, profile)
            self.status.setText(self.tr_text("Profile saved.", "Профиль сохранён.") + f" {label}")
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def recommendation(self, game):
        default = str(self.settings.value("proton/default", ""))
        preference = str(self.settings.value("graphics/preferred", "auto"))
        runners = list(self.runner_options())
        for value in (game.runner, default):
            if value and Path(value).is_absolute() and valid_proton(Path(value)):
                path = Path(value).resolve(strict=True)
                if not any(r.path == path for r in runners):
                    runners.append(Proton(path.name, path, "explicit"))
        value = self.compatibility.mapping(game.prefix_key)
        summary = self.compatibility.cached(value) if value else None
        gpus = tuple(self.gpu_options())
        gpu = plan_gpu(gpus, game.gpu or preference)
        if gpu.method == "blocked":
            return recommend(game, runners, (), gpus, preference, default, summary)
        effective = resolve_profile(self.compatibility.profile(game.prefix_key), game, gpu.gpu)
        return recommend(
            replace(game, gamemode=effective.gamemode, mangohud=effective.mangohud),
            runners, self.compatibility.observations(game.prefix_key),
            gpus, preference, default, summary,
            self.compatibility.overlay(game.prefix_key).signature(effective),
        )

    def choose_recommended_runner(self):
        game = self.selected()
        if not game or not game.executable or self.busy or self.launch_busy():
            return
        try:
            result = self.recommendation(game)
            if result.blocked:
                raise ValueError(self.tr_text(
                    "GPU selection blocked; check Graphics: ",
                    "Выбор GPU заблокирован; проверь раздел «Графика»: ",
                ) + result.blocked)
            if not result.choices:
                raise ValueError(self.tr_text(
                    "No installed Proton versions found.", "Не найдено установленных версий Proton.",
                ))
            reasons = {
                "confirmed": ("User-confirmed on matching launch settings",
                              "Подтверждено пользователем при совпадающих параметрах"),
                "reported_failure": ("User-reported failure", "Пользователь отметил ошибку"),
                "process_failure": ("Process failure, unconfirmed", "Ошибка процесса без оценки"),
                "current": ("Current effective runner", "Текущая версия"),
                "default": ("Global default", "Общая версия по умолчанию"),
                "untested": ("No matching evidence", "Нет совпадающих результатов"),
            }
            labels = [
                f"{c.name} | {reasons[c.reason][int(self.ru)]} | {c.path}"
                for c in result.choices
            ]
            prompt = self.tr_text(
                "Choose an installed runner. This is a heuristic, not a compatibility guarantee.",
                "Выбери установленную версию. Это рекомендация, а не гарантия совместимости.",
            )
            prompt += f"\nGPU: {result.gpu or 'system'} | ProtonDB: {result.community_tier or '-'}"
            prompt += "\n" + self.tr_text(
                "ProtonDB summary is informational and does not rank individual versions.",
                "Сводная оценка ProtonDB не определяет порядок отдельных версий.",
            )
            selected, ok = QInputDialog.getItem(
                self, self.recommend_button.text(), prompt, labels, 0, False,
            )
            if not ok or selected not in labels:
                return
            choice = result.choices[labels.index(selected)]
            confirmation = self.tr_text(
                "Save only the Proton selection for this game? On next launch the existing "
                "prefix manager will back up the prefix if its runner changes. No launch now.",
                "Сохранить только версию Proton для этой игры? При следующем запуске менеджер "
                "создаст резервную копию префикса при смене версии. Сейчас игра не запускается.",
            )
            if QMessageBox.question(
                self, self.recommend_button.text(), confirmation + f"\n{choice.path}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            with managed_lock(managed_root()):
                if self.recommendation(game) != result:
                    raise ValueError(self.tr_text(
                        "Recommendation changed; try again.", "Рекомендация изменилась; повтори.",
                    ))
                self.library.select_runner(game, choice.path)
            self.refresh()
            self.status.setText(self.tr_text(
                "Proton selection saved.", "Версия Proton сохранена.",
            ))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def show_metadata(self):
        game = self.selected()
        if not game or self.busy or self.launch_busy() or self.close_when_done:
            return
        try:
            expected = self.compatibility.mapping(game.prefix_key)
            locale = "russian" if self.ru else "english"
            try:
                saved = self.metadata.cached(expected, locale) if expected else None
            except (OSError, ValueError, sqlite3.Error):
                saved = None
            title = self.metadata_button.text()
            actions = [
                self.tr_text("Search by title (online)", "Поиск по названию (онлайн)"),
                self.tr_text("Enter AppID (online)", "Ввести AppID (онлайн)"),
                self.tr_text("View cached metadata (offline)", "Просмотр кэша (офлайн)"),
            ]
            if expected:
                actions.append(self.tr_text("Refresh linked AppID (online)", "Обновить связанный AppID"))
            cover_action = self.tr_text("Download Steam cover (online)", "Загрузить обложку Steam")
            if expected:
                actions.append(cover_action)
            edit_action = self.tr_text("Edit local metadata", "Редактировать метаданные вручную")
            actions.append(edit_action)
            retry = self.metadata_retry
            retry_action = self.tr_text("Retry selected Steam AppID", "Повторить запрос выбранного AppID")
            if retry is not None and retry[:3] == (game, expected, locale):
                actions.append(f"{retry_action} {retry[3]}")
            selected, ok = QInputDialog.getItem(self, title, title, actions, 0, False)
            if not ok or self.busy or self.launch_busy() or self.close_when_done:
                return
            current = self.manual_metadata.all().get(game.prefix_key, LocalMetadata())
            inherited = effective(None, saved[0] if saved else None)
            if selected == edit_action:
                dialog = LocalMetadataDialog(self, current, inherited, self.ru)
                if (dialog.exec() == QDialog.DialogCode.Accepted and dialog.value is not None
                        and not self.busy and not self.launch_busy() and not self.close_when_done):
                    self.manual_metadata.save(self.library, game, current, dialog.value)
                    self.refresh()
                return
            if selected == actions[2]:
                box = QMessageBox(self)
                box.setWindowTitle(title)
                box.setTextFormat(Qt.TextFormat.PlainText)
                box.setText(
                    game.title + "\n" + local_text(effective(current, saved[0] if saved else None), self.ru)
                    + "\n\n" + (
                        self.tr_text("Steam cache: ", "Кэш Steam: ")
                        + datetime.fromtimestamp(saved[1]).strftime("%Y-%m-%d %H:%M")
                        if saved else self.tr_text("No Steam cache.", "Нет кэша Steam.")
                    ) + "\n" + self.tr_text("Local overrides take priority.", "Ручные поля имеют приоритет.")
                )
                box.exec()
                return
            snapshot = (game, expected, locale)
            if retry is not None and selected == f"{retry_action} {retry[3]}":
                if retry[:3] == snapshot and self.selected() == game:
                    self.start_metadata_task(snapshot, "details", retry[3])
            elif selected == actions[0]:
                query, ok = QInputDialog.getText(
                    self, title, self.tr_text(
                        "Search text will be sent to Steam. Edit before sending:",
                        "Текст поиска будет отправлен в Steam. Его можно изменить:",
                    ), text=game.title[:200],
                )
                if ok:
                    query = search_term(query)
                    self.start_metadata_task(snapshot, "search", query)
            elif selected == actions[1]:
                value, ok = QInputDialog.getText(
                    self, title, self.tr_text("Public Steam AppID", "Публичный Steam AppID"),
                    text=str(expected or ""),
                )
                if ok:
                    self.start_metadata_task(snapshot, "details", appid(value))
            elif selected == cover_action and expected:
                self.start_metadata_task(snapshot, "cover", (expected, saved[0].header if saved else None))
            elif expected and selected == actions[3]:
                self.start_metadata_task(snapshot, "details", expected)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def start_metadata_task(self, snapshot, operation, value):
        if self.busy or self.launch_busy() or self.close_when_done:
            return
        game, expected, locale = snapshot
        self.metadata_snapshot = (game, expected, locale, operation, value)
        self.metadata_result = None
        self.metadata_finished = False

        def task(cancel, _started):
            try:
                if operation == "search":
                    return search(value, locale)
                if operation == "cover":
                    key, header = value
                    def resolve_header(app_id, language):
                        details = self.metadata.refresh(app_id, language, force=True)
                        return details.header if details else None

                    return self.cover_cache.refresh_appid(
                        key, locale, normalize_cover, cancel, header=header,
                        resolve_header=resolve_header,
                    )
                return self.metadata.refresh(value, locale, force=True)
            except CoverUnavailable:
                return COVER_UNAVAILABLE
            except TimeoutError:
                return METADATA_TIMEOUT

        self.thread = LaunchThread(task, self)
        self.thread.result.connect(self.accept_metadata)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finish_metadata)
        self.status.setText(self.tr_text("Fetching Steam metadata…", "Получение данных Steam…"))
        self.controls()
        self.thread.start()

    def accept_metadata(self, result):
        self.metadata_result = result
        self.metadata_finished = True

    def finish_metadata(self):
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        game, expected, locale, operation, value = self.metadata_snapshot
        result, finished = self.metadata_result, self.metadata_finished
        self.metadata_snapshot = self.metadata_result = None
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        if not finished or self.launch_busy():
            return
        try:
            current = next((g for g in self.library.list() if g.id == game.id), None)
            if (current is None or current.prefix_key != game.prefix_key
                    or current.title != game.title or current.executable != game.executable
                    or self.compatibility.mapping(game.prefix_key) != expected):
                raise ValueError("Game or Steam AppID changed; review again")
            if result is COVER_UNAVAILABLE:
                key, _header = value
                self.fail(self.tr_text(
                    f"Steam cover for AppID {key} unavailable (HTTP 403/404). Existing cover and link unchanged.",
                    f"Обложка Steam для AppID {key} недоступна (HTTP 403/404). "
                    "Прежняя обложка и связь не изменены.",
                ))
                return
            if result is METADATA_TIMEOUT:
                if operation == "details":
                    self.metadata_retry = (game, expected, locale, value)
                    self.fail(self.tr_text(
                        f"Steam timed out. AppID {value} retained for retry in Metadata. Existing link/cache unchanged.",
                        f"Steam не ответил вовремя. AppID {value} сохранён для повтора в метаданных. "
                        "Прежняя связь и кэш не изменены.",
                    ))
                else:
                    self.fail(self.tr_text("Steam timed out. Try again.", "Steam не ответил вовремя. Повтори запрос."))
                return
            if operation == "details" and self.metadata_retry == (game, expected, locale, value):
                self.metadata_retry = None
            if not result:
                self.status.setText(self.tr_text("No matching data.", "Подходящих данных нет."))
                return
            title = self.metadata_button.text()
            if operation == "cover":
                key, _header = value
                if key != expected:
                    with managed_lock(managed_root()):
                        self.compatibility.confirm_mapping(self.library, game, expected, key)
                self.refresh()
                self.status.setText(self.tr_text(
                    "Steam cover cached; manual covers take priority.",
                    "Обложка Steam сохранена в кэше; пользовательская обложка имеет приоритет.",
                ))
                return
            if operation == "search":
                labels = [f"{hit.title} — AppID {hit.appid}" for hit in result]
                choice, ok = QInputDialog.getItem(
                    self, title, self.tr_text("Select a listing", "Выбери карточку Steam"),
                    labels, 0, False,
                )
                if ok and choice in labels:
                    self.start_metadata_task(
                        (game, expected, locale), "details", result[labels.index(choice)].appid,
                    )
                return
            if not confirm_metadata(self, title, game, expected, result, self.ru):
                self.status.setText(self.tr_text("Link unchanged.", "Связь не изменена."))
                return
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            with managed_lock(managed_root()):
                self.compatibility.confirm_mapping(self.library, game, expected, result.appid)
            self.refresh()
            self.status.setText(self.tr_text("Steam metadata linked.", "Метаданные Steam привязаны."))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def choose_appid(self):
        game = self.selected()
        if not game or self.busy:
            return
        try:
            current = self.compatibility.mapping(game.prefix_key)
            value, ok = QInputDialog.getText(
                self, "Steam AppID",
                self.tr_text(
                    "Enter the matching Steam store AppID; blank removes the link.",
                    "Укажи AppID соответствующей игры в Steam; пустое поле удалит связь.",
                ), text=str(current or ""),
            )
            if ok and not self.busy:
                self.compatibility.set_mapping(
                    game.prefix_key, appid(value) if value.strip() else None,
                )
                self.refresh()
        except (OSError, ValueError, sqlite3.Error) as error:
            self.fail(str(error))

    def show_compatibility(self):
        game = self.selected()
        if not game or self.busy:
            return
        try:
            value = self.compatibility.mapping(game.prefix_key)
            cached = self.compatibility.cached(value) if value else None
            observations = self.compatibility.observations(game.prefix_key)
            lines = [f"{game.title}\nSteam AppID: {value or '-'}"]
            if cached:
                stamp = datetime.fromtimestamp(cached["fetched"]).strftime("%Y-%m-%d %H:%M")
                lines.append(
                    f"ProtonDB: {cached['tier'] or '-'} | trending: "
                    f"{cached['trending'] or '-'} | reports: {cached['total']} | {stamp}"
                )
            else:
                lines.append(self.tr_text("No cached ProtonDB data.", "Нет данных ProtonDB в кэше."))
            lines.append(self.tr_text(
                "Community rating is not a guarantee. Exit 0 is not proof of gameplay.",
                "Оценка сообщества не гарантирует запуск. Код 0 не доказывает работоспособность.",
            ))
            labels = []
            for obs in observations:
                stamp = datetime.fromtimestamp(obs["started"]).strftime("%Y-%m-%d %H:%M")
                label = (f"#{obs['id']} {stamp} | {Path(obs['runner']).name} | "
                         f"{obs['outcome']} | {obs['verdict']}")
                labels.append(label)
                lines.append(label + f" | {obs['seconds']} s | GPU: {obs['gpu']}")
            box = QMessageBox(self)
            box.setWindowTitle(self.compat_button.text())
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText("\n".join(lines))
            mark = None
            if labels:
                mark = box.addButton(self.tr_text("Rate a launch…", "Оценить запуск…"),
                                     QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if mark is None or box.clickedButton() != mark or self.busy:
                return
            selected, ok = QInputDialog.getItem(
                self, self.compat_button.text(), self.tr_text("Launch", "Запуск"),
                labels, 0, False,
            )
            if not ok or selected not in labels:
                return
            verdicts = [
                self.tr_text("Works", "Работает"), self.tr_text("Fails", "Не работает"),
                self.tr_text("Unconfirmed", "Не подтверждено"),
            ]
            verdict, ok = QInputDialog.getItem(
                self, self.compat_button.text(), self.tr_text("Your assessment", "Твоя оценка"),
                verdicts, 2, False,
            )
            if ok and verdict in verdicts:
                self.compatibility.mark(
                    game.prefix_key, observations[labels.index(selected)]["id"],
                    ("works", "fails", "unconfirmed")[verdicts.index(verdict)],
                )
        except (OSError, ValueError, sqlite3.Error) as error:
            self.fail(str(error))

    def refresh_compatibility(self):
        game = self.selected()
        if not game or self.busy or self.close_when_done:
            return
        try:
            value = self.compatibility.mapping(game.prefix_key)
            if not value:
                raise ValueError(self.tr_text("Set Steam AppID first.", "Сначала укажи Steam AppID."))
        except (OSError, ValueError, sqlite3.Error) as error:
            self.fail(str(error))
            return
        # Only the public app ID is sent; nothing is uploaded automatically.
        self.compat_result = None
        self.compat_key = game.prefix_key
        self.thread = LaunchThread(
            lambda _cancel, _started: self.compatibility.refresh(value), self,
        )
        self.thread.result.connect(self.accept_compatibility)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished_compatibility)
        self.status.setText(self.tr_text("Fetching ProtonDB…", "Получение ProtonDB…"))
        self.controls()
        self.thread.start()

    def accept_compatibility(self, result):
        self.compat_result = result

    def finished_compatibility(self):
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        if self.compat_result is not None:
            self.status.setText(self.tr_text(
                "ProtonDB cache available.", "Данные ProtonDB доступны в кэше.",
            ))

    def import_exe(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr_text("Select EXE", "Выбрать EXE"), "", "Windows (*.exe *.EXE)"
        )
        if path:
            self.edit_dialog(Path(path).stem, path)

    def import_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, self.tr_text("Game folder", "Папка игры")
        )
        if not folder or self.busy:
            return
        self.scan_result = None
        self.thread = LaunchThread(lambda _cancel, _started: scan_folder(Path(folder)), self)
        self.thread.result.connect(self.accept_scan)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished_scan)
        self.status.setText(self.tr_text("Scanning…", "Поиск…"))
        self.controls()
        self.thread.start()

    def accept_scan(self, result):
        self.scan_result = result

    def finished_scan(self):
        self.thread.deleteLater()
        self.thread = None
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
            return
        if self.scan_result is None:
            return
        candidates, truncated = self.scan_result
        if not candidates:
            self.status.setText(self.tr_text("No EXE found", "EXE не найден"))
            return
        self.status.setText(self.tr_text(
            "Partial scan; choose manually if needed.",
            "Поиск ограничен; при необходимости выбери EXE вручную.",
        ) if truncated else self.tr_text("Select an executable", "Выбери исполняемый файл"))
        choice, ok = QInputDialog.getItem(
            self, self.heading.text(), self.tr_text("Choose game EXE", "Выбери EXE игры"),
            [str(path) for path in candidates], 0, False,
        )
        if ok:
            self.edit_dialog(Path(choice).stem, choice)

    def check_library_health(self):
        if self.busy or self.launch_busy() or self.close_when_done:
            return
        try:
            dialog = LibraryHealthDialog(self, health.review(self.library))
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            if self.busy or self.launch_busy() or self.close_when_done:
                return
            keys = {row.key for row in dialog.rows if row.status == "REPAIR"}
            if self.active_key() in keys:
                raise ValueError("Cannot repair a running game")
            # Clear trust before changing the database; a refused repair may also clear trust.
            for key in keys:
                self.settings.remove("launch/trusted/" + key)
            self.settings.sync()
            if self.settings.status() != self.settings.Status.NoError:
                raise ValueError("Could not clear launch trust")
            health.apply(self.library, dialog.old, dialog.new, dialog.rows,
                         individual=dialog.individual)
            self.refresh()
            self.status.setText(self.tr_text("Game paths repaired", "Пути к играм исправлены"))
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            self.fail(self.tr_text("Path review failed; refresh and try again.",
                                  "Проверка путей не удалась; обнови и повтори."))

    def edit_game(self):
        game = self.selected()
        if game:
            self.edit_dialog(game.title, game.executable or "", game)

    def edit_dialog(self, title, executable, game=None):
        dialog = GameDialog(
            self, title, executable, game.runner or "" if game else "",
            game.gamemode if game else False, game.mangohud if game else False,
            game.gpu or "" if game else "", game.arguments if game else "",
        )
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                with managed_lock(managed_root()):
                    game_id = self.library.save(
                        *dialog.values(), game_id=game.id if game else None,
                        gpu=dialog.gpu.currentData(), arguments=dialog.arguments.text(),
                    )
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
                self.fail(str(error))
                QMessageBox.warning(self, self.heading.text(), str(error))
                continue
            if self.source_filter.currentData() == "steam":
                self.source_filter.setCurrentIndex(0)
            self.refresh()
            self.list.setCurrentRow(next(
                (i for i, item in enumerate(self.games) if item.id == game_id), -1
            ))
            self.status.setText(self.tr_text("Saved", "Сохранено"))
            break

    def remove_game(self):
        game = self.selected()
        if not game:
            return
        if QMessageBox.question(
            self, self.heading.text(),
            self.tr_text("Remove record only? Files and saves are kept.",
                         "Удалить только запись? Файлы и сохранения останутся."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.environment.remove(self.library, game)
            self.refresh()
        except (OSError, ValueError, sqlite3.Error, RuntimeError) as error:
            self.fail(str(error))

    def play_game(self):
        game = self.selected()
        if game is None or self.busy or self.close_when_done or self.launch_busy():
            return
        runner = game.runner or str(self.settings.value("proton/default", ""))
        try:
            checks = self.launch_checks(game)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))
            return
        state, report = self.readiness_report(checks)
        if any(item.status == "blocked" for item in checks):
            self.fail(state)
            if self.detail_key == game.prefix_key:
                self.game_readiness.setText(state)
            self.show_launch_blockers(checks, report)
            return
        if self.detail_key == game.prefix_key:
            self.game_readiness.setText(state)
        self.play(game, runner)

    def fail(self, error):
        self.status.setText(self.tr_text("Error: ", "Ошибка: ") + error)

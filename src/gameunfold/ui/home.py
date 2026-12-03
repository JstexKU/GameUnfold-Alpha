"""Compact local dashboard; no network or hardware discovery on open."""
import shutil
import sqlite3
from html import escape
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gameunfold.library.covers import preferred_cover
from gameunfold.library.local import filter_games
from gameunfold.ui.icons import outline_icon
from gameunfold.ui.library import cover_icon
from gameunfold.ui.posters import PosterDelegate
from gameunfold.ui.storage import size


class HomePage(QWidget):
    def __init__(self, library, preferred, navigate, open_game, *,
                 compatibility=None, cover_cache=None, steam_records=None):
        super().__init__()
        self.library = library
        self.preferred = preferred
        self.navigate = navigate
        self.open_game = open_game
        self.resume_game = open_game
        self.compatibility = compatibility
        self.cover_cache = cover_cache
        self.steam_records = steam_records
        self.ru = False
        self.compact_shelves = False
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        panel = QWidget()
        scroll.setWidget(panel)
        self.dashboard_layout = layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(8)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.summary = QLabel()
        self.readiness = QLabel()
        self.hardware_summary = QLabel()
        self.hardware_snapshot = None
        self.hardware_error = False
        self.hardware_button = QPushButton()
        self.hardware_button.clicked.connect(lambda: self.navigate("hardware"))
        self.recent_label = QLabel()
        self.favorite_label = QLabel()
        self.status = QLabel()
        for label in (self.summary, self.readiness, self.status, self.hardware_summary):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.header = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.header.addWidget(self.heading, 1)
        self.add_game_button = QPushButton()
        self.add_game_button.setProperty("primaryAction", True)
        self.header.addWidget(self.add_game_button)
        layout.addLayout(self.header)
        self.continue_id = None
        self.continue_panel = QFrame()
        self.continue_panel.setObjectName("dashboardPanel")
        hero = QHBoxLayout(self.continue_panel)
        self.continue_art = QLabel()
        self.continue_art.setFixedSize(88, 120)
        self.continue_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero.addWidget(self.continue_art)
        column = QVBoxLayout()
        self.continue_label = QLabel()
        self.continue_title = QLabel()
        self.continue_title.setTextFormat(Qt.TextFormat.PlainText)
        self.continue_title.setWordWrap(True)
        self.continue_title.setStyleSheet("font-size: 20px; font-weight: bold")
        self.continue_button = QPushButton()
        self.continue_button.setProperty("primaryAction", True)
        self.continue_button.clicked.connect(self.resume_recent)
        self.continue_details = QPushButton()
        self.continue_details.clicked.connect(self.open_recent)
        column.addWidget(self.continue_label)
        column.addWidget(self.continue_title)
        self.hero_actions = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.hero_actions.addWidget(self.continue_button)
        self.hero_actions.addWidget(self.continue_details)
        column.addLayout(self.hero_actions)
        hero.addLayout(column, 1)
        layout.addWidget(self.continue_panel)
        self.continue_panel.hide()
        self.metrics = metrics = QHBoxLayout()
        metrics.addWidget(self.summary, 1)
        layout.addLayout(metrics)
        self.hardware_panel = hardware_panel = QFrame()
        hardware_panel.setObjectName("dashboardPanel")
        hardware_layout = QVBoxLayout(hardware_panel)
        hardware_layout.setContentsMargins(14, 12, 14, 12)
        hardware_layout.addWidget(self.hardware_summary)
        self.gpu_data = None
        self.gpu_active = False
        self.gpu_summary = QLabel()
        self.gpu_summary.setWordWrap(True)
        self.gpu_summary.setTextFormat(Qt.TextFormat.PlainText)
        hardware_layout.addWidget(self.gpu_summary)
        self.gpu_button = QPushButton()
        self.gpu_button.clicked.connect(lambda: self.navigate("launch"))
        self.hardware_actions = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.hardware_actions.addWidget(self.hardware_button)
        self.hardware_actions.addWidget(self.gpu_button)
        hardware_layout.addLayout(self.hardware_actions)
        hardware_layout.addStretch(1)
        self.render_gpu()
        self.render_hardware()
        self.storage_report = None
        self.storage_failed = False
        self.storage_panel = storage_panel = QFrame()
        storage_panel.setObjectName("dashboardPanel")
        storage_layout = QVBoxLayout(storage_panel)
        storage_layout.setContentsMargins(14, 12, 14, 12)
        self.storage_summary = QLabel()
        self.storage_summary.setWordWrap(True)
        self.storage_summary.setTextFormat(Qt.TextFormat.PlainText)
        storage_layout.addWidget(self.storage_summary)
        self.storage_rows = QVBoxLayout()
        storage_layout.addLayout(self.storage_rows)
        self.storage_button = QPushButton()
        self.storage_button.clicked.connect(lambda: self.navigate("storage"))
        storage_layout.addWidget(self.storage_button)
        storage_layout.addStretch(1)
        self.render_storage()
        self.quick_label = QLabel()
        self.system_label = QLabel()
        for label in (self.quick_label, self.system_label):
            label.setStyleSheet("font-size: 16px; font-weight: bold")
        layout.addWidget(self.quick_label)
        self.actions = actions = QGridLayout()
        self.action_columns = 0
        self.buttons = {}
        for key in ("library", "installations", "steam"):
            button = QPushButton()
            button.clicked.connect(lambda _checked=False, page=key: self.navigate(page))
            self.buttons[key] = button
        self.more_button = QPushButton()
        self.more_menu = QMenu(self.more_button)
        self.extra_actions = {}
        for key in ("downloads", "proton", "diagnostics"):
            action = self.more_menu.addAction(key)
            action.triggered.connect(lambda _checked=False, page=key: self.navigate(page))
            self.extra_actions[key] = action
        self.more_button.setMenu(self.more_menu)
        layout.addLayout(actions)
        self.recent = QListWidget()
        self.favorites = QListWidget()
        for label, widget in ((self.recent_label, self.recent), (self.favorite_label, self.favorites)):
            label.setStyleSheet("font-size: 16px; font-weight: bold")
            widget.setObjectName("dashboardShelf")
            widget.setMovement(QListView.Movement.Static)
            widget.setResizeMode(QListView.ResizeMode.Adjust)
            widget.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
            widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            widget.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
            widget.setItemDelegate(PosterDelegate(widget))
            layout.addWidget(label)
            layout.addWidget(widget)
            widget.itemActivated.connect(self.activate)
        layout.addWidget(self.system_label)
        self.system_hint = QLabel()
        self.system_hint.setWordWrap(True)
        self.system_hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.system_hint)
        self.system_toggle = QPushButton()
        self.system_toggle.setCheckable(True)
        self.system_toggle.toggled.connect(self.set_system_expanded)
        layout.addWidget(self.system_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self.system_details = QWidget()
        details = QVBoxLayout(self.system_details)
        details.setContentsMargins(0, 0, 0, 0)
        details.addWidget(self.readiness)
        self.system_panels = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.system_panels.addWidget(hardware_panel, 1)
        self.system_panels.addWidget(storage_panel, 1)
        details.addLayout(self.system_panels)
        layout.addWidget(self.system_details)
        self.set_system_expanded(False)
        self.render_system_hint()
        layout.addWidget(self.status)
        layout.addStretch(1)
        self.reflow(self.width(), resize_shelves=False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow(event.size().width())

    def reflow(self, width, *, resize_shelves=True):
        compact = width < 520
        direction = (
            QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight
        )
        for group in (self.header, self.hero_actions, self.metrics):
            group.setDirection(direction)
        self.system_panels.setDirection(
            QBoxLayout.Direction.LeftToRight if width >= 850 else QBoxLayout.Direction.TopToBottom
        )
        self.hardware_actions.setDirection(
            QBoxLayout.Direction.LeftToRight
            if 520 <= width < 850 or width >= 1100
            else QBoxLayout.Direction.TopToBottom
        )
        compact_shelves = width < 700
        if resize_shelves and compact_shelves != self.compact_shelves:
            self.compact_shelves = compact_shelves
            for shelf in (self.recent, self.favorites):
                self.size_shelf(shelf, shelf.viewMode() == QListView.ViewMode.IconMode)
        columns = 1 if compact else 3 if width >= 850 else 2
        if columns == self.action_columns:
            return
        self.action_columns = columns
        for index, button in enumerate((*self.buttons.values(), self.more_button)):
            self.actions.removeWidget(button)
            self.actions.addWidget(button, index // columns, index % columns)

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_language(self, ru):
        self.ru = ru
        try:
            release = version("gameunfold")
        except PackageNotFoundError:
            release = "development"
        self.heading.setText(f"GameUnfold {release}")
        for key, en, russian in (
            ("library", "Open library", "Открыть библиотеку"),
            ("installations", "Install a game", "Установить игру"),
            ("downloads", "Downloads", "Загрузки"),
            ("proton", "Manage Proton", "Управление Proton"),
            ("steam", "Steam library", "Библиотека Steam"),
            ("diagnostics", "Diagnostics", "Диагностика"),
        ):
            action = self.buttons.get(key) or self.extra_actions[key]
            action.setText(self.tr_text(en, russian))
        self.more_button.setText(self.tr_text("More actions", "Другие действия"))
        self.set_system_expanded(self.system_toggle.isChecked())
        self.add_game_button.setText(self.tr_text("Add game…", "Добавить игру…"))
        self.quick_label.setText(self.tr_text("Quick actions", "Быстрые действия"))
        self.system_label.setText(self.tr_text("System overview", "Обзор системы"))
        self.continue_label.setText(self.tr_text("Continue playing", "Продолжить игру"))
        self.continue_button.setText(self.tr_text("Play", "Играть"))
        self.continue_details.setText(self.tr_text("Open game", "Открыть игру"))
        self.recent_label.setText(self.tr_text("Recently played", "Недавние игры"))
        self.favorite_label.setText(self.tr_text("Favorites", "Избранное"))
        self.render_hardware()
        self.render_gpu()
        self.render_storage()
        self.render_system_hint()
        self.refresh()

    def set_system_expanded(self, expanded):
        self.system_details.setVisible(expanded)
        self.system_toggle.setText(self.tr_text(
            "Hide system details" if expanded else "Show system details",
            "Скрыть подробности" if expanded else "Показать подробности системы",
        ))

    def render_system_hint(self):
        notices = []
        if self.gpu_active:
            notices.append(self.tr_text("Game launch in progress", "Выполняется запуск игры"))
        if self.gpu_data and self.gpu_data.get("error"):
            notices.append(self.tr_text("GPU monitoring error", "Ошибка мониторинга GPU"))
        if self.hardware_error:
            notices.append(self.tr_text("Hardware check failed", "Проверка оборудования не удалась"))
        if self.storage_failed:
            notices.append(self.tr_text("Storage scan failed", "Не удалось проверить хранилище"))
        if self.storage_report and any(
            fs.total > 0 and fs.available / fs.total < 0.1
            for fs in self.storage_report.inventory.filesystems
        ):
            notices.append(self.tr_text("Low disk space (last scan)", "Мало места (последняя проверка)"))
        self.system_hint.setText(" · ".join(notices))
        self.system_hint.setVisible(bool(notices))

    def set_storage(self, report, failed=False):
        self.storage_report = report
        self.storage_failed = failed
        self.render_storage()
        self.render_system_hint()

    def render_storage(self):
        self.storage_button.setText(self.tr_text("Manage storage", "Управление хранилищем"))
        while self.storage_rows.count():
            item = self.storage_rows.takeAt(0)
            item.widget().hide()
            item.widget().deleteLater()
        report = self.storage_report
        if report is None:
            self.storage_summary.setText(self.tr_text(
                "Storage scan unavailable" if self.storage_failed else "Storage not scanned yet",
                "Сканирование недоступно" if self.storage_failed else "Хранилище ещё не проверено",
            ))
            return
        filesystems = report.inventory.filesystems
        heading = self.tr_text("Last storage scan", "Последнее сканирование хранилища")
        if self.storage_failed:
            heading += self.tr_text(" · refresh failed", " · обновление не удалось")
        if report.inventory.limited or report.warnings:
            heading += self.tr_text(" · partial report", " · неполный отчёт")
        if not filesystems:
            heading += self.tr_text(" · no filesystems found", " · файловые системы не найдены")
        if len(filesystems) > 3:
            heading += self.tr_text(" · showing 3 of ", " · показано 3 из ") + str(len(filesystems))
        self.storage_summary.setText(heading)
        for fs in filesystems[:3]:
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            description = (
                str(fs.path) + "\n"
                + self.tr_text("Available: ", "Доступно: ") + size(fs.available)
                + " / " + size(fs.total)
            )
            if fs.total > 0 and fs.available / fs.total < 0.1:
                description += self.tr_text(" · low space", " · мало места")
            label.setText(description)
            self.storage_rows.addWidget(label)
            if fs.total > 0:
                used = max(0, min(100, 100 * (fs.total - fs.free) / fs.total))
                bar = QProgressBar()
                bar.setRange(0, 1000)
                bar.setValue(round(used * 10))
                bar.setFormat(self.tr_text("Used: ", "Занято: ") + f"{used:.1f}%")
                self.storage_rows.addWidget(bar)

    def set_gpu(self, data, active=False):
        self.gpu_data = data
        self.gpu_active = active
        self.render_gpu()
        self.render_system_hint()

    def render_gpu(self):
        self.gpu_button.setText(self.tr_text("Launch diagnostics", "Диагностика запуска"))
        data = self.gpu_data or {}
        latest = data.get("latest") or {}
        metrics = latest.get("metrics") or ()
        if self.gpu_active and "history" not in data:
            heading = self.tr_text("Launch in progress · latest GPU sample",
                                   "Запуск выполняется · последний замер GPU")
        elif data:
            heading = self.tr_text("Last launch · GPU sample", "Последний запуск · замер GPU")
        else:
            heading = self.tr_text("No GPU observations yet", "Наблюдений GPU пока нет")
        lines = [heading]
        if data.get("error"):
            lines.append(self.tr_text("Monitoring error", "Ошибка мониторинга"))
        if not metrics and (data or self.gpu_active):
            lines.append(self.tr_text("No device metrics available", "Нет показателей устройств"))
        if metrics:
            lines.append(self.tr_text("Device-wide metrics (not game-only)",
                                      "Общая нагрузка устройств (не только игра)"))

        def fmt(value, unit):
            return "—" if value is None else f"{value}{unit}"

        for item in metrics:
            lines.extend((
                f'{item.get("name") or "GPU"} [{item.get("pci") or "—"}]',
                (
                    f'GPU {fmt(item.get("load"), "%")} | '
                    f'VRAM {fmt(item.get("used_mib"), " MiB")} / '
                    f'{fmt(item.get("total_mib"), " MiB")} | '
                    f'{fmt(item.get("temperature"), " °C")}'
                ),
            ))
        self.gpu_summary.setText("\n".join(lines))

    def set_hardware(self, snapshot, failed=False):
        self.hardware_snapshot = snapshot
        self.hardware_error = failed
        self.render_hardware()
        self.render_system_hint()

    def render_hardware(self):
        self.hardware_button.setText(self.tr_text("Hardware details", "Оборудование"))
        data = self.hardware_snapshot
        if data is None or self.hardware_error:
            self.hardware_summary.setText(self.tr_text(
                "Hardware snapshot unavailable" if self.hardware_error else "Hardware not checked yet",
                "Снимок оборудования недоступен" if self.hardware_error else "Оборудование ещё не проверено",
            ))
            return
        unknown = self.tr_text("Unknown", "Не определено")

        def gib(value):
            return f"{value / 1024**3:.1f} GiB" if value is not None else unknown

        lines = [
            self.tr_text("Last hardware snapshot", "Последний снимок оборудования"),
            f"CPU: {data.cpu or unknown}",
            self.tr_text("RAM: ", "ОЗУ: ") + gib(data.memory_total),
            self.tr_text("Available RAM: ", "Доступно ОЗУ: ") + gib(data.memory_available),
        ]
        for gpu in data.gpus:
            lines.append(f"GPU: {gpu.name} · VRAM: {gib(gpu.vram_bytes)}")
        if not data.gpus:
            lines.append(f"GPU: {unknown}")
        self.hardware_summary.setText("\n".join(lines))

    def game_cover(self, game, mappings):
        source = getattr(game, "cover", None)
        if not source and self.cover_cache is not None and getattr(game, "prefix_key", None):
            try:
                source = preferred_cover(
                    game, mappings, self.cover_cache, "russian" if self.ru else "english",
                )
            except (OSError, ValueError):
                source = None
        return cover_icon(source)

    def update_continue(self, game, mappings):
        self.continue_id = game.id if game is not None else None
        self.continue_panel.setVisible(game is not None)
        self.continue_art.clear()
        self.continue_title.clear()
        executable = getattr(game, "executable", None)
        try:
            available = bool(executable and Path(executable).is_file())
        except (OSError, ValueError):
            available = False
        self.continue_button.setEnabled(available)
        if game is not None:
            self.continue_title.setText(game.title)
            icon = self.game_cover(game, mappings)
            if icon.isNull():
                icon = outline_icon("game", self.palette())
            self.continue_art.setPixmap(icon.pixmap(QSize(88, 120)))

    def resume_recent(self):
        if self.continue_id is not None:
            self.resume_game(self.continue_id)

    def open_recent(self):
        if self.continue_id is not None:
            self.open_game(self.continue_id)

    def fill(self, widget, games, empty, mappings):
        widget.clear()
        widget.setViewMode(QListView.ViewMode.IconMode if games else QListView.ViewMode.ListMode)
        widget.setFlow(QListView.Flow.LeftToRight if games else QListView.Flow.TopToBottom)
        widget.setWrapping(False)
        self.size_shelf(widget, bool(games))
        for game in games:
            item = QListWidgetItem(self.game_cover(game, mappings), game.title)
            item.setData(Qt.ItemDataRole.UserRole, game.id)
            item.setToolTip(escape(game.title))
            widget.addItem(item)
        if not games:
            item = QListWidgetItem(empty)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            widget.addItem(item)

    def size_shelf(self, widget, populated):
        if self.compact_shelves:
            grid, icon, height = QSize(108, 144), QSize(88, 100), 164
        else:
            grid, icon, height = QSize(124, 164), QSize(104, 120), 184
        widget.setGridSize(grid if populated else QSize())
        widget.setIconSize(icon)
        widget.setFixedHeight(height if populated else 36)

    def activate(self, item):
        game_id = item.data(Qt.ItemDataRole.UserRole)
        if game_id is not None:
            self.open_game(game_id)

    def refresh(self):
        try:
            games = self.library.list()
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
            self.update_continue(None, {})
            self.readiness.clear()
            self.summary.setText(self.tr_text("Library unavailable", "Библиотека недоступна"))
            self.fill(self.recent, [], self.tr_text("Unavailable", "Недоступно"), {})
            self.fill(self.favorites, [], self.tr_text("Unavailable", "Недоступно"), {})
            self.status.setText(str(error))
            return
        steam_count = 0
        steam_warning = ""
        if self.steam_records is not None:
            try:
                steam_count = len(self.steam_records.list())
            except (OSError, ValueError, sqlite3.Error):
                steam_warning = self.tr_text("Steam references unavailable.", "Ссылки Steam недоступны.")
        mappings = {}
        if self.compatibility is not None:
            try:
                mappings = self.compatibility.mappings()
            except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                pass
        favorites = [game for game in games if game.favorite]
        recent = [game for game in filter_games(games, order="recent") if game.last_played]
        self.update_continue(recent[0] if recent else None, mappings)
        self.summary.setText(
            self.tr_text("Games: ", "Игр: ") + str(len(games) + steam_count)
            + self.tr_text(" · Local: ", " · Локальных: ") + str(len(games))
            + f" · Steam: {steam_count}\n"
            + self.tr_text("Local favorites: ", "Локальное избранное: ") + str(len(favorites))
        )
        self.fill(self.recent, recent[:5], self.tr_text("Play a game to see it here", "Запусти игру, чтобы она появилась здесь"),
                  mappings)
        self.fill(self.favorites, favorites[:5], self.tr_text("Add favorites in the library", "Добавь игры в избранное в библиотеке"),
                  mappings)
        preferred = self.preferred()
        proton = Path(preferred).name if preferred else self.tr_text("Not selected", "Не выбран")
        umu = self.tr_text("Found", "Найден") if shutil.which("umu-run") else self.tr_text("Missing", "Не найден")
        self.readiness.setText(self.tr_text("Default Proton: ", "Proton по умолчанию: ") + proton
                               + "\nUMU: " + umu)
        self.status.setText(steam_warning or self.tr_text(
            "Open a game card to review it in the library.",
            "Открой карточку игры, чтобы перейти к ней в библиотеке.",
        ))

"""Explicit, cancellable read-only Steam library discovery."""
import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gameunfold.library.steam import default_roots, is_service, scan_steam
from gameunfold.ui.launch import LaunchThread
from gameunfold.ui.page_layout import scrollable_layout


class SteamPage(QWidget):
    def __init__(self, records=None):
        super().__init__()
        self.ru = False
        self.records = records
        self.saved = ()
        self.saved_error = ""
        self.thread = None
        self.close_when_done = False
        self.report = None
        self.custom_root = None
        self.visible_games = ()
        self.phase = "idle"
        self.error = ""
        self.open_library = lambda: None
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.note = QLabel()
        self.root_label = QLabel()
        self.summary = QLabel()
        self.status = QLabel()
        for widget in (self.note, self.root_label, self.summary, self.status):
            widget.setTextFormat(Qt.TextFormat.PlainText)
            widget.setWordWrap(True)
        layout.addWidget(self.heading)
        layout.addWidget(self.note)
        row = QHBoxLayout()
        self.scan_button = QPushButton()
        self.scan_button.setProperty("primaryAction", True)
        self.root_button = QPushButton()
        self.reset_button = QPushButton()
        self.cancel_button = QPushButton()
        self.details_toggle = QPushButton()
        self.details_toggle.setCheckable(True)
        for widget in (self.scan_button, self.cancel_button, self.details_toggle):
            row.addWidget(widget)
        layout.addLayout(row)
        self.details_panel = QWidget()
        details = QVBoxLayout(self.details_panel)
        details.setContentsMargins(0, 0, 0, 0)
        folders = QHBoxLayout()
        folders.addWidget(self.root_button)
        folders.addWidget(self.reset_button)
        details.addLayout(folders)
        details.addWidget(self.root_label)
        self.show_services = QCheckBox()
        details.addWidget(self.show_services)
        layout.addWidget(self.details_panel)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        layout.addWidget(self.summary)
        self.empty_hint = QLabel()
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.empty_hint)
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setShowGrid(False)
        layout.addWidget(self.table, 1)
        self.selection_hint = QLabel()
        self.selection_hint.setWordWrap(True)
        self.selection_hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.selection_hint)
        self.import_button = QPushButton()
        self.import_button.setProperty("primaryAction", True)
        self.import_button.clicked.connect(self.import_selected)
        self.table.itemSelectionChanged.connect(self.controls)
        actions = QHBoxLayout()
        actions.addWidget(self.import_button)
        self.library_button = QPushButton()
        self.library_button.clicked.connect(lambda: self.open_library())
        actions.addWidget(self.library_button)
        layout.addLayout(actions)
        layout.addWidget(self.status)
        self.issues = QPlainTextEdit()
        self.issues.setReadOnly(True)
        self.issues.setMaximumHeight(130)
        self.warning_hint = QLabel()
        self.warning_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.warning_hint.setWordWrap(True)
        layout.addWidget(self.warning_hint)
        layout.addWidget(self.issues)
        self.details_toggle.toggled.connect(self.set_details_expanded)
        self.scan_button.clicked.connect(self.refresh)
        self.root_button.clicked.connect(self.choose_root)
        self.reset_button.clicked.connect(self.reset_root)
        self.cancel_button.clicked.connect(self.cancel)
        self.search.textChanged.connect(self.render)
        self.show_services.toggled.connect(self.render)
        self.set_language(False)

    def set_details_expanded(self, expanded):
        self.details_panel.setVisible(expanded)
        for column in (1, 2, 3):
            self.table.setColumnHidden(column, not expanded)
        self.issues.setVisible(expanded and bool(self.issues.toPlainText()))
        self.details_toggle.setText(self.tr_text(
            "Hide technical details" if expanded else "Technical details",
            "Скрыть технические сведения" if expanded else "Технические сведения",
        ))

    @property
    def busy(self):
        return self.thread is not None

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_language(self, ru):
        self.ru = ru
        self.heading.setText(self.tr_text("Steam library", "Библиотека Steam"))
        self.note.setText(self.tr_text(
            "Find your installed Steam games and add them without copying or reinstalling files.",
            "Найди установленные игры Steam и добавь их без копирования или переустановки.",
        ))
        self.import_button.setText(self.tr_text("Add selected to library", "Добавить выбранное в библиотеку"))
        self.scan_button.setText(self.tr_text("Find Steam games", "Найти игры Steam"))
        self.library_button.setText(self.tr_text("Open game library", "Открыть библиотеку игр"))
        self.root_button.setText(self.tr_text("Add library folder…", "Выбрать каталог…"))
        self.reset_button.setText(self.tr_text("Reset folder", "Сбросить каталог"))
        self.cancel_button.setText(self.tr_text("Cancel", "Отмена"))
        self.show_services.setText(self.tr_text("Show service apps", "Показывать служебные приложения"))
        self.search.setPlaceholderText(self.tr_text("Search title or AppID", "Поиск по названию или AppID"))
        self.issues.setPlaceholderText(self.tr_text("Scan warnings", "Предупреждения сканирования"))
        self.set_details_expanded(self.details_toggle.isChecked())
        self.table.setHorizontalHeaderLabels([
            self.tr_text("Title", "Название"), "AppID",
            self.tr_text("Installation", "Установка"), self.tr_text("Library", "Библиотека"),
            self.tr_text("Saved", "Добавлено"),
        ])
        self.load_saved()
        self.render()
        self.render_status()
        self.controls()

    def selected(self):
        row = self.table.currentRow()
        return self.visible_games[row] if 0 <= row < len(self.visible_games) else None

    def render(self):
        current = self.selected()
        query = self.search.text().strip().casefold()
        games = self.report.games if self.report else ()
        services = sum(is_service(game) for game in games)
        self.visible_games = tuple(
            game for game in games
            if (self.show_services.isChecked() or not is_service(game))
            and (query in game.name.casefold() or query in str(game.app_id))
        )
        saved_ids = {item.app_id for item in self.saved}
        self.table.blockSignals(True)
        self.table.clearContents()
        self.table.setRowCount(len(self.visible_games))
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        for row, game in enumerate(self.visible_games):
            saved = game.app_id in saved_ids
            for column, value in enumerate((game.name, game.app_id, game.directory, game.library,
                                            self.tr_text("Added", "Добавлена") if saved else self.tr_text("Not added", "Не добавлена"))):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                self.table.setItem(row, column, item)
            if game == current:
                self.table.setCurrentCell(row, 0)
                self.table.selectRow(row)
        self.table.blockSignals(False)
        libraries = len(self.report.libraries) if self.report else 0
        game_count = len(games) - services
        added = sum(game.app_id in saved_ids for game in games if not is_service(game))
        self.summary.setText(self.tr_text(
            f"Games found: {game_count} · Added: {added} · Shown: {len(self.visible_games)}",
            f"Найдено игр: {game_count} · Добавлено: {added} · Показано: {len(self.visible_games)}",
        ))
        if self.report is None:
            hint = self.tr_text("Find Steam games to get started.", "Нажми «Найти игры Steam», чтобы начать.")
        elif not games:
            hint = self.tr_text(
                "No applications found. Check your Steam folders in technical details.",
                "Приложения не найдены. Проверь каталоги Steam в технических сведениях.",
            )
        else:
            hint = self.tr_text("No matching games. Check search or filters.",
                                "Нет подходящих игр. Проверь поиск или фильтры.")
        self.empty_hint.setText(hint)
        self.empty_hint.setVisible(not self.visible_games)
        self.table.setVisible(bool(self.visible_games))
        self.root_label.setText(self.tr_text(
            f"Libraries: {libraries} · Service apps: {services}",
            f"Библиотек: {libraries} · Служебных приложений: {services}",
        ) + "\n" + self.tr_text("Additional folder: ", "Дополнительный каталог: ")
            + (str(self.custom_root) if self.custom_root else "—"))
        warnings = list(self.report.issues) if self.report else []
        if self.saved_error:
            warnings.append(self.saved_error)
        self.issues.setPlainText("\n".join(warnings))
        self.warning_hint.setText(self.tr_text(
            f"Warnings: {len(warnings)} · Open technical details to review.",
            f"Предупреждений: {len(warnings)} · Открой технические сведения.",
        ) if warnings else "")
        self.warning_hint.setVisible(bool(warnings))
        self.issues.setVisible(bool(warnings) and self.details_toggle.isChecked())
        self.controls()

    def render_status(self):
        messages = {
            "idle": ("Scan has not been started.", "Сканирование ещё не запускалось."),
            "scanning": ("Scanning…", "Сканирование…"),
            "cancelling": ("Cancelling…", "Отмена…"),
            "cancelled": ("Scan cancelled; previous results retained.",
                          "Сканирование отменено; прежние результаты сохранены."),
            "done": ("Scan complete.", "Сканирование завершено."),
            "partial": ("Partial results; review warnings.", "Частичные результаты; проверь предупреждения."),
            "error": ("Scan failed; previous results retained: ", "Ошибка; прежние результаты сохранены: "),
            "saved": ("Steam reference saved.", "Ссылка Steam сохранена."),
            "import_error": ("Import failed: ", "Ошибка импорта: "),
        }
        self.status.setText(self.tr_text(*messages[self.phase]) + self.error)

    def controls(self):
        idle = not self.busy and not self.close_when_done
        self.scan_button.setEnabled(idle)
        self.root_button.setEnabled(idle)
        self.reset_button.setEnabled(idle and self.custom_root is not None)
        self.cancel_button.setEnabled(self.busy and self.phase == "scanning")
        self.cancel_button.setVisible(self.busy)
        game = self.selected()
        added = game is not None and any(item.app_id == game.app_id for item in self.saved)
        self.import_button.setEnabled(idle and self.records is not None and not self.saved_error
                                      and game is not None and not added)
        self.import_button.setVisible(game is not None and not added)
        if game is None:
            hint = self.tr_text("Select a game to add it.", "Выбери игру для добавления.") if self.visible_games else ""
        elif added:
            hint = self.tr_text("Already in your game library.", "Игра уже в твоей библиотеке.")
        else:
            hint = self.tr_text("Add a reference without copying files.", "Добавить ссылку без копирования файлов.")
        self.selection_hint.setText(hint)
        self.selection_hint.setVisible(bool(hint))
        self.library_button.setEnabled(not self.close_when_done)

    def load_saved(self):
        if self.records is not None:
            try:
                self.saved = self.records.list()
                self.saved_error = ""
            except (OSError, ValueError, sqlite3.Error) as error:
                self.saved_error = str(error)

    def import_selected(self):
        if not self.import_button.isEnabled():
            return
        game = self.selected()
        report = self.report
        prompt = self.tr_text(
            "Save this Steam reference in GameUnfold? No files or prefixes will be copied.",
            "Сохранить ссылку Steam в GameUnfold? Файлы и префиксы не копируются.",
        ) + f"\n\n{game.name} (AppID {game.app_id})\n{game.directory}"
        if QMessageBox.question(
            self, "GameUnfold", prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        if (self.busy or self.close_when_done or self.report is not report
                or self.selected() != game or not self.import_button.isEnabled()):
            return
        try:
            self.records.add(game)
        except (OSError, ValueError, RuntimeError, TypeError, sqlite3.Error) as error:
            self.phase = "import_error"
            self.error = str(error)
        else:
            self.phase = "saved"
            self.error = ""
        self.load_saved()
        self.render()
        self.render_status()

    def choose_root(self):
        if self.busy or self.close_when_done:
            return
        path = QFileDialog.getExistingDirectory(self, self.root_button.text())
        if path and not self.busy and not self.close_when_done:
            root = Path(path)
            self.custom_root = root.parent if root.name == "steamapps" else root
            self.render()
            self.controls()

    def reset_root(self):
        if not self.busy and not self.close_when_done:
            self.custom_root = None
            self.render()
            self.controls()

    def refresh(self):
        if self.busy or self.close_when_done:
            return
        roots = (*default_roots(), self.custom_root) if self.custom_root else default_roots()
        self.phase = "scanning"
        self.error = ""
        self.render_status()

        def work(cancel, _started):
            try:
                result = scan_steam(roots, cancelled=cancel)
            except InterruptedError:
                return None
            return None if cancel() else result

        self.thread = LaunchThread(work, self)
        self.thread.result.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished)
        self.controls()
        self.thread.start()

    def accept(self, report):
        if report is None or self.phase == "cancelling":
            self.phase = "cancelled"
        else:
            self.report = report
            self.load_saved()
            self.phase = "partial" if report.limited or report.issues else "done"
            self.render()
        self.render_status()

    def fail(self, error):
        self.phase = "error"
        self.error = error
        self.render_status()

    def cancel(self):
        if self.thread is not None:
            self.phase = "cancelling"
            self.thread.requestInterruption()
            self.render_status()
            self.controls()

    def finished(self):
        self.thread.deleteLater()
        self.thread = None
        if self.phase == "cancelling":
            self.phase = "cancelled"
            self.render_status()
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)

"""Manage a game's persistent prefix without deleting game data."""
import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gameunfold.runners.dependencies import Review, game_review, recorded_verbs
from gameunfold.runners.launch import WINETRICKS_VERBS
from gameunfold.runners.prefix import Prefix
from gameunfold.runners.proton import managed_root
from gameunfold.runners.releases import managed_lock
from gameunfold.storage.paths import Paths
from gameunfold.storage.save_backups import BackupHistory, SaveBackups
from gameunfold.storage.save_locations import (
    AutoPolicy,
    Discovery,
    SaveLocations,
    discover,
    validate_location,
)
from gameunfold.storage.save_restore import RestorePlan, preview, restore
from gameunfold.storage.save_retention import ArchivePlan, archive, review
from gameunfold.ui.launch import LaunchThread
from gameunfold.ui.page_layout import scrollable_layout
from gameunfold.ui.save_history import SaveHistoryDialog


class PrefixPage(QWidget):
    def __init__(self, library, settings, play):
        super().__init__()
        self.library = library
        self.settings = settings
        self.play = play
        self.root = Paths.discover().data / "prefixes/games"
        self.save_locations = SaveLocations(
            library.path.with_suffix(".save-locations.sqlite3"), Paths.discover().data / "save-backups",
        )
        self.pending_saves = None
        self.pending_history = None
        self.pending_restore = None
        self.pending_archive = None
        self.save_backups = SaveBackups(self.save_locations.backup_root)
        self.launch_busy = lambda: False
        self.games = []
        self.thread = None
        self.pending_review = None
        self.close_when_done = False
        self.ru = False
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.list = QListWidget()
        self.empty_hint = QLabel()
        self.empty_hint.setWordWrap(True)
        self.environment_summary = QLabel()
        self.environment_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.environment_summary.setWordWrap(True)
        self.saves_heading = QLabel()
        self.saves_heading.setObjectName("sectionHeading")
        self.details_toggle = QPushButton()
        self.details_toggle.setCheckable(True)
        self.details_panel = QWidget()
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.refresh_button = QPushButton()
        self.location = QPushButton()
        self.open_button = QPushButton()
        self.size_button = QPushButton()
        self.backup_button = QPushButton()
        self.restore_button = QPushButton()
        self.extra_button = QPushButton()
        self.winetricks_button = QPushButton()
        self.dependencies_button = QPushButton()
        self.saves_button = QPushButton()
        self.save_backup_button = QPushButton()
        self.cancel_save_button = QPushButton()
        self.save_backup_button.setProperty("primaryAction", True)
        layout.addWidget(self.heading)
        layout.addWidget(self.note)
        row = QHBoxLayout()
        row.addWidget(self.refresh_button)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(self.empty_hint)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.environment_summary)
        layout.addWidget(self.saves_heading)
        row = QHBoxLayout()
        row.addWidget(self.saves_button)
        row.addWidget(self.save_backup_button)
        row.addWidget(self.cancel_save_button)
        layout.addLayout(row)
        layout.addWidget(self.details_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        details = QVBoxLayout(self.details_panel)
        details.setContentsMargins(0, 0, 0, 0)
        details.addWidget(self.info)
        for buttons in (
            (self.location, self.open_button, self.size_button),
            (self.backup_button, self.restore_button),
            (self.extra_button, self.winetricks_button),
        ):
            row = QHBoxLayout()
            for button in buttons:
                row.addWidget(button)
            details.addLayout(row)
        details.addWidget(self.dependencies_button)
        layout.addWidget(self.details_panel)
        layout.addWidget(self.status)
        self.list.currentRowChanged.connect(self.controls)
        self.refresh_button.clicked.connect(self.refresh)
        self.location.clicked.connect(self.choose_location)
        self.open_button.clicked.connect(self.open_prefix)
        self.size_button.clicked.connect(self.measure)
        self.backup_button.clicked.connect(self.backup)
        self.restore_button.clicked.connect(self.restore)
        self.extra_button.clicked.connect(self.extra_exe)
        self.winetricks_button.clicked.connect(self.winetricks)
        self.dependencies_button.clicked.connect(self.review_dependencies)
        self.saves_button.clicked.connect(self.configure_saves)
        self.save_backup_button.clicked.connect(self.manage_save_backups)
        self.cancel_save_button.clicked.connect(self.cancel_save_operation)
        self.save_operation = False
        self.details_toggle.toggled.connect(self.set_details_expanded)
        self.set_details_expanded(False)
        self.set_language(False)

    def set_details_expanded(self, expanded):
        self.details_panel.setVisible(expanded)
        self.details_toggle.setText(self.tr_text(
            "Hide environment tools" if expanded else "Environment tools and backups",
            "Скрыть инструменты окружения" if expanded else "Инструменты окружения и его копии",
        ))

    @property
    def busy(self):
        return self.thread is not None

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_language(self, ru):
        self.ru = ru
        for widget, en, russian in (
            (self.heading, "Game environments (Wine)", "Игровые окружения (Wine)"),
            (self.saves_heading, "Game saves", "Сохранения игр"),
            (self.empty_hint, "No local games yet. Add a game to the library first.",
             "Локальных игр пока нет. Сначала добавь игру в библиотеку."),
            (self.refresh_button, "Refresh", "Обновить"),
            (self.location, "Storage before first launch", "Каталог до первого запуска"),
            (self.open_button, "Open prefix", "Открыть префикс"),
            (self.size_button, "Size", "Размер"),
            (self.backup_button, "Back up environment", "Создать копию окружения"),
            (self.restore_button, "Restore environment", "Восстановить окружение"),
            (self.extra_button, "Run additional EXE", "Запустить другой EXE"),
            (self.winetricks_button, "Winetricks", "Winetricks"),
            (self.dependencies_button, "Review game dependencies…", "Проверить зависимости игры…"),
            (self.saves_button, "Save locations…", "Каталоги сохранений…"),
            (self.save_backup_button, "Save backups…", "Копии сохранений…"),
            (self.cancel_save_button, "Cancel save operation", "Отменить операцию"),
        ):
            widget.setText(self.tr_text(en, russian))
        self.note.setText(self.tr_text(
            "Close games before managing prefixes. Backups preserve links, not external files.",
            "Закрой игры перед управлением префиксами. Копии сохраняют ссылки, не внешние файлы.",
        ))
        self.set_details_expanded(self.details_toggle.isChecked())
        self.controls()

    def selected(self):
        index = self.list.currentRow()
        return self.games[index] if 0 <= index < len(self.games) else None

    def manager(self, game):
        root = Path(game.prefix_root) if game.prefix_root else self.root
        if game.prefix_root and not root.is_dir():
            raise ValueError("Selected prefix storage is unavailable")
        return Prefix(root, game.prefix_key)

    def controls(self):
        idle = not self.busy and not self.close_when_done
        self.refresh_button.setEnabled(idle)
        game = self.selected()
        exists = False
        initialized = False
        has_backups = False
        self.info.clear()
        summary = ""
        if game:
            try:
                manager = self.manager(game)
                manager.check()
                exists = manager.directory.exists()
                initialized = manager.path.is_dir()
                has_backups = bool(manager.snapshots())
                last = manager.last_runner() or "-"
                self.info.setText(
                    f"{manager.path}\n"
                    + self.tr_text("Last Proton: ", "Последний Proton: ") + last
                )
                if initialized:
                    state = self.tr_text("Environment initialized", "Окружение создано")
                elif exists:
                    state = self.tr_text("Environment not initialized", "Окружение не инициализировано")
                else:
                    state = self.tr_text("Created on first launch", "Будет создано при первом запуске")
                copies = self.tr_text("Environment backups available", "Есть копии окружения") if has_backups else (
                    self.tr_text("No environment backups", "Нет копий окружения")
                )
                summary = f"{game.title}\n{state} · {copies}"
            except (OSError, ValueError, RuntimeError) as error:
                self.info.setText(str(error))
                summary = game.title + "\n" + self.tr_text("Environment unavailable: ", "Окружение недоступно: ") + str(error)
                exists = True
        self.location.setEnabled(idle and game is not None and not exists)
        for button in (self.open_button, self.size_button, self.backup_button, self.extra_button):
            button.setEnabled(idle and initialized)
        self.restore_button.setEnabled(idle and has_backups)
        self.winetricks_button.setEnabled(idle and initialized)
        self.dependencies_button.setEnabled(idle and initialized and bool(game and game.last_log))
        self.saves_button.setEnabled(idle and game is not None and not self.launch_busy())
        self.save_backup_button.setEnabled(idle and game is not None and not self.launch_busy())
        self.cancel_save_button.setEnabled(self.busy and self.save_operation)
        self.cancel_save_button.setVisible(self.busy and self.save_operation)
        self.list.setEnabled(idle)
        self.list.setVisible(bool(self.games))
        self.empty_hint.setVisible(not self.games)
        self.environment_summary.setText(summary)
        self.environment_summary.setVisible(game is not None)
        self.saves_heading.setVisible(game is not None)
        for button in (self.saves_button, self.save_backup_button):
            button.setVisible(game is not None)

    def refresh(self):
        if self.busy or self.close_when_done:
            return
        prior = self.selected()
        try:
            self.games = self.library.list()
        except (OSError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))
            return
        self.list.clear()
        for game in self.games:
            self.list.addItem(game.title)
        if self.games:
            self.list.setCurrentRow(next(
                (i for i, g in enumerate(self.games) if prior and g.id == prior.id), 0
            ))
        self.controls()

    def start(self, operation, *, cancellable=False, needs_prefix=True, expected_game=None):
        if self.busy or self.close_when_done or (cancellable and self.launch_busy()):
            return
        game = self.selected()
        if game is None or (expected_game is not None and game != expected_game):
            return

        def work(_cancel, _started):
            with managed_lock(managed_root()):
                try:
                    current = next((g for g in self.library.list() if g.id == game.id), None)
                    if current != game:
                        raise ValueError("Game record changed")
                    manager = self.manager(current) if needs_prefix else None
                    return operation(current, manager, _cancel) if cancellable else operation(current, manager)
                except sqlite3.Error as error:
                    raise RuntimeError(str(error)) from error

        self.pending_review = None
        self.pending_saves = None
        self.pending_history = None
        self.pending_restore = None
        self.pending_archive = None
        self.save_operation = cancellable
        self.thread = LaunchThread(work, self)
        self.thread.result.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished)
        self.status.setText(self.tr_text("Working…", "Выполняется…"))
        self.controls()
        self.thread.start()

    def cancel_save_operation(self):
        if self.thread is not None and self.save_operation:
            self.thread.requestInterruption()

    def manage_save_backups(self):
        game = self.selected()
        if game is None or self.busy or self.launch_busy() or self.close_when_done:
            return
        title = self.save_backup_button.text()
        try:
            paths = self.save_locations.get(game.prefix_key)
            actions = [
                self.tr_text("Create backup of one directory", "Создать копию одного каталога"),
                self.tr_text("History and integrity check", "История и проверка целостности"),
                self.tr_text("Automatic backup settings", "Автоматическое резервирование"),
                self.tr_text("Retention target", "Лимит активных автокопий"),
                self.tr_text("Review excess automatic copies", "Проверить лишние автокопии"),
            ]
            choice, ok = QInputDialog.getItem(self, title, title, actions, 0, False)
            if not ok:
                return
            if choice == actions[3]:
                current = self.save_locations.retention(game.prefix_key)
                keep, ok = QInputDialog.getInt(
                    self, title, self.tr_text(
                        "Active automatic copies per directory (0 = unlimited). Archive only after review.",
                        "Активных автокопий на каталог (0 = без лимита). Архивация только после проверки.",
                    ), current, 0, 50,
                )
                if ok and not self.busy and not self.launch_busy() and not self.close_when_done:
                    with managed_lock(managed_root()):
                        self.save_locations.set_retention(self.library, game, current, keep)
                return
            if choice == actions[4]:
                self.start(
                    lambda current, _manager, cancel: (current, review(
                        self.save_backups, current.prefix_key,
                        self.save_locations.retention(current.prefix_key), cancel,
                    )), cancellable=True, needs_prefix=False, expected_game=game,
                )
                return
            if choice == actions[2]:
                self.configure_automatic(game)
                return
            if choice == actions[1]:
                self.start(
                    lambda current, _manager, cancel: (
                        current, self.save_backups.history(current.prefix_key, cancel),
                    ), cancellable=True, needs_prefix=False, expected_game=game,
                )
                return
            if choice != actions[0] or not paths:
                if not paths:
                    self.status.setText(self.tr_text(
                        "Configure a save directory first.", "Сначала настрой каталог сохранений.",
                    ))
                return
            source, ok = QInputDialog.getItem(
                self, title, self.tr_text("Directory", "Каталог"), list(map(str, paths)), 0, False,
            )
            if not ok or Path(source) not in paths:
                return
            box = QMessageBox(self)
            box.setWindowTitle(title)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(f"{game.title}\n{source}\n\n" + self.tr_text(
                "Create a backup? Confirm that the game and other programs writing saves are stopped.",
                "Создать копию? Подтверди, что игра и другие программы записи сохранений остановлены.",
            ))
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.setDefaultButton(QMessageBox.StandardButton.No)
            if box.exec() != QMessageBox.StandardButton.Yes:
                return

            def create(current, _manager, cancel):
                if self.save_locations.get(current.prefix_key) != paths:
                    raise ValueError("Save locations changed; review again")
                path = validate_location(source, self.save_backups.root)
                saved = self.save_backups.create(current.prefix_key, path, cancel)
                return str(saved)

            self.start(create, cancellable=True, needs_prefix=False, expected_game=game)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def present_save_archive(self, game, plan):
        if self.busy or self.launch_busy() or self.close_when_done or self.selected() != game:
            return
        if not plan.rows:
            self.status.setText(self.tr_text(
                "No excess verified automatic copies in reviewed history.",
                "В проверенной истории нет лишних подтверждённых автокопий.",
            ))
            return
        box = QMessageBox(self)
        box.setWindowTitle(self.save_backup_button.text())
        box.setTextFormat(Qt.TextFormat.PlainText)
        prompt = self.tr_text(
            "Archive these automatic copies? Files remain on disk and restorable. No space is freed.",
            "Архивировать эти автокопии? Файлы останутся на диске и доступны для восстановления. Место не освобождается.",
        )
        if plan.limited:
            prompt += "\n" + self.tr_text("Review limited to latest 100 copies.", "Проверены последние 100 копий.")
        box.setText(prompt + "\n\n" + "\n".join(
            f"{name} | {source}" for name, source, _fingerprint in plan.rows
        ))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        ru = self.ru

        def apply(current, _manager, cancel):
            count = archive(self.save_backups, plan, self.save_locations.retention(current.prefix_key), cancel)
            return ("Архивировано: " if ru else "Archived: ") + str(count)

        self.start(apply, cancellable=True, needs_prefix=False, expected_game=game)

    def configure_automatic(self, game):
        if self.busy or self.launch_busy() or self.close_when_done or self.selected() != game:
            return
        current = self.save_locations.policy(game.prefix_key)
        choices = [
            self.tr_text("Disabled", "Выключено"),
            self.tr_text("Before launch", "Перед запуском"),
            self.tr_text("After normal exit", "После нормального завершения"),
            self.tr_text("Before and after", "До и после запуска"),
        ]
        index = int(current.before) + 2 * int(current.after)
        choice, ok = QInputDialog.getItem(
            self, self.save_backup_button.text(), self.tr_text(
                "Automatic copies of configured directories. No automatic deletion. "
                "Before-launch errors block launch. Other save writers must be stopped.",
                "Автокопии настроенных каталогов. Без автоудаления. "
                "Ошибка до запуска блокирует запуск. Другие программы записи должны быть остановлены.",
            ), choices, index, False,
        )
        if not ok or choice not in choices or self.busy or self.launch_busy() or self.close_when_done:
            return
        index = choices.index(choice)
        with managed_lock(managed_root()):
            self.save_locations.set_policy(
                self.library, game, current, AutoPolicy(bool(index & 1), bool(index & 2)),
            )
        self.status.setText(self.tr_text("Automatic backup settings saved.", "Настройки автокопий сохранены."))

    def present_save_history(self, game, history):
        if self.busy or self.launch_busy() or self.close_when_done or self.selected() != game:
            return
        dialog = SaveHistoryDialog(self, history, self.ru)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = dialog.selected()
        if selected is None:
            return
        if dialog.operation == "restore":
            def review(current, _manager, cancel):
                paths = self.save_locations.get(current.prefix_key)
                return current, preview(self.save_backups, current.prefix_key, selected.name, paths, cancel)

            self.start(review, cancellable=True, needs_prefix=False, expected_game=game)
            return
        ru = self.ru

        def verify(current, _manager, cancel):
            self.save_backups.verify(current.prefix_key, selected.name, cancel)
            return ("Целостность SHA-256 подтверждена: " if ru else "SHA-256 verified: ") + selected.name

        self.start(verify, cancellable=True, needs_prefix=False, expected_game=game)

    def present_save_restore(self, game, plan):
        if self.busy or self.launch_busy() or self.close_when_done or self.selected() != game:
            return
        box = QMessageBox(self)
        box.setWindowTitle(self.save_backup_button.text())
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"{game.title}\n{plan.source}\n{plan.name}\n"
                    f"{plan.files} files / {plan.size} bytes\n\n" + self.tr_text(
            "Replace the entire configured directory with this snapshot? Close all writers first. "
            "Current saves will be backed up and the original directory retained beside the restored one. "
            "No merge; files added after the snapshot will be absent from the restored directory.",
            "Заменить весь настроенный каталог этой копией? Закрой все программы записи. "
            "Текущие сохранения будут скопированы, а исходный каталог останется рядом с восстановленным. "
            "Без слияния: более новые файлы не будут присутствовать в восстановленном каталоге.",
        ))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        ru = self.ru

        def apply(current, _manager, cancel):
            paths = self.save_locations.get(current.prefix_key)
            result = restore(self.save_backups, plan, paths, cancel)
            return (
                ("Восстановлено: " if ru else "Restored: ") + str(result.source)
                + "\n" + ("Оригинал: " if ru else "Original: ") + str(result.previous)
                + "\n" + ("Страховочная копия: " if ru else "Safety backup: ") + str(result.safety_backup)
            )

        self.start(apply, cancellable=True, needs_prefix=False, expected_game=game)

    def configure_saves(self):
        game = self.selected()
        if game is None or self.busy or self.launch_busy() or self.close_when_done:
            return
        title = self.saves_button.text()
        try:
            expected = self.save_locations.get(game.prefix_key)
            actions = [
                self.tr_text("Find candidates in prefix", "Найти кандидатов в префиксе"),
                self.tr_text("Add directory manually", "Добавить каталог вручную"),
                self.tr_text("Remove location from list", "Убрать каталог из списка"),
            ]
            prompt = self.tr_text(
                "Configured save locations:",
                "Настроенные каталоги сохранений:",
            ) + "\n" + ("\n".join(map(str, expected)) or "—")
            choice, ok = QInputDialog.getItem(self, title, prompt, actions, 0, False)
            if not ok:
                return
            if choice == actions[0]:
                def inspect(current, manager, cancel):
                    manager.check()
                    return current, discover(manager.path, cancel)
                self.start(inspect, cancellable=True)
                return
            if choice == actions[1]:
                folder = QFileDialog.getExistingDirectory(self, title)
                if folder:
                    self.confirm_save_location(game, expected, Path(folder))
            elif choice == actions[2] and expected:
                label, ok = QInputDialog.getItem(
                    self, title, self.tr_text("Remove only from list", "Удалить только из списка"),
                    [str(path) for path in expected], 0, False,
                )
                if ok and Path(label) in expected:
                    self.store_save_locations(game, expected, tuple(p for p in expected if p != Path(label)))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def store_save_locations(self, game, expected, paths):
        if self.busy or self.launch_busy() or self.close_when_done:
            return
        with managed_lock(managed_root()):
            self.save_locations.save(self.library, game, expected, paths)
        self.status.setText(self.tr_text("Save locations updated.", "Каталоги сохранений обновлены."))

    def confirm_save_location(self, game, expected, path):
        box = QMessageBox(self)
        box.setWindowTitle(self.saves_button.text())
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"{game.title}\n{path}\n\n" + self.tr_text(
            "Add this specific directory? Check that it contains only relevant saves.",
            "Добавить этот каталог? Убедись, что он содержит нужные сохранения.",
        ))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.store_save_locations(game, expected, (*expected, path))

    def present_save_candidates(self, game, result):
        if self.busy or self.launch_busy() or self.close_when_done:
            return
        try:
            expected = self.save_locations.get(game.prefix_key)
            candidates = [str(path) for path in result.paths if path not in expected]
            prompt = self.tr_text(
                "Heuristic candidates, not proven save locations. Select one to review.",
                "Возможные каталоги, не подтверждённые сохранения. Выбери один для проверки.",
            )
            if result.limited:
                prompt += "\n" + self.tr_text("Scan incomplete.", "Поиск ограничен.")
            if not candidates:
                self.status.setText(prompt + "\n" + self.tr_text(
                    "No new candidates; add manually.", "Нет новых кандидатов; добавь вручную.",
                ))
                return
            choice, ok = QInputDialog.getItem(
                self, self.saves_button.text(), prompt, candidates, 0, False,
            )
            if ok and choice in candidates:
                self.confirm_save_location(game, expected, Path(choice))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.fail(str(error))

    def choose_location(self):
        selected = self.selected()
        if selected is None or self.busy or self.close_when_done:
            return
        folder = QFileDialog.getExistingDirectory(self, self.heading.text())
        if not folder:
            return

        def change(game, manager):
            manager.check()
            if manager.directory.exists():
                raise ValueError("Existing prefix cannot be relocated in this release")
            destination = Path(folder).resolve(strict=True) / "gameunfold-prefixes"
            destination.mkdir(exist_ok=True, mode=0o700)
            if destination.is_symlink():
                raise ValueError("Invalid prefix storage")
            if Prefix(destination, game.prefix_key).directory.exists():
                raise ValueError("Destination prefix already exists")
            self.library.set_prefix_root(game.id, destination)
            return str(destination)

        self.start(change, expected_game=selected)

    def open_prefix(self):
        game = self.selected()
        if game:
            try:
                manager = self.manager(game)
                manager.check()
                if manager.path.is_dir():
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(manager.path)))
            except (OSError, ValueError, RuntimeError) as error:
                self.fail(str(error))

    def measure(self):
        ru = self.ru

        def format_size(value):
            if value >= 1024**3:
                return f"{value / 1024**3:.2f} " + ("ГиБ" if ru else "GiB")
            return f"{value / 1024**2:.2f} " + ("МиБ" if ru else "MiB")

        def measure(game, manager):
            usage = manager.usage()
            active, backups = usage.active, usage.backups
            total = active.allocated + backups.allocated
            if ru:
                return (
                    f"{game.title}\n"
                    f"Префикс: {format_size(active.logical)} (размер файлов), "
                    f"{format_size(active.allocated)} (на диске)\n"
                    f"Резервные копии ({usage.backup_count}): "
                    f"{format_size(backups.logical)} (размер файлов), "
                    f"{format_size(backups.allocated)} (на диске)\n"
                    f"Всего на диске: {format_size(total)}\n"
                    "Без внешних ссылок; общие блоки CoW могут учитываться повторно."
                )
            return (
                f"{game.title}\n"
                f"Prefix: {format_size(active.logical)} (file size), "
                f"{format_size(active.allocated)} (on disk)\n"
                f"Backups ({usage.backup_count}): {format_size(backups.logical)} (file size), "
                f"{format_size(backups.allocated)} (on disk)\n"
                f"Total on disk: {format_size(total)}\n"
                "External links excluded; shared CoW blocks may be counted more than once."
            )

        self.start(measure)

    def backup(self):
        self.start(lambda _game, manager: str(manager.backup()))

    def restore(self):
        game = self.selected()
        if not game:
            return
        try:
            snapshots = self.manager(game).snapshots()
        except (OSError, ValueError, RuntimeError) as error:
            self.fail(str(error))
            return
        if not snapshots:
            return
        choice, ok = QInputDialog.getItem(
            self, self.heading.text(), self.tr_text("Backup", "Резервная копия"),
            [p.name for p in snapshots], 0, False,
        )
        if not ok:
            return
        if QMessageBox.question(
            self, self.heading.text(),
            self.tr_text("Restore this backup? Current state will also be retained.",
                         "Восстановить копию? Текущее состояние тоже будет сохранено."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return

        def restore(_game, manager):
            manager.restore(manager.backups / choice)
            return choice

        self.start(restore, expected_game=game)

    def extra_exe(self):
        game = self.selected()
        if game is None:
            return
        runner = game.runner or str(self.settings.value("proton/default", ""))
        if not runner:
            self.fail(self.tr_text("Select Proton first", "Сначала выбери Proton"))
            return
        path, _ = QFileDialog.getOpenFileName(self, self.heading.text(), "", "Windows (*.exe *.EXE)")
        if path and self.selected() == game and not self.busy and not self.close_when_done:
            self.play(game, runner, path)

    def review_dependencies(self):
        def inspect(game, manager):
            manager.check()
            if not manager.path.is_dir():
                raise ValueError("No initialized prefix")
            return game, game_review(game, manager.path, Paths.discover().state / "logs")

        self.start(inspect)

    def present_review(self, game, result):
        if self.selected() != game or self.busy or self.close_when_done:
            return
        title = self.dependencies_button.text()
        lines = [game.title, self.tr_text(
            "Possible dependencies, not proven causes. Review each component separately.",
            "Возможные зависимости, не доказанные причины. Проверяй компоненты по одному.",
        )]
        for item in result.proposals:
            label = self.tr_text("recorded in history", "есть в истории") if item.recorded else (
                self.tr_text("not recorded", "нет записи в истории")
            )
            lines.append(f"{item.verb}: {', '.join(item.evidence)} | {label}")
        if result.unresolved:
            lines.append(self.tr_text("Unresolved DLLs: ", "Неопределённые DLL: ")
                         + ", ".join(result.unresolved))
        if result.dotnet:
            lines.append(self.tr_text(
                "Identify the exact .NET runtime; Mono, Framework and modern .NET differ.",
                "Уточни версию .NET: Mono, Framework и современный .NET различаются.",
            ))
        if result.blockers:
            lines.append(self.tr_text("Resolve other errors first: ", "Сначала устрани ошибки: ")
                         + ", ".join(result.blockers))
        if result.limited:
            lines.append(self.tr_text("Evidence is incomplete.", "Данные неполные."))
        lines.append(self.tr_text(
            "History is not proof of installation. A backup is required; no automatic retry.",
            "История не доказывает установку. Нужна копия; автоматического перезапуска нет.",
        ))
        choices = [item.verb for item in result.proposals if not item.recorded]
        if result.blockers or result.limited or result.outcome != "failure" or not choices:
            QMessageBox.information(self, title, "\n".join(lines))
            return
        choice, ok = QInputDialog.getItem(
            self, title, "\n".join(lines), choices, 0, False,
        )
        if ok and choice in choices and self.selected() == game:
            self.launch_component(game, choice)

    def launch_component(self, game, verb):
        if self.busy or self.close_when_done or self.selected() != game:
            return
        runner = game.runner or str(self.settings.value("proton/default", ""))
        try:
            manager = self.manager(game)
            manager.check()
            if not runner or not manager.path.is_dir():
                raise ValueError("Select Proton and initialize the prefix first")
            if manager.last_runner() != str(Path(runner).resolve(strict=True)):
                raise ValueError("Launch with the selected Proton before installing dependencies")
        except (OSError, ValueError, RuntimeError) as error:
            self.fail(str(error))
            return
        self.play(game, runner, None, (verb,))

    def winetricks(self):
        game = self.selected()
        if not game or not game.executable:
            return
        try:
            history, limited = recorded_verbs(self.manager(game).path)
        except (OSError, ValueError, RuntimeError) as error:
            self.fail(str(error))
            return
        verbs = sorted(WINETRICKS_VERBS)
        labels = [
            v + (" — " + self.tr_text("recorded", "есть в истории") if v in history else "")
            for v in verbs
        ]
        prompt = self.tr_text(
            "Select a component required by the game. .NET Framework 4.8 is not modern .NET.",
            "Выбери нужный игре компонент. .NET Framework 4.8 — не современный .NET.",
        )
        if limited:
            prompt += "\n" + self.tr_text("History incomplete.", "История неполная.")
        label, ok = QInputDialog.getItem(
            self, self.heading.text(), prompt, labels, 0, False,
        )
        if ok and label in labels:
            self.launch_component(game, verbs[labels.index(label)])

    def accept(self, result):
        if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], Review):
            self.pending_review = result
        elif isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], ArchivePlan):
            self.pending_archive = result
        elif isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], RestorePlan):
            self.pending_restore = result
        elif isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], BackupHistory):
            self.pending_history = result
        elif isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], Discovery):
            self.pending_saves = result
        else:
            self.status.setText(str(result))

    def fail(self, error):
        self.status.setText(self.tr_text("Error: ", "Ошибка: ") + error)

    def finished(self):
        self.thread.deleteLater()
        self.thread = None
        review_result = self.pending_review
        save_result = self.pending_saves
        history_result = self.pending_history
        restore_result = self.pending_restore
        archive_result = self.pending_archive
        self.pending_archive = None
        self.pending_restore = None
        self.pending_history = None
        self.save_operation = False
        self.pending_review = None
        self.pending_saves = None
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
        else:
            self.refresh()
            if review_result is not None:
                self.present_review(*review_result)
            if save_result is not None:
                self.present_save_candidates(*save_result)
            if history_result is not None:
                self.present_save_history(*history_result)
            if restore_result is not None:
                self.present_save_restore(*restore_result)
            if archive_result is not None:
                self.present_save_archive(*archive_result)

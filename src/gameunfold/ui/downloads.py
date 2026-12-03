"""Downloads page; libtorrent is optional and only loaded on demand."""
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gameunfold.downloads.engine import Engine
from gameunfold.storage.paths import Paths
from gameunfold.ui.page_layout import scrollable_layout
from gameunfold.ui.progress import ProgressDisplay
from gameunfold.ui.theme import set_theme_role


def format_bytes(value):
    for unit, scale in (("GiB", 1024**3), ("MiB", 1024**2), ("KiB", 1024)):
        if value >= scale:
            return f"{value / scale:.1f} {unit}"
    return f"{value} B"


class DownloadsPage(QWidget):
    def __init__(self, root=None):
        super().__init__()
        self.root = root or Paths.discover().state / "downloads"
        self.engine = None
        self.ru = False
        self.keys = []
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.closed = False
        self.maintenance = False
        self.analysis_callback = None
        self.analyzed = set()
        self.ready_keys = set()
        self.rows = []
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setProperty("themeRole", "tertiary")
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.more = QPushButton()
        self.more.setCheckable(True)
        self.advanced = QWidget()
        self.table = QTableWidget(0, 8)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(100)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.setWordWrap(False)
        header.setStretchLastSection(False)
        for col, width in enumerate((230, 100, 120, 130, 90, 90, 85, 140)):
            self.table.setColumnWidth(col, width)
        self.table.setColumnWidth(2, 170)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.context_menu)
        self.enable = QPushButton()
        self.magnet = QPushButton()
        self.auto_start = QCheckBox()
        self.auto_start.setChecked(True)
        self.torrent = QPushButton()
        self.resume = QPushButton()
        self.pause = QPushButton()
        self.recheck = QPushButton()
        self.remove = QPushButton()
        self.open_folder = QPushButton()
        self.files_button = QPushButton()
        self.priority_button = QPushButton()
        self.limits_button = QPushButton()
        self.analysis_button = QPushButton()
        self.verify_button = QPushButton()
        self.verify_button.clicked.connect(self.recheck.click)
        self.selection_hint = QLabel()
        self.selection_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.selection_hint.setWordWrap(True)
        self.page_scroll, layout = scrollable_layout(self)
        layout.addWidget(self.heading)
        layout.addWidget(self.note)
        row = QHBoxLayout()
        for button in (self.torrent, self.magnet, self.enable):
            row.addWidget(button)
        layout.addLayout(row)
        layout.addWidget(self.auto_start)
        layout.addWidget(self.summary)
        layout.addWidget(self.empty)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.selection_hint)
        row = QHBoxLayout()
        for button in (self.resume, self.pause, self.verify_button, self.analysis_button,
                       self.open_folder, self.more):
            row.addWidget(button)
        layout.addLayout(row)
        advanced_layout = QHBoxLayout(self.advanced)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        for button in (self.recheck, self.files_button, self.priority_button,
                       self.limits_button, self.remove):
            advanced_layout.addWidget(button)
        layout.addWidget(self.advanced)
        self.advanced.hide()
        self.more.toggled.connect(self.set_details_expanded)
        self.set_details_expanded(False)
        layout.addWidget(self.status)
        self.enable.clicked.connect(self.connect_engine)
        self.torrent.clicked.connect(lambda: self.add("torrent"))
        self.magnet.clicked.connect(lambda: self.add("magnet"))
        self.resume.clicked.connect(lambda: self.action("resume"))
        self.pause.clicked.connect(lambda: self.action("pause"))
        self.recheck.clicked.connect(lambda: self.action("recheck"))
        self.remove.clicked.connect(self.remove_record)
        self.open_folder.clicked.connect(self.folder)
        self.files_button.clicked.connect(self.choose_files)
        self.priority_button.clicked.connect(self.choose_priority)
        self.limits_button.clicked.connect(self.choose_limits)
        self.analysis_button.clicked.connect(self.analyze_selected)
        self.table.itemSelectionChanged.connect(self.controls)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self.set_language(False)

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_details_expanded(self, expanded):
        self.advanced.setVisible(expanded)
        for column in (5, 6):
            self.table.setColumnHidden(column, not expanded)
        self.more.setText(self.tr_text(
            "Hide details and tools" if expanded else "Details and tools",
            "Скрыть сведения и инструменты" if expanded else "Сведения и инструменты",
        ))

    def set_language(self, ru):
        self.ru = ru
        for widget, en, russian in (
            (self.heading, "BitTorrent downloads", "Торрент-загрузки"),
            (self.enable, "Connect torrent engine", "Подключить торрент-движок"),
            (self.torrent, "Add .torrent", "Добавить .torrent"),
            (self.magnet, "Add magnet", "Добавить magnet"),
            (self.auto_start, "Start downloading after adding", "Начать загрузку сразу после добавления"),
            (self.resume, "Resume", "Возобновить"),
            (self.pause, "Pause", "Пауза"),
            (self.recheck, "Recheck", "Проверить файлы"),
            (self.remove, "Remove record", "Удалить запись"),
            (self.open_folder, "Open folder", "Открыть папку"),
            (self.files_button, "Files", "Файлы"),
            (self.priority_button, "Priority", "Приоритет"),
            (self.limits_button, "Limits", "Ограничения"),
            (self.analysis_button, "Review downloaded content", "Перейти к установке"),
            (self.verify_button, "Verify downloaded files", "Проверить скачанные файлы"),
        ):
            widget.setText(self.tr_text(en, russian))
        self.note.setText(self.tr_text(
            "Use only authorized content. BitTorrent can upload pieces during downloads. "
            "Existing tasks remain paused after restart. Completed downloads are paused.",
            "Загружай только разрешённые материалы. BitTorrent может отдавать части при загрузке. "
            "После перезапуска существующие задачи остаются на паузе. "
            "Завершённые загрузки приостанавливаются.",
        ))
        columns = (
            ("Name", "Название"), ("State", "Состояние"), ("Progress", "Прогресс"),
            ("Size", "Объём"), ("Download", "Загрузка"), ("Upload", "Отдача"),
            ("Peers / seeds", "Пиры / сиды"),
            ("ETA / error", "Осталось / ошибка"),
        )
        self.table.setHorizontalHeaderLabels([pair[int(ru)] for pair in columns])
        header = self.table.horizontalHeader()
        for column in range(1, self.table.columnCount()):
            label = self.table.horizontalHeaderItem(column).text()
            minimum = header.fontMetrics().horizontalAdvance(label) + 28
            self.table.setColumnWidth(column, max(self.table.columnWidth(column), minimum))
        self.table.setColumnWidth(2, max(170, self.table.columnWidth(2)))
        self.set_details_expanded(self.more.isChecked())
        self.refresh()

    def update_summary(self):
        rows = self.rows if self.engine is not None else []
        active = sum(row["state"] in ("downloading", "downloading_metadata") for row in rows)
        ready = sum(bool(row["analysis_ready"]) for row in rows)
        down = sum(row["down"] for row in rows)
        up = sum(row["up"] for row in rows)
        self.summary.setText(self.tr_text(
            f"Tasks: {len(rows)} · Downloading: {active} · Ready to review: {ready}",
            f"Задач: {len(rows)} · Загружается: {active} · Готово к анализу: {ready}",
        ) + f"    ↓ {format_bytes(down)}/s    ↑ {format_bytes(up)}/s")
        self.empty.setText(self.tr_text(
            "Connect the torrent engine to manage downloads." if self.engine is None else
            "No downloads yet. Add a torrent file or magnet link.",
            "Подключи торрент-движок для управления загрузками." if self.engine is None else
            "Загрузок пока нет. Добавь торрент-файл или magnet-ссылку.",
        ))
        self.empty.setVisible(not rows)
        self.table.setVisible(bool(rows))

    def connect_engine(self):
        if self.engine is not None or self.closed or self.maintenance:
            return
        try:
            self.engine = Engine(self.root)
        except (ImportError, OSError, ValueError, RuntimeError, AttributeError) as error:
            self.fail(str(error))
            self.status.setText(self.status.text() + "\n" + self.tr_text(
                "Requires compatible libtorrent 2.x Python bindings. See README.",
                "Нужны совместимые Python-привязки libtorrent 2.x. См. README.",
            ))
            return
        set_theme_role(self.status, "error" if self.engine.errors else "")
        self.status.setText("\n".join(self.engine.errors) or self.tr_text("Ready", "Готово"))
        self.timer.start()
        self.refresh()

    def begin_maintenance(self):
        if self.closed or self.maintenance:
            raise ValueError("Download maintenance unavailable")
        engine = self.engine
        if engine is not None and (engine.session is not None or any(
            not task.paused or task.requested or task.checking
            for task in engine.tasks.values()
        )):
            raise ValueError(self.tr_text(
                "A torrent session is open. Restart the launcher before cleanup.",
                "Открыта торрент-сессия. Перезапусти лаунчер перед очисткой.",
            ))
        self.maintenance = True
        self.timer.stop()
        try:
            if engine is not None:
                engine.close()
                self.engine = None
        except Exception:
            self.maintenance = False
            self.timer.start()
            raise
        self.controls()
        return engine is not None

    def end_maintenance(self, reconnect):
        self.maintenance = False
        if reconnect and not self.closed:
            self.connect_engine()
        self.controls()

    def selected(self):
        index = self.table.currentRow()
        return self.keys[index] if 0 <= index < len(self.keys) else None

    def controls(self):
        connected = self.engine is not None
        key = self.selected()
        self.enable.setEnabled(not connected and not self.maintenance)
        self.enable.setVisible(not connected)
        self.update_summary()
        for button in (self.torrent, self.magnet):
            button.setEnabled(connected)
        self.auto_start.setEnabled(connected)
        self.limits_button.setEnabled(connected)
        self.analysis_button.setEnabled(connected and key in self.ready_keys)
        self.analysis_button.setToolTip(self.tr_text(
            "Review verified files; installation requires a separate confirmation.",
            "Анализ проверенных файлов; установка требует отдельного подтверждения.",
        ))
        for button in (self.resume, self.pause, self.recheck, self.remove, self.open_folder,
                       self.files_button, self.priority_button):
            button.setEnabled(connected and key is not None)
        selected = next((row for row in self.rows if row.get("key") == key), None) if key else None
        state = selected["state"] if selected else None
        ready = bool(connected and key in self.ready_keys)
        checking = state in ("checking_files", "checking_resume_data")
        active = checking or state in ("queued", "downloading", "downloading_metadata", "finishing")
        verify = bool(selected and not ready and not active and (
            selected.get("progress") == 100 or state == "complete"
        ))
        self.verify_button.setEnabled(connected and verify)
        self.verify_button.setVisible(connected and verify)
        self.analysis_button.setVisible(ready)
        self.resume.setVisible(connected and selected is not None and not active and not ready and not verify)
        self.pause.setVisible(connected and active)
        self.open_folder.setVisible(connected and selected is not None)
        hint = ""
        if connected and selected is not None:
            if selected.get("error"):
                hint = self.tr_text("Download error: ", "Ошибка загрузки: ") + selected["error"]
            elif ready:
                hint = self.tr_text("Files verified. Ready to review for installation.",
                                    "Файлы проверены. Можно перейти к подготовке установки.")
            elif checking:
                hint = self.tr_text("Checking files; installation is not available yet.",
                                    "Проверяются файлы. Установка пока недоступна.")
            elif verify:
                hint = self.tr_text("Download data is not verified. Check the files before installation.",
                                    "Данные загрузки не проверены. Проверь файлы перед установкой.")
            elif state == "downloading_metadata":
                hint = self.tr_text("Waiting for torrent metadata.", "Ожидание сведений о торренте.")
            elif state == "paused":
                hint = self.tr_text("Download paused. Resume when ready.",
                                    "Загрузка на паузе. Возобнови, когда будешь готов.")
        self.selection_hint.setText(hint)
        self.selection_hint.setVisible(bool(hint))

    def context_menu(self, position):
        item = self.table.itemAt(position)
        if item is None:
            return
        self.table.selectRow(item.row())
        menu = QMenu(self)
        for button in (self.resume, self.pause, self.recheck, self.files_button,
                       self.priority_button, self.analysis_button, self.open_folder, self.remove):
            action = menu.addAction(button.text())
            action.setEnabled(button.isEnabled())
            action.triggered.connect(button.click)
        menu.exec(self.table.viewport().mapToGlobal(position))

    def choose_limits(self):
        if self.engine is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.limits_button.text())
        form = QFormLayout(dialog)
        fields = {}
        for key, low, high, label in (
            ("active", 1, 16, self.tr_text("Parallel downloads", "Одновременные загрузки")),
            ("down", 0, 2_000_000, self.tr_text("Download KiB/s", "Скачивание КиБ/с")),
            ("up", 0, 2_000_000, self.tr_text("Upload KiB/s", "Отдача КиБ/с")),
        ):
            spin = QSpinBox()
            spin.setRange(low, high)
            spin.setValue(self.engine.settings[key])
            if key != "active":
                spin.setSpecialValueText(self.tr_text("Unlimited", "Без ограничения"))
            form.addRow(label, spin)
            fields[key] = spin
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.tr_text("OK", "ОК"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr_text("Cancel", "Отмена"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.engine.configure(**{key: spin.value() for key, spin in fields.items()})
            except (OSError, ValueError, RuntimeError) as error:
                self.fail(str(error))
            self.refresh()

    def choose_priority(self):
        key = self.selected()
        if key is None or self.engine is None:
            return
        value, ok = QInputDialog.getInt(
            self, self.priority_button.text(),
            self.tr_text("Higher number starts sooner", "Чем выше число, тем раньше запуск"),
            self.engine.tasks[key].preferences["priority"], -10, 10,
        )
        if ok:
            try:
                self.engine.set_priority(key, value)
            except (OSError, ValueError, RuntimeError) as error:
                self.fail(str(error))
            self.refresh()

    def choose_files(self):
        key = self.selected()
        if key is None or self.engine is None:
            return
        try:
            rows = self.engine.file_rows(key)
            if len(rows) > 10000:
                raise ValueError("File list too large for this dialog")
        except (OSError, ValueError, RuntimeError) as error:
            self.fail(str(error))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.files_button.text())
        dialog.resize(700, 500)
        layout = QVBoxLayout(dialog)
        table = QTableWidget(len(rows), 2)
        table.setHorizontalHeaderLabels([
            self.tr_text("File", "Файл"), self.tr_text("Size", "Размер"),
        ])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for row, (_index, path, size, checked) in enumerate(rows):
            item = QTableWidgetItem(path)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            table.setItem(row, 0, item)
            table.setItem(row, 1, QTableWidgetItem(format_bytes(size)))
        layout.addWidget(table)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.tr_text("OK", "ОК"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr_text("Cancel", "Отмена"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selected = [item[0] for row, item in enumerate(rows)
                        if table.item(row, 0).checkState() == Qt.CheckState.Checked]
            try:
                self.engine.select_files(key, selected)
            except (OSError, ValueError, RuntimeError) as error:
                self.fail(str(error))
            self.refresh()

    def add(self, kind):
        if self.engine is None:
            return
        if kind == "torrent":
            value, _ = QFileDialog.getOpenFileName(
                self, self.heading.text(), "", "Torrent (*.torrent)",
            )
        else:
            value, ok = QInputDialog.getText(
                self, self.heading.text(), self.tr_text("Magnet URI", "Magnet-ссылка"),
            )
            if not ok:
                return
        if not value:
            return
        parent = QFileDialog.getExistingDirectory(self, self.tr_text(
            "Download destination", "Каталог загрузки",
        ))
        if not parent:
            return
        try:
            key = self.engine.add(value, kind, parent)
            self.refresh()
            self.table.selectRow(self.keys.index(key))
            if self.auto_start.isChecked():
                self.engine.resume(key)
            set_theme_role(self.status, "")
            self.status.setText(self.tr_text(
                "Download added", "Загрузка добавлена",
            ))
        except (OSError, ValueError, RuntimeError, TypeError) as error:
            self.fail(str(error))
        self.refresh()

    def action(self, name):
        key = self.selected()
        if key is None or self.engine is None:
            return
        try:
            getattr(self.engine, name)(key)
            set_theme_role(self.status, "")
            self.status.setText(self.tr_text("Ready", "Готово"))
        except (OSError, ValueError, RuntimeError) as error:
            if str(error) == "Magnet metadata unavailable; resume to retrieve it":
                self.fail(self.tr_text(
                    str(error), "Нет метаданных magnet. Возобнови загрузку для их получения.",
                ))
            else:
                self.fail(str(error))
        self.refresh()

    def remove_record(self):
        if self.selected() is None:
            return
        choice = QMessageBox.question(self, self.heading.text(), self.tr_text(
            "Remove only the record? Downloaded files will remain.",
            "Удалить только запись? Скачанные файлы останутся.",
        ))
        if choice == QMessageBox.StandardButton.Yes:
            self.action("remove")

    def folder(self):
        key = self.selected()
        if key and self.engine:
            path = Path(self.engine.tasks[key].record.folder)
            if path.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            else:
                self.fail(self.tr_text("Folder unavailable", "Папка недоступна"))

    def analyze_key(self, key, *, show=False):
        if self.engine is None or self.analysis_callback is None:
            return False
        try:
            folder = self.engine.analysis_folder(key)
            if folder is None:
                return False
            return self.analysis_callback(folder, show)
        except (OSError, ValueError, RuntimeError) as error:
            self.fail(str(error))
            return False

    def analyze_selected(self):
        key = self.selected()
        if key is not None:
            if self.analyze_key(key, show=True):
                self.analyzed.add(key)
            else:
                self.fail(self.tr_text(
                    "Verify the complete torrent first.", "Сначала проверь весь торрент.",
                ))

    def refresh(self):
        if self.engine is None:
            self.controls()
            return
        prior = self.selected()
        try:
            self.engine.poll()
            rows = self.engine.rows()
        except (OSError, ValueError, RuntimeError) as error:
            self.fail(str(error))
            return
        labels = {
            "paused": ("Paused", "Пауза"),
            "queued": ("Queued", "В очереди"),
            "complete": ("Downloaded", "Скачано"),
            "finishing": ("Finishing", "Завершение"),
            "downloading": ("Downloading", "Загрузка"),
            "downloading_metadata": ("Finding files", "Получение сведений"),
            "checking_files": ("Checking", "Проверка"),
            "checking_resume_data": ("Checking", "Проверка"),
            "error": ("Error", "Ошибка"),
        }
        self.rows = rows
        self.ready_keys = {row["key"] for row in rows if row["analysis_ready"]}
        self.analyzed.intersection_update(row["key"] for row in rows)
        for key in sorted(self.ready_keys - self.analyzed):
            if self.analyze_key(key):
                self.analyzed.add(key)
        self.table.blockSignals(True)
        self.keys = [row["key"] for row in rows]
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            progress = "—" if row["progress"] is None else f'{row["progress"]:.1f}%'
            if row["cached"]:
                progress += " *"
            state = labels.get(row["state"], (row["state"], row["state"]))[int(self.ru)]
            if row["analysis_ready"]:
                state = self.tr_text("Ready to review", "Готово к анализу")
            elif row["state"] in ("paused", "complete") and row["progress"] == 100:
                state = self.tr_text("Check pending", "Ожидает проверки")
            eta = "—"
            if row["eta"] is not None:
                hours, remainder = divmod(row["eta"], 3600)
                minutes, seconds = divmod(remainder, 60)
                eta = (f"{hours} h {minutes:02d} min" if hours else f"{minutes} min {seconds:02d} s")
                if self.ru:
                    eta = (f"{hours} ч {minutes:02d} мин" if hours else f"{minutes} мин {seconds:02d} с")
            values = (
                row["name"], state, progress,
                f'{format_bytes(row["done"])} / {format_bytes(row["total"])}',
                f'{format_bytes(row["down"])}/s',
                f'{format_bytes(row["up"])}/s', f'{row["peers"]} / {row["seeds"]}',
                row["error"] or eta,
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem("" if col == 2 else value)
                item.setToolTip(f'{row["name"]}\n{row["folder"]}' if col == 0 else value)
                self.table.setItem(index, col, item)
                if col in (3, 4, 5, 6):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == 2:
                    bar = self.table.cellWidget(index, col)
                    if bar is None:
                        bar = ProgressDisplay()
                        self.table.setCellWidget(index, col, bar)
                    bar.setRange(0, 1000)
                    bar.setValue(int((row["progress"] or 0) * 10))
                    bar.set_label(progress)
                    bar.setToolTip(self.tr_text(
                        "Cached estimate until checked" if row["cached"] else "Progress",
                        "Сохранённая оценка до проверки" if row["cached"] else "Прогресс",
                    ))
        if self.keys:
            self.table.selectRow(self.keys.index(prior) if prior in self.keys else 0)
        self.table.blockSignals(False)
        self.controls()

    def fail(self, message):
        set_theme_role(self.status, "error")
        self.status.setText(self.tr_text("Error: ", "Ошибка: ") + message)

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        if self.engine is not None:
            self.engine.close()
            self.engine = None

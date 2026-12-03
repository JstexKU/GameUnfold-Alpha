"""Storage overview; all filesystem enumeration runs outside the GUI thread."""
from collections import defaultdict

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gameunfold.storage.cleanup_execute import remove_orphan_cache
from gameunfold.storage.paths import Paths
from gameunfold.storage.report import collect
from gameunfold.ui.launch import LaunchThread
from gameunfold.ui.page_layout import scrollable_layout

CATEGORIES = {
    "prefix": ("Wine prefixes", "Wine-префиксы"),
    "prefix_backups": ("Prefix backups", "Копии префиксов"),
    "save_backups": ("Save backups", "Копии сохранений"),
    "game_estimate": ("Game folders (estimate)", "Каталоги игр (оценка)"),
    "proton": ("Proton versions", "Версии Proton"),
    "download": ("Downloads", "Загрузки"),
    "runner_storage": ("Other runner storage", "Другие данные Proton"),
    "download_cache": ("Download cache", "Кеш загрузок"),
    "logs": ("Logs and telemetry", "Журналы и телеметрия"),
    "cache": ("Application cache", "Кеш приложения"),
    "download_state": ("Other download data", "Другие данные загрузок"),
    "prefix_storage": ("Other prefix data", "Другие данные префиксов"),
}


def size(value):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if value < 1024 or unit == "PiB":
            return f"{value:.2f} {unit}" if unit != "B" else f"{value} B"
        value /= 1024


class StoragePage(QWidget):
    report_changed = Signal(object, bool)

    def __init__(self, database, runner_root, custom_paths, download_root, preferred=lambda: "", downloads=None):
        super().__init__()
        self.database = database
        self.runner_root = runner_root
        self.custom_paths = custom_paths
        self.download_root = download_root
        self.preferred = preferred
        self.downloads = downloads
        self.open_runner = None
        self.cleaning = False
        self.reconnect = False
        self.cleanup_message = ""
        self.thread = None
        self.close_when_done = False
        self.report = None
        self.ru = False
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.summary = QLabel()
        self.status = QLabel()
        self.review_summary = QLabel()
        self.review_summary.setWordWrap(True)
        self.review_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.review_button = QPushButton()
        for widget in (self.note, self.summary, self.status):
            widget.setTextFormat(Qt.TextFormat.PlainText)
            widget.setWordWrap(True)
        layout.addWidget(self.heading)
        layout.addWidget(self.note)
        row = QHBoxLayout()
        self.scan_button = QPushButton()
        self.scan_button.setProperty("primaryAction", True)
        self.cancel_button = QPushButton()
        row.addWidget(self.scan_button)
        row.addWidget(self.cancel_button)
        self.clean_button = QPushButton()
        row.addWidget(self.review_button)
        self.details_toggle = QPushButton()
        self.details_toggle.setCheckable(True)
        row.addWidget(self.details_toggle)
        self.runner_button = QPushButton()
        row.addStretch()
        layout.addLayout(row)
        self.drive_heading = QLabel()
        self.drive_heading.setObjectName("sectionHeading")
        layout.addWidget(self.drive_heading)
        self.drive_panel = QFrame()
        self.drive_panel.setObjectName("dashboardPanel")
        drive_layout = QVBoxLayout(self.drive_panel)
        drive_layout.setContentsMargins(12, 8, 12, 8)
        self.drive_hint = QLabel()
        self.drive_hint.setWordWrap(True)
        self.drive_hint.setTextFormat(Qt.TextFormat.PlainText)
        drive_layout.addWidget(self.drive_hint)
        self.drive_rows = QVBoxLayout()
        drive_layout.addLayout(self.drive_rows)
        layout.addWidget(self.drive_panel)
        layout.addWidget(self.summary)
        layout.addWidget(self.review_summary)
        self.tabs = QTabWidget()
        self.categories = QTableWidget()
        self.details = QTableWidget()
        self.filesystems = QTableWidget()
        self.cleanup = QTableWidget()
        for table in (self.categories, self.details, self.filesystems, self.cleanup):
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setAlternatingRowColors(True)
            table.setShowGrid(False)
            table.verticalHeader().hide()
            if table is not self.cleanup:
                self.tabs.addTab(table, "")
        review_page = QWidget()
        review_layout = QVBoxLayout(review_page)
        review_layout.addWidget(self.cleanup, 1)
        self.selection_summary = QLabel()
        self.selection_summary.setWordWrap(True)
        review_layout.addWidget(self.selection_summary)
        review_actions = QHBoxLayout()
        review_actions.addWidget(self.clean_button)
        review_actions.addWidget(self.runner_button)
        review_layout.addLayout(review_actions)
        self.tabs.addTab(review_page, "")
        layout.addWidget(self.tabs, 1)
        self.review_button.clicked.connect(lambda: self.tabs.setCurrentIndex(3))
        layout.addWidget(self.status)
        self.cleanup.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.cleanup.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.cleanup.itemSelectionChanged.connect(self.controls)
        self.clean_button.clicked.connect(self.clean_selected)
        self.runner_button.clicked.connect(self.review_runner)
        self.scan_button.clicked.connect(self.refresh)
        self.cancel_button.clicked.connect(self.cancel)
        self.details_toggle.toggled.connect(self.set_details_expanded)
        self.set_details_expanded(False)
        self.set_language(False)

    def set_details_expanded(self, expanded):
        if not expanded and self.tabs.currentIndex() in (1, 2):
            self.tabs.setCurrentIndex(0)
        for index in (1, 2):
            self.tabs.setTabVisible(index, expanded)
        for column in (1, 3):
            self.categories.setColumnHidden(column, not expanded)
        self.details_toggle.setText(self.tr_text(
            "Hide technical details" if expanded else "Technical details",
            "Скрыть технические сведения" if expanded else "Технические сведения",
        ))

    def render_drives(self):
        while self.drive_rows.count():
            item = self.drive_rows.takeAt(0)
            item.widget().hide()
            item.widget().deleteLater()
        filesystems = self.report.inventory.filesystems if self.report else ()
        if not filesystems:
            self.drive_hint.setText(self.tr_text(
                "No filesystems in the last report." if self.report else
                "Scan storage to see available space.",
                "В последнем отчёте нет файловых систем." if self.report else
                "Выполни сканирование, чтобы узнать доступное место.",
            ))
            return
        low = sum(fs.total > 0 and fs.available / fs.total < 0.1 for fs in filesystems)
        hint = self.tr_text(
            f"Observed filesystems: {len(filesystems)}", f"Учтено файловых систем: {len(filesystems)}",
        )
        if low:
            hint += self.tr_text(f" · Low space: {low}", f" · Мало места: {low}")
        if len(filesystems) > 3:
            hint += self.tr_text(" · Showing 3; see technical details for all",
                                 " · Показано 3; остальные в технических сведениях")
        self.drive_hint.setText(hint)
        ordered = sorted(filesystems, key=lambda fs: fs.available / fs.total if fs.total else 1)
        for fs in ordered[:3]:
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setText(str(fs.path) + "\n" + self.tr_text("Available: ", "Доступно: ")
                          + size(fs.available) + " / " + size(fs.total))
            self.drive_rows.addWidget(label)
            if fs.total > 0:
                percent = max(0, min(100, 100 * (fs.total - fs.free) / fs.total))
                bar = QProgressBar()
                bar.setRange(0, 1000)
                bar.setValue(round(percent * 10))
                bar.setFormat(self.tr_text("Used: ", "Занято: ") + f"{percent:.1f}%")
                self.drive_rows.addWidget(bar)

    @property
    def busy(self):
        return self.thread is not None

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_language(self, ru):
        self.ru = ru
        self.heading.setText(self.tr_text("Storage overview", "Хранилище"))
        self.drive_heading.setText(self.tr_text("Available space", "Доступное место"))
        self.note.setText(self.tr_text(
            "Read-only estimates. Shared files counted once; game folders approximate. "
            "Allocated blocks are not reclaimable space (CoW, compression, metadata).",
            "Оценка без изменения файлов. Общие файлы учитываются один раз; каталоги игр приблизительны. "
            "Занятые блоки не равны освобождаемому месту (CoW, сжатие, метаданные).",
        ))
        self.scan_button.setText(self.tr_text("Scan storage", "Сканировать хранилище"))
        self.cancel_button.setText(self.tr_text("Cancel", "Отмена"))
        self.review_button.setText(self.tr_text("Review cleanup", "Проверить очистку"))
        self.clean_button.setText(self.tr_text("Remove selected cache files", "Удалить выбранный кеш"))
        self.runner_button.setText(self.tr_text("Manage selected Proton", "Управление выбранным Proton"))
        for index, (en, russian) in enumerate((
            ("Categories", "Категории"), ("Paths", "Каталоги"), ("Filesystems", "Файловые системы"),
            ("Cleanup review", "Проверка очистки"),
        )):
            self.tabs.setTabText(index, self.tr_text(en, russian))
        self.render()
        self.controls()

    def controls(self):
        self.review_button.setEnabled(self.report is not None and not self.busy)
        items = self.selected_cache()
        self.selection_summary.setText(self.tr_text(
            "Selected eligible cache files: ", "Выбрано допустимых файлов кеша: ",
        ) + str(len(items)) + " / " + size(sum(item.logical or 0 for item in items)))
        self.scan_button.setEnabled(not self.busy and not self.close_when_done)
        self.cancel_button.setEnabled(self.busy)
        self.cancel_button.setVisible(self.busy)
        self.clean_button.setEnabled(not self.busy and not self.close_when_done
                                     and self.downloads is not None and bool(self.selected_cache()))
        self.runner_button.setEnabled(not self.busy and not self.close_when_done
                                      and self.open_runner is not None and self.selected_runner() is not None)

    def category(self, key):
        return CATEGORIES.get(key, (key, key))[int(self.ru)]

    def fill(self, table, columns, rows):
        table.clear()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels([self.tr_text(*pair) for pair in columns])
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                table.setItem(row_index, column_index, item)
        table.resizeColumnsToContents()
        for index in range(table.columnCount()):
            if table.columnWidth(index) > 420:
                table.setColumnWidth(index, 420)

    def render(self):
        report = self.report
        self.render_drives()
        self.tabs.setVisible(report is not None)
        rows = report.inventory.rows if report else ()
        totals = defaultdict(lambda: [0, 0, 0])
        details = []
        statuses = {
            "ok": ("Scanned", "Просканировано"),
            "missing": ("Missing", "Отсутствует"),
            "unavailable": ("Unavailable", "Недоступно"),
            "partial": ("Partial", "Частично"),
        }
        for row in rows:
            total = totals[row.target.category]
            total[0] += row.files
            total[1] += row.logical
            total[2] += row.allocated
            status = self.tr_text(*statuses.get(row.status, (row.status, row.status)))
            if row.target.estimated:
                status += self.tr_text(" · estimate", " · оценка")
            details.append((
                self.category(row.target.category), row.target.label, str(row.target.path),
                size(row.logical), size(row.allocated), row.files, row.shared, row.skipped, status,
            ))
        self.fill(self.categories, (
            ("Category", "Категория"), ("Files", "Файлов"),
            ("Logical", "Размер файлов"), ("Blocks", "Блоки"),
            ("Share of observed blocks", "Доля учтённых блоков"),
        ), [(self.category(key), value[0], size(value[1]), size(value[2]), "")
            for key, value in sorted(totals.items(), key=lambda item: (-item[1][2], item[0]))])
        allocated = sum(value[2] for value in totals.values())
        for index, (_, value) in enumerate(sorted(totals.items(), key=lambda item: (-item[1][2], item[0]))):
            percent = 100 * value[2] / allocated if allocated else 0
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(round(percent * 10))
            bar.setFormat(f"{percent:.1f}%")
            self.categories.setCellWidget(index, 4, bar)
        self.categories.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.fill(self.details, (
            ("Category", "Категория"), ("Name", "Название"), ("Path", "Путь"),
            ("Logical", "Размер файлов"), ("Blocks", "Блоки"), ("Files", "Файлов"),
            ("Shared", "Общие"), ("Skipped", "Пропущено"), ("Status", "Статус"),
        ), details)
        self.fill(self.filesystems, (
            ("Observed path", "Путь"), ("Capacity", "Ёмкость"), ("Free", "Свободно"),
            ("Available", "Доступно"), ("Device", "Устройство"), ("Used", "Занято"),
        ), [(str(fs.path), size(fs.total), size(fs.free), size(fs.available), fs.device, "")
            for fs in report.inventory.filesystems] if report else [])
        if report:
            for index, fs in enumerate(report.inventory.filesystems):
                percent = 100 * (fs.total - fs.free) / fs.total if fs.total else 0
                bar = QProgressBar()
                bar.setRange(0, 1000)
                bar.setValue(round(max(0, min(100, percent)) * 10))
                bar.setFormat(f"{percent:.1f}%")
                self.filesystems.setCellWidget(index, 5, bar)
        self.filesystems.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        review_labels = {
            "runner": ("Managed Proton", "Управляемый Proton"),
            "download_cache": ("Download cache", "Кеш загрузок"),
            "staging": ("Installation staging", "Временная установка"),
        }
        review_statuses = {
            "candidate": ("Candidate only", "Только кандидат"),
            "protected": ("Protected", "Защищён"),
            "unknown": ("Unconfirmed", "Не подтверждён"),
            "review_only": ("Inspect manually", "Проверить вручную"),
        }
        self.fill(self.cleanup, (
            ("Category", "Категория"), ("Path", "Путь"), ("Status", "Статус"),
            ("Reason (advisory)", "Причина (предварительно)"), ("File size", "Размер файла"),
        ), [(self.tr_text(*review_labels[item.category]), str(item.path),
             self.tr_text(*review_statuses[item.status]), item.detail,
             size(item.logical) if item.logical is not None else "—")
            for item in report.cleanup.rows] if report else [])
        self.set_details_expanded(self.details_toggle.isChecked())
        if report is None:
            self.review_summary.setText(self.tr_text(
                "Scan to review cleanup candidates.", "Выполни сканирование для проверки кандидатов.",
            ))
            self.summary.setText(self.tr_text("No scan yet.", "Сканирование ещё не выполнено."))
            return
        candidates = [item for item in report.cleanup.rows if item.status == "candidate"]
        eligible = [item for item in candidates if item.category == "download_cache"
                    and item.file_identity is not None]
        self.review_summary.setText(self.tr_text(
            f"Review candidates: {len(candidates)} · Eligible cache files: {len(eligible)}",
            f"Кандидатов: {len(candidates)} · Допустимых файлов кеша: {len(eligible)}",
        ) + " / " + size(sum(item.logical or 0 for item in eligible))
            + self.tr_text(" · file size, not guaranteed freed space",
                           " · размер файлов, не гарантия освобождения места"))
        result = report.inventory
        partial = result.limited or report.cleanup.limited or bool(report.warnings) or any(
            row.status in ("partial", "unavailable") for row in result.rows
        )
        self.summary.setText(
            self.tr_text("Observed file size: ", "Размер учтённых файлов: ") + size(result.logical)
            + self.tr_text(" · allocated blocks: ", " · занятые блоки: ") + size(result.allocated)
            + (self.tr_text(" · incomplete", " · неполный отчёт") if partial else "")
        )

    def selected_runner(self):
        if self.report is None:
            return None
        indices = {model.row() for model in self.cleanup.selectedIndexes()}
        if len(indices) != 1:
            return None
        index = next(iter(indices))
        rows = self.report.cleanup.rows
        if 0 <= index < len(rows):
            item = rows[index]
            if item.category == "runner" and item.status == "candidate":
                return item.path
        return None

    def review_runner(self):
        path = self.selected_runner()
        if path is not None and not self.busy and not self.close_when_done and self.open_runner:
            self.open_runner(path)

    def selected_cache(self):
        if self.report is None:
            return ()
        rows = self.report.cleanup.rows
        return tuple(rows[index] for index in sorted({
            model.row() for model in self.cleanup.selectedIndexes()
        }) if 0 <= index < len(rows) and rows[index].category == "download_cache"
            and rows[index].status == "candidate" and rows[index].file_identity is not None)

    def clean_selected(self):
        items = self.selected_cache()
        if self.busy or self.close_when_done or self.downloads is None or not items:
            return
        answer = QMessageBox.question(
            self, self.tr_text("Confirm cleanup", "Подтверждение очистки"),
            self.tr_text("Permanently remove selected orphan cache files? ",
                         "Безвозвратно удалить выбранные осиротевшие файлы кеша? ")
            + str(len(items)) + " / " + size(sum(item.logical or 0 for item in items))
            + "\n" + self.tr_text("Only reviewed cache files are eligible. Actual freed space may differ.",
                                    "Удаляются только проверенные файлы кеша. Освобождённое место может отличаться."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes or self.close_when_done or self.busy:
            return
        try:
            self.reconnect = self.downloads.begin_maintenance()
        except (OSError, ValueError, RuntimeError) as error:
            self.status.setText(str(error))
            return
        self.cleaning = True
        self.status.setText(self.tr_text("Cleaning…", "Очистка…"))

        def work(cancel, _started):
            removed = total = 0
            skipped = []
            for item in items:
                if cancel():
                    break
                try:
                    total += remove_orphan_cache(self.download_root, item, confirmed=True)
                    removed += 1
                except (OSError, ValueError, RuntimeError) as error:
                    skipped.append(f"{item.path}: {error}")
            return removed, total, skipped, len(items) - removed - len(skipped)

        self.thread = LaunchThread(work, self)
        self.thread.result.connect(self.accept_cleanup)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished)
        self.controls()
        self.thread.start()

    def accept_cleanup(self, result):
        removed, total, skipped, cancelled = result
        self.cleanup_message = self.tr_text("Removed: ", "Удалено: ") + str(removed)
        self.cleanup_message += " / " + size(total)
        self.cleanup_message += self.tr_text(" · skipped: ", " · пропущено: ") + str(len(skipped))
        self.cleanup_message += self.tr_text(" · not processed: ", " · не обработано: ") + str(cancelled)
        if skipped:
            self.cleanup_message += "\n" + "\n".join(skipped)
        self.status.setText(self.cleanup_message)

    def refresh(self):
        if self.busy or self.close_when_done:
            return
        paths = Paths.discover()
        custom = tuple(self.custom_paths())
        preferred = self.preferred()
        self.status.setText(self.tr_text("Scanning…", "Сканирование…"))

        def work(cancel, _started):
            return collect(paths, self.database, self.runner_root, custom, self.download_root, cancel,
                           preferred=preferred)

        self.thread = LaunchThread(work, self)
        self.thread.result.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished)
        self.controls()
        self.thread.start()

    def accept(self, report):
        self.report = report
        self.render()
        self.report_changed.emit(report, False)
        self.status.setText((self.cleanup_message + "\n" if self.cleanup_message else "")
                            + self.tr_text("Scan complete. Cleanup review is advisory; no files removed.",
                                           "Сканирование завершено. Кандидаты предварительные; файлы не удалены.")
                            + ("\n" + "\n".join(report.warnings) if report.warnings else ""))

        self.cleanup_message = ""

    def fail(self, error):
        self.report_changed.emit(self.report, True)
        self.status.setText(self.tr_text("Scan stopped; previous report retained: ",
                                        "Сканирование остановлено; прежний отчёт сохранён: ") + error)

    def cancel(self):
        if self.thread is not None:
            self.thread.requestInterruption()

    def finished(self):
        self.thread.deleteLater()
        self.thread = None
        if self.cleaning:
            self.cleaning = False
            self.downloads.end_maintenance(self.reconnect and not self.close_when_done)
            self.reconnect = False
            self.report = None
            self.render()
            self.report_changed.emit(None, False)
            if not self.close_when_done:
                self.refresh()
                return
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)

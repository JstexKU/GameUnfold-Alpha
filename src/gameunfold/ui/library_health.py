"""Localized library health review and explicit executable path repair."""
import sqlite3

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from gameunfold.library import health
from gameunfold.storage.paths import Paths


class LibraryHealthDialog(QDialog):
    def __init__(self, page, rows):
        super().__init__(page)
        self.page = page
        self.rows = rows
        self.old = self.new = self.individual = None
        self.details = self.inspect_resources()
        self.setWindowTitle(page.tr_text("Library health", "Состояние библиотеки"))
        layout = QVBoxLayout(self)
        note = QLabel(page.tr_text(
            "Local games only. Repair changes unavailable EXE paths, not game files or prefixes.",
            "Только локальные игры. Исправляются недоступные пути EXE, а не файлы игр или префиксы.",
        ))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.problems = QCheckBox(page.tr_text("Problems only", "Только проблемные игры"))
        self.problems.toggled.connect(self.render)
        layout.addWidget(self.problems)
        self.games = QListWidget()
        self.games.currentRowChanged.connect(self.show_selected)
        layout.addWidget(self.games, 1)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        layout.addWidget(self.report, 1)
        self.mapping = QPushButton(page.tr_text("Choose old and new game folders…",
                                               "Выбрать старый и новый каталоги игр…"))
        self.mapping.clicked.connect(self.choose_mapping)
        layout.addWidget(self.mapping)
        self.single = QPushButton(page.tr_text("Choose EXE for selected game…",
                                              "Выбрать EXE выбранной игры…"))
        self.single.clicked.connect(self.choose_single)
        layout.addWidget(self.single)
        self.apply_button = QPushButton(page.tr_text("Apply reviewed repairs", "Применить исправления"))
        self.apply_button.clicked.connect(self.confirm)
        layout.addWidget(self.apply_button)
        close = QPushButton(page.tr_text("Close", "Закрыть"))
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.visible = []
        self.render()
        self.resize(680, 600)

    def inspect_resources(self):
        return health.resources(
            self.page.library, str(self.page.settings.value("proton/default", "")),
            Paths.discover().data / "prefixes/games",
        )

    def label(self, status):
        labels = {
            "READY": ("Ready", "Доступен"),
            "MISSING": ("Missing", "Отсутствует"),
            "INVALID": ("Invalid EXE", "Некорректный EXE"),
            "REPAIR": ("Repair", "Исправление"),
            "CONFLICT": ("Conflict", "Конфликт"),
            "OUTSIDE_ROOT": ("Outside folder", "Вне каталога"),
            "INVALID_TARGET": ("Invalid target", "Некорректная цель"),
            "UNSELECTED": ("Not selected", "Не выбран"),
            "UNAVAILABLE": ("Unavailable", "Недоступен"),
            "NEW": ("Created on first launch", "Будет создан при первом запуске"),
            "NONE": ("Not assigned", "Не назначена"),
            "INCOMPLETE": ("Incomplete or unsafe", "Неполный или небезопасный"),
            "PENDING": ("Recovery pending", "Ожидает восстановления"),
        }
        return self.page.tr_text(*labels[status])

    def problematic(self, row):
        detail = self.details.get(row.key)
        return row.status != "READY" or (detail is not None and detail.problematic)

    def render(self, *_args):
        count = sum(self.problematic(row) for row in self.rows)
        self.summary.setText(self.page.tr_text(
            f"Local games: {len(self.rows)}; need attention: {count}",
            f"Локальные игры: {len(self.rows)}; требуют внимания: {count}",
        ))
        self.games.blockSignals(True)
        self.games.clear()
        self.visible = [row for row in self.rows
                        if not self.problems.isChecked() or self.problematic(row)]
        for row in self.visible:
            self.games.addItem(f"{row.title} — {self.label(row.status)}")
        self.games.blockSignals(False)
        self.games.setCurrentRow(0 if self.visible else -1)
        self.show_selected()
        self.apply_button.setEnabled(any(row.status == "REPAIR" for row in self.rows)
                                     and not any(row.status == "CONFLICT" for row in self.rows))

    def show_selected(self, *_args):
        index = self.games.currentRow()
        row = self.visible[index] if 0 <= index < len(self.visible) else None
        self.single.setEnabled(row is not None and row.status in {"MISSING", "INVALID"})
        if row is None:
            self.report.clear()
            return
        text = f"{row.title}\nEXE: {self.label(row.status)}\n{row.previous or '—'}"
        if row.target and row.status in {"REPAIR", "CONFLICT"}:
            text += f"\n→ {row.target}"
        detail = self.details.get(row.key)
        if detail is not None:
            text += f"\n\nProton: {self.label(detail.runner)}"
            text += "\n" + self.page.tr_text("Prefix: ", "Префикс: ") + self.label(detail.prefix)
            text += "\n" + self.page.tr_text("Cover: ", "Обложка: ") + self.label(detail.cover)
        self.report.setPlainText(text)

    def update_review(self, old=None, new=None, individual=None):
        try:
            rows = health.review(self.page.library, old, new, individual=individual)
            details = self.inspect_resources()
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            QMessageBox.warning(self, self.windowTitle(), self.page.tr_text(
                "Cannot review paths.", "Не удалось проверить пути.",
            ))
            return
        self.old, self.new, self.individual = old, new, individual
        self.rows, self.details = rows, details
        self.render()

    def choose_mapping(self):
        old, ok = QInputDialog.getText(
            self, self.windowTitle(), self.page.tr_text("Old absolute folder", "Старый абсолютный путь"),
        )
        if not ok or not old.strip():
            return
        new = QFileDialog.getExistingDirectory(
            self, self.page.tr_text("New game folder", "Новый каталог игр"),
        )
        if new:
            self.update_review(old.strip(), new)

    def choose_single(self):
        index = self.games.currentRow()
        if not 0 <= index < len(self.visible):
            return
        row = self.visible[index]
        if row.status not in {"MISSING", "INVALID"}:
            return
        target, _ = QFileDialog.getOpenFileName(
            self, self.page.tr_text("Choose game EXE", "Выбрать EXE игры"), "", "EXE (*.exe *.EXE)",
        )
        if target:
            self.update_review(individual=(row.key, target))

    def confirm(self):
        if not self.apply_button.isEnabled():
            return
        count = sum(row.status == "REPAIR" for row in self.rows)
        if QMessageBox.question(
            self, self.windowTitle(), self.page.tr_text(
                f"Apply {count} reviewed EXE path changes? Launch trust will be reset.",
                f"Применить {count} исправлений путей EXE? Доверие запуска будет сброшено.",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.accept()

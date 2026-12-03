"""Read-only save backup summaries and explicit verification selection."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
)


class SaveHistoryDialog(QDialog):
    def __init__(self, parent, history, russian):
        super().__init__(parent)
        self.rows = history.rows
        self.ru = russian
        self.setWindowTitle(self.tr_text("Save backups", "Копии сохранений"))
        self.resize(740, 380)
        layout = QVBoxLayout(self)
        note = self.tr_text(
            "Manifest summaries only. Verify reads all saved files. Restore requires a separate review.",
            "Сведения из манифеста. Проверка читает все файлы. Восстановление требует подтверждения.",
        )
        if history.limited:
            note += "\n" + self.tr_text("Latest 100 copies shown.", "Показаны последние 100 копий.")
        label = QLabel(note)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        self.entries = QComboBox()
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.entries)
        layout.addWidget(self.details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.verify_button = buttons.addButton(
            self.tr_text("Verify SHA-256", "Проверить SHA-256"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.operation = "verify"
        self.restore_button = buttons.addButton(
            self.tr_text("Review restore…", "Проверить восстановление…"),
            QDialogButtonBox.ButtonRole.ActionRole,
        )
        self.restore_button.clicked.connect(self.choose_restore)
        self.verify_button.clicked.connect(self.choose_verify)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for row in self.rows:
            stamp = self.timestamp(row.created_ns) if not row.error else row.name
            prefix = self.tr_text("[Archived] ", "[Архив] ") if row.name.startswith("archived-") else ""
            self.entries.addItem(prefix + stamp + " | " + (row.source if not row.error else "—"))
        self.entries.currentIndexChanged.connect(self.render)
        self.render()

    def choose_verify(self):
        self.operation = "verify"
        self.accept()

    def choose_restore(self):
        self.operation = "restore"
        self.accept()

    def tr_text(self, en, ru):
        return ru if self.ru else en

    @staticmethod
    def timestamp(value):
        try:
            return datetime.fromtimestamp(value // 10**9).strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, OSError, OverflowError):
            return str(value)

    def selected(self):
        index = self.entries.currentIndex()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def render(self, *_args):
        row = self.selected()
        self.verify_button.setEnabled(row is not None)
        self.restore_button.setEnabled(row is not None and not row.error)
        if row is None:
            self.details.setPlainText(self.tr_text("No save backups.", "Копий сохранений нет."))
            return
        if row.error:
            self.details.setPlainText(row.name + "\n" + self.tr_text(
                "Manifest unavailable or invalid.", "Манифест недоступен или повреждён.",
            ))
            return
        self.details.setPlainText("\n".join((
            row.name, self.timestamp(row.created_ns), row.source,
            self.tr_text("Kind: ", "Тип: ") + row.kind,
            self.tr_text("Files: ", "Файлов: ") + str(row.files),
            self.tr_text("Bytes: ", "Байт: ") + str(row.size),
            self.tr_text("Integrity not checked in this view.", "Целостность в этом окне не проверена."),
        )))

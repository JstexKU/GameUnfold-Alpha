"""Editor for stored per-game environment settings."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gameunfold.library.environment import (
    EnvironmentVariable,
    launch_environment,
    validate_environment,
)
from gameunfold.ui.page_layout import fit_dialog


class EnvironmentDialog(QDialog):
    def __init__(self, entries, ru=False, parent=None):
        super().__init__(parent)
        self.entries = entries
        self.ru = ru
        self.setWindowTitle(self.tr_text("Environment variables", "Переменные окружения"))
        outer = QVBoxLayout(self)
        self.form_scroll = QScrollArea()
        self.form_scroll.setWidgetResizable(True)
        self.form_scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        self.form_scroll.setWidget(body)
        outer.addWidget(self.form_scroll, 1)
        note = QLabel(self.tr_text(
            "Enabled compatibility variables apply to game launches only. Unsupported names block launch.",
            "Включённые переменные совместимости применяются только при запуске игры. Неподдерживаемые имена блокируют запуск.",
        ))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([
            self.tr_text("Enabled", "Вкл."), self.tr_text("Name", "Имя"),
            self.tr_text("Value", "Значение"),
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        self.add_button = QPushButton(self.tr_text("Add variable", "Добавить переменную"))
        self.add_button.clicked.connect(lambda: self.add_row())
        layout.addWidget(self.add_button)
        remove = QPushButton(self.tr_text("Remove selected", "Удалить выбранную"))
        remove.clicked.connect(self.remove_row)
        layout.addWidget(remove)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.buttons = buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.tr_text("Save", "Сохранить"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr_text("Cancel", "Отмена"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        for entry in entries:
            self.add_row(entry.name, entry.value, entry.enabled)
        fit_dialog(self, 640, 420)

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def add_row(self, name="", value="", enabled=True):
        row = self.table.rowCount()
        if row >= 128:
            return
        self.table.insertRow(row)
        check = QCheckBox()
        check.setChecked(enabled)
        self.table.setCellWidget(row, 0, check)
        self.table.setItem(row, 1, QTableWidgetItem(name))
        self.table.setItem(row, 2, QTableWidgetItem(value))
        self.add_button.setEnabled(self.table.rowCount() < 128)

    def remove_row(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())
        self.add_button.setEnabled(self.table.rowCount() < 128)

    def accept(self):
        try:
            entries = validate_environment(
                EnvironmentVariable(
                    self.table.item(row, 1).text(), self.table.item(row, 2).text(),
                    self.table.cellWidget(row, 0).isChecked(),
                )
                for row in range(self.table.rowCount())
            )
            launch_environment(entries)
            self.entries = entries
        except ValueError as error:
            message = str(error)
            if self.ru:
                translations = {
                    "Invalid environment variable name": "Некорректное имя переменной окружения.",
                    "Invalid environment variable value": "Некорректное значение переменной окружения.",
                    "Invalid environment variable state": "Некорректное состояние переменной окружения.",
                    "Invalid environment entries": "Некорректный список переменных окружения.",
                    "Duplicate environment variable": "Имена переменных не должны повторяться.",
                }
                unsupported = "Unsupported launch environment variable: "
                if message.startswith(unsupported):
                    message = "Неподдерживаемая переменная запуска: " + message[len(unsupported):]
                elif message.startswith("Invalid diagnostic level: "):
                    message = "Некорректный уровень диагностики: " + message.split(": ", 1)[1]
                else:
                    message = translations.get(message, "Проверьте переменные окружения.")
            self.error.setText(message)
            return
        super().accept()

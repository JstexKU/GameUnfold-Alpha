"""Plain-text metadata preview; association always needs explicit consent."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
)

from gameunfold.library.manual_metadata import LocalMetadata


def metadata_text(result, russian):
    return "\n".join((
        result.title,
        f"Steam AppID: {result.appid}",
        ("Разработчик: " if russian else "Developer: ") + ", ".join(result.developers),
        ("Издатель: " if russian else "Publisher: ") + ", ".join(result.publishers),
        ("Жанры: " if russian else "Genres: ") + ", ".join(result.genres),
        ("Дата выхода: " if russian else "Release: ") + result.release_date,
        "",
        result.description,
    ))


def confirm_metadata(parent, title, game, expected, result, russian):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    prompt = (
        "Привязать эту карточку Steam к локальной игре? AppID также используется ProtonDB. "
        "Название, обложка и настройки запуска останутся без изменений."
        if russian else
        "Link this Steam listing to the local game? ProtonDB uses the same AppID. "
        "Local title, cover and launch settings remain unchanged."
    )
    box.setText(f"{game.title}\nSteam AppID: {expected or '—'} → {result.appid}\n\n"
                + metadata_text(result, russian) + "\n\n" + prompt)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    return box.exec() == QMessageBox.StandardButton.Yes


def local_text(value, russian):
    return "\n".join(filter(None, (
        ("Разработчик: " if russian else "Developer: ") + value.developers if value.developers else "",
        ("Издатель: " if russian else "Publisher: ") + value.publishers if value.publishers else "",
        ("Жанры: " if russian else "Genres: ") + value.genres if value.genres else "",
        ("Дата выхода: " if russian else "Release: ") + value.release_date if value.release_date else "",
        value.description,
    )))


class LocalMetadataDialog(QDialog):
    def __init__(self, parent, current, inherited, russian):
        super().__init__(parent)
        self.setWindowTitle("Ручные метаданные" if russian else "Manual metadata")
        self.resize(620, 420)
        layout = QFormLayout(self)
        note = QLabel(
            "Пустые поля наследуют данные Steam. Правки сохраняются только для этой игры."
            if russian else "Empty fields inherit Steam data. Edits are specific to this game."
        )
        note.setWordWrap(True)
        note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addRow(note)
        self.description = QPlainTextEdit(current.description)
        self.description.setPlaceholderText(inherited.description)
        layout.addRow("Описание" if russian else "Description", self.description)
        self.fields = {}
        for field, en, ru, limit in (
            ("developers", "Developer", "Разработчик", 400),
            ("publishers", "Publisher", "Издатель", 400),
            ("genres", "Genres", "Жанры", 400),
            ("release_date", "Release date", "Дата выхода", 100),
        ):
            edit = QLineEdit(getattr(current, field))
            edit.setMaxLength(limit)
            edit.setPlaceholderText(getattr(inherited, field))
            self.fields[field] = edit
            layout.addRow(ru if russian else en, edit)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        layout.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
        )
        reset = buttons.addButton(
            "Очистить правки" if russian else "Clear overrides",
            QDialogButtonBox.ButtonRole.ResetRole,
        )
        reset.clicked.connect(self.reset_fields)
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        self.value = None

    def reset_fields(self):
        self.description.clear()
        for field in self.fields.values():
            field.clear()

    def validate(self):
        try:
            self.value = LocalMetadata(
                self.description.toPlainText(),
                **{name: field.text() for name, field in self.fields.items()},
            )
        except (ValueError, TypeError) as error:
            self.error.setText(str(error))
            return
        self.accept()

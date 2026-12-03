"""Read-only rollback history and explicit confirmation widgets."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)


def text(en, ru, russian):
    return ru if russian else en


def value_text(setting, value, russian):
    if setting == "runner" and value is None:
        return text("Global default (inherited)", "Общий Proton (наследуется)", russian)
    if setting == "profile":
        if value is None:
            return text("Default profile (no saved row)", "Профиль по умолчанию (нет записи)", russian)
        return f"{value[0]} | FPS: {value[1] if value[1] is not None else '—'}"
    if setting == "gamemode":
        return text("Enabled", "Включён", russian) if value else text("Disabled", "Выключен", russian)
    return str(value)


class RollbackHistoryDialog(QDialog):
    def __init__(self, parent, rows, russian):
        super().__init__(parent)
        self.rows = rows
        self.russian = russian
        self.setWindowTitle(text("Optimization history", "История оптимизаций", russian))
        self.resize(800, 420)
        layout = QVBoxLayout(self)
        self.entries = QComboBox()
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.note = QLabel(text(
            "Select a change to review. A matching revision is not final eligibility.",
            "Выбери изменение для проверки. Совпадение ревизии не гарантирует возможность отката.",
            russian,
        ))
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        layout.addWidget(self.entries)
        layout.addWidget(self.details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.review = buttons.addButton(
            text("Review rollback…", "Проверить откат…", russian),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.review.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for row in rows:
            self.entries.addItem(
                f"{datetime.fromtimestamp(row['changed']):%Y-%m-%d %H:%M:%S} | "
                f"{row['source']} #{row['id']} | {row['setting']}"
            )
        self.entries.currentIndexChanged.connect(self.render)
        self.render()

    def selected(self):
        index = self.entries.currentIndex()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def render(self, *_args):
        row = self.selected()
        self.review.setEnabled(bool(row and row["rollback_status"] == "review"))
        if row is None:
            self.details.setPlainText(text("No changes yet.", "Изменений пока нет.", self.russian))
            return
        statuses = {
            "review": ("Review available", "Доступна проверка отката"),
            "restored": ("Rolled back", "Откат выполнен"),
            "superseded": ("Setting changed later", "Настройка изменена позднее"),
            "legacy": ("Legacy: no rollback evidence", "Старая запись: нет данных для отката"),
        }
        lines = [
            text(*statuses[row["rollback_status"]], self.russian),
            (f"{row['setting']}: {value_text(row['setting'], row['previous'], self.russian)}"
             f" → {value_text(row['setting'], row['proposed'], self.russian)}"),
            f"{row['scene']} | n={row['pairs']}",
        ]
        if row["rolled_back"] is not None:
            lines.append(datetime.fromtimestamp(row["rolled_back"]).strftime("%Y-%m-%d %H:%M:%S"))
        self.details.setPlainText("\n".join(lines))


def confirm(parent, title, game_title, plan, russian):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    lines = [
        text("Game: ", "Игра: ", russian) + game_title,
        text("Current: ", "Сейчас: ", russian) + value_text(plan.setting, plan.current, russian),
        text("Restore: ", "Восстановить: ", russian) + value_text(plan.setting, plan.restore, russian),
    ]
    if plan.inherited_runner:
        lines.append(text("Current global Proton: ", "Текущий общий Proton: ", russian)
                     + plan.inherited_runner)
    lines.append(text(
        "Restore this setting only? The game is not launched; no prefix files or saves are restored. "
        "A Proton change uses the prefix manager on the next launch.",
        "Восстановить только этот параметр? Игра не запускается; файлы префикса и сохранения "
        "не восстанавливаются. Смена Proton учитывается менеджером при следующем запуске.",
        russian,
    ))
    box.setText("\n\n".join(lines))
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    return box.exec() == QMessageBox.StandardButton.Yes

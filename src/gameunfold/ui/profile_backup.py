"""Private profile backup UI. No automatic import into the running application."""
import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from gameunfold.storage import profile_backup, profile_relocation, profile_restore


class ProfileTask(QThread):
    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.count = None

    def run(self):
        try:
            self.count = self.operation()
        except (OSError, ValueError, RuntimeError, sqlite3.Error, TypeError, KeyError, RecursionError):
            # Private paths, environment values and database errors must not reach UI logs.
            self.count = None


class ProfileProgress(QDialog):
    def __init__(self, operation, ru, parent=None, *, restoring=False):
        super().__init__(parent)
        self.ru = ru
        self.restoring = restoring
        self.setWindowTitle("GameUnfold")
        layout = QVBoxLayout(self)
        self.status = QLabel(self.text("Checking private profile files…", "Проверка приватных файлов…"))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        layout.addWidget(self.progress)
        self.close_button = QPushButton(self.text("Close", "Закрыть"))
        self.close_button.setEnabled(False)
        self.close_button.clicked.connect(self.accept)
        layout.addWidget(self.close_button)
        self.worker = ProfileTask(operation, self)
        self.worker.finished.connect(self.finished_operation)
        self.worker.start()

    def text(self, en, ru):
        return ru if self.ru else en

    def finished_operation(self):
        count = self.worker.count
        self.progress.setRange(0, 1)
        self.progress.setValue(int(count is not None))
        if count is None and self.restoring:
            self.status.setText(self.text(
                "Restore failed. If recovery is incomplete, startup is blocked until rollback. "
                "Preserve the safety backup; see GU-042 instructions.",
                "Восстановление не удалось. При незавершённом откате запуск заблокирован. "
                "Сохрани страховочную копию; см. инструкцию GU-042.",
            ))
        elif count is None:
            self.status.setText(self.text(
                "Operation refused. Check file integrity, available space and destination.",
                "Операция отклонена. Проверь целостность файлов, свободное место и каталог назначения.",
            ))
        elif self.restoring:
            self.status.setText(self.text(
                f"Restored: {count} files. Launch trust reset. Restart GameUnfold manually.",
                f"Восстановлено: {count} файлов. Доверие запуска сброшено. Запусти GameUnfold заново.",
            ))
        else:
            self.status.setText(self.text(
                f"Completed: {count} private profile files. Active profile unchanged.",
                f"Готово: {count} приватных файлов профиля. Рабочий профиль не изменён.",
            ))
        self.close_button.setEnabled(True)

    def reject(self):
        if self.close_button.isEnabled():
            super().reject()

    def closeEvent(self, event):
        if not self.close_button.isEnabled():
            event.ignore()
        else:
            super().closeEvent(event)


def run_operation(operation, ru, parent=None, *, restoring=False):
    dialog = ProfileProgress(operation, ru, parent, restoring=restoring)
    dialog.exec()
    dialog.worker.wait()
    return dialog.worker.count


class ProfileBackupPanel(QFrame):
    def __init__(self, paths, request_export, *, export_available=True, request_restore=None):
        super().__init__()
        self.paths = paths
        self.request_export = request_export
        self.request_restore = request_restore
        self.export_available = export_available
        self.ru = False
        self.setObjectName("dashboardPanel")
        layout = QVBoxLayout(self)
        self.heading = QLabel()
        self.heading.setObjectName("sectionHeading")
        self.hint = QLabel()
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setWordWrap(True)
        layout.addWidget(self.heading)
        layout.addWidget(self.hint)
        self.export_button = QPushButton()
        self.verify_button = QPushButton()
        self.stage_button = QPushButton()
        self.relocate_button = QPushButton()
        self.restore_button = QPushButton()
        self.restore_button.setEnabled(request_restore is not None)
        for button in (self.export_button, self.verify_button, self.stage_button,
                       self.relocate_button, self.restore_button):
            layout.addWidget(button)
        self.export_button.clicked.connect(self.export_profile)
        self.verify_button.clicked.connect(self.verify_profile)
        self.stage_button.clicked.connect(self.stage_profile)
        self.relocate_button.clicked.connect(self.relocate_profile)
        self.restore_button.clicked.connect(self.restore_profile)
        self.export_button.setEnabled(export_available)
        self.set_language(False)

    def text(self, en, ru):
        return ru if self.ru else en

    def set_language(self, ru):
        self.ru = ru
        self.heading.setText(self.text("Library and settings backup", "Копия библиотеки и настроек"))
        self.hint.setText(self.text(
            "Private files, including launch settings. Games, saves, prefixes and artwork are not copied. "
            "Export closes this launcher; close other profile writers first. Recovery only prepares a "
            "separate directory; explicit restore exits first and saves a safety copy. No encryption.",
            "Приватные файлы, включая настройки запуска. Игры, сохранения, префиксы и обложки "
            "не копируются. Экспорт закрывает этот лаунчер; сначала закрой другие экземпляры. "
            "Подготовка создаёт отдельный каталог; явное восстановление закрывает лаунчер "
            "и сохраняет страховочную копию. Без шифрования.",
        ))
        self.export_button.setText(self.text("Create backup and exit", "Создать копию и выйти"))
        self.verify_button.setText(self.text("Verify backup", "Проверить копию"))
        self.stage_button.setText(self.text("Prepare recovery", "Подготовить восстановление"))
        self.relocate_button.setText(self.text("Relocate game paths", "Перенести пути к играм"))
        self.restore_button.setText(self.text("Restore profile and exit", "Восстановить профиль и выйти"))
        for button in (self.export_button, self.verify_button, self.stage_button,
                       self.relocate_button, self.restore_button):
            button.setAccessibleName(button.text())

    def choose_destination(self):
        parent = QFileDialog.getExistingDirectory(
            self, self.text("Choose parent directory", "Выбери родительский каталог"),
        )
        if not parent:
            return None
        name, ok = QInputDialog.getText(
            self, self.text("New directory", "Новый каталог"),
            self.text("Directory name (must not exist)", "Имя нового каталога"),
            text="GameUnfold-profile",
        )
        if not ok:
            return None
        name = name.strip()
        if not name or name in {".", ".."} or "/" in name or "\\" in name:
            self.warn_destination()
            return None
        target = Path(parent) / name
        if target.exists() or target.is_symlink() or any(
            target.resolve().is_relative_to(path.resolve())
            for path in (self.paths.data, self.paths.config)
        ):
            self.warn_destination()
            return None
        return target

    def warn_destination(self):
        QMessageBox.warning(self, "GameUnfold", self.text(
            "Choose a new directory outside the active profile.",
            "Выбери новый каталог вне действующего профиля.",
        ))

    def choose_source(self):
        source = QFileDialog.getExistingDirectory(
            self, self.text("Choose backup directory", "Выбери каталог резервной копии"),
        )
        return Path(source) if source else None

    def export_profile(self):
        if not self.export_available:
            return
        target = self.choose_destination()
        if target is None:
            return
        if QMessageBox.question(
            self, "GameUnfold", self.text(
                "Close all other GameUnfold instances and profile writers first. "
                "Exit this launcher and create a private, unencrypted copy?",
                "Сначала закрой другие экземпляры GameUnfold и процессы записи профиля. "
                "Выйти из лаунчера и создать приватную незашифрованную копию?",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.request_export(target)

    def verify_profile(self):
        source = self.choose_source()
        if source is not None:
            run_operation(lambda: len(profile_backup.verify(source)["files"]), self.ru, self)

    def stage_profile(self):
        source = self.choose_source()
        if source is None:
            return
        target = self.choose_destination()
        if target is None:
            return
        protected = (self.paths.config, self.paths.data)
        run_operation(lambda: profile_backup.recover(source, target, protected), self.ru, self)


    def review_relocation(self, review):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.text("Review path relocation", "Проверка переноса путей"))
        layout = QVBoxLayout(dialog)
        note = QLabel(self.text(
            "Only valid mapped EXE paths will change. Other paths and missing targets stay unchanged. "
            "The original backup remains intact. Review paths, settings and launch trust before use.",
            "Изменятся только найденные EXE по указанному соответствию. Остальные пути и отсутствующие "
            "файлы останутся без изменений. Исходная копия сохранится. Перед использованием проверь "
            "пути, настройки и доверие запуска.",
        ))
        note.setWordWrap(True)
        layout.addWidget(note)
        report = QPlainTextEdit()
        report.setReadOnly(True)
        labels = {
            "REMAP": ("Remap", "Перенос"),
            "TARGET_MISSING": ("Target missing", "Файл отсутствует"),
            "TARGET_INVALID": ("Invalid target", "Некорректный файл"),
            "OUTSIDE_ROOT": ("Outside root", "За пределами каталога"),
            "UNCHANGED_PRESENT": ("Unchanged / present", "Без изменений / найден"),
            "UNCHANGED_MISSING": ("Unchanged / missing", "Без изменений / отсутствует"),
            "INVALID_PATH": ("Invalid path", "Некорректный путь"),
            "REVIEW_PRESENT": ("Review / present", "Проверить / найден"),
            "REVIEW_MISSING": ("Review / missing", "Проверить / отсутствует"),
            "CONFLICT": ("Conflicting executable", "Конфликт EXE"),
        }
        report.setPlainText("\n\n".join(
            f"{r.title} · {r.field} · {self.text(*labels[r.status])}\n"
            f"{r.previous}" + (f"\n→ {r.proposed}" if r.proposed != r.previous else "")
            for r in review.rows
        ))
        layout.addWidget(report, 1)
        apply = QPushButton(self.text("Prepare relocated copy", "Подготовить перенесённую копию"))
        apply.setEnabled(any(r.status == "REMAP" for r in review.rows)
                         and not any(r.status == "CONFLICT" for r in review.rows))
        apply.clicked.connect(dialog.accept)
        layout.addWidget(apply)
        cancel = QPushButton(self.text("Cancel", "Отмена"))
        cancel.clicked.connect(dialog.reject)
        layout.addWidget(cancel)
        cancel.setFocus()
        dialog.resize(640, 480)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def relocate_profile(self):
        source = self.choose_source()
        if source is None:
            return
        old, ok = QInputDialog.getText(
            self, self.text("Previous game root", "Старый каталог игр"),
            self.text("Absolute path on the previous computer", "Абсолютный путь на прежнем ПК"),
        )
        if not ok or not old.strip():
            return
        new = QFileDialog.getExistingDirectory(
            self, self.text("New game root", "Новый каталог игр"),
        )
        if not new:
            return
        result = []

        def inspect():
            review = profile_relocation.inspect(source, old.strip(), new)
            result.append(review)
            return len(review.rows)

        if run_operation(inspect, self.ru, self) is None or not result:
            return
        review = result[0]
        if not self.review_relocation(review):
            return
        target = self.choose_destination()
        if target is not None:
            protected = (self.paths.config, self.paths.data)
            run_operation(lambda: profile_relocation.relocate(source, target, review, protected),
                          self.ru, self)


    def restore_profile(self):
        if self.request_restore is None:
            return
        source = self.choose_source()
        if source is None:
            return
        pins = []

        def inspect():
            pins.append(profile_restore.manifest_pin(source))
            return len(profile_backup.manifest(source)["files"])

        if run_operation(inspect, self.ru, self) is None or not pins:
            return
        safety = self.choose_destination()
        if safety is None:
            return
        if QMessageBox.question(
            self, "GameUnfold", self.text(
                "Restore this trusted backup after closing the launcher? Existing library and settings "
                "will be replaced, including removal of optional files absent from the backup. "
                "A safety copy is mandatory. Launch trust will be reset. Review machine-specific "
                "paths and close all other profile writers first. Games, prefixes and saves stay intact.",
                "Восстановить эту доверенную копию после выхода? Библиотека и настройки будут "
                "заменены, включая удаление необязательных файлов, отсутствующих в копии. "
                "Страховочная копия обязательна. Доверие запуска будет сброшено. Проверь пути "
                "для этого ПК и закрой остальные процессы записи. Игры, префиксы и сохранения не меняются.",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.request_restore(source, safety, pins[0])

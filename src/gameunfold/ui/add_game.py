"""Explicit, reversible source wizard; execution remains in existing workflows."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gameunfold.downloads.source import detect_source
from gameunfold.ui.page_layout import fit_dialog, scrollable_layout

SOURCES = (
    ("exe", "Choose game file (.exe)", "Выбрать файл игры (.exe)"),
    ("folder", "Choose game folder", "Выбрать папку игры"),
    ("installer", "Install from setup files", "Установить из установочных файлов"),
    ("archive", "Open archive or disc image", "Открыть архив или образ диска"),
    ("download", "Use a completed download", "Использовать готовую загрузку"),
    ("steam", "Find my Steam games", "Найти мои игры Steam"),
)

SOURCE_GROUPS = (
    (("I already have a game", "У меня уже есть игра"),
     ("Add an existing game without reinstalling it.", "Добавить игру без повторной установки."),
     ("exe", "folder")),
    (("I want to install a game", "Хочу установить игру"),
     ("Review setup files or unpack an archive first.", "Проверить установочные файлы или распаковать архив."),
     ("installer", "archive")),
    (("From another source", "Из другого источника"),
     ("Use an existing download or Steam installation.", "Использовать готовую загрузку или игру Steam."),
     ("download", "steam")),
)

NEXT_LABELS = {
    "exe": ("Choose game file", "Выбрать файл игры"),
    "folder": ("Choose game folder", "Выбрать папку игры"),
    "installer": ("Review setup files", "Проверить установочные файлы"),
    "archive": ("Review archive", "Проверить архив"),
    "download": ("Open downloads", "Открыть загрузки"),
    "steam": ("Open Steam", "Открыть Steam"),
}

ROUTES = {
    "steam": (
        ("Open Steam discovery", "Открыть поиск Steam"),
        ("Scan installed applications", "Найти установленные приложения"),
        ("Review results (read only)", "Просмотреть результаты (только чтение)"),
    ),
    "exe": (
        ("Select the game EXE", "Выбрать EXE игры"),
        ("Review title and launch settings", "Проверить название и параметры запуска"),
        ("Save to library", "Сохранить в библиотеку"),
    ),
    "folder": (
        ("Select the installed game folder", "Выбрать папку установленной игры"),
        ("Scan and choose the main EXE", "Найти и выбрать основной EXE"),
        ("Review and save to library", "Проверить и сохранить в библиотеку"),
    ),
    "installer": (
        ("Select the distribution folder", "Выбрать папку дистрибутива"),
        ("Analyze and review installation options", "Проанализировать варианты установки"),
        ("Confirm installation separately", "Отдельно подтвердить установку"),
    ),
    "archive": (
        ("Select archive volumes and destination", "Выбрать тома архива и каталог назначения"),
        ("Inspect and extract", "Проверить и распаковать"),
        ("Review extracted content", "Проверить распакованное содержимое"),
    ),
    "download": (
        ("Select a completed download", "Выбрать завершённую загрузку"),
        ("Review downloaded content", "Проверить содержимое загрузки"),
        ("Confirm the next operation separately", "Отдельно подтвердить дальнейшую операцию"),
    ),
}


class AddGameDialog(QDialog):
    def __init__(self, parent, ru):
        super().__init__(parent)
        self.ru = ru
        self.source = None
        self.source_path = None
        self.setWindowTitle(self.tr_text("Add game", "Добавить игру"))
        layout = QVBoxLayout(self)
        self.step_label = QLabel()
        layout.addWidget(self.step_label)
        self.step_title = QLabel()
        self.step_title.setObjectName("sectionHeading")
        layout.addWidget(self.step_title)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        source_page = QWidget()
        source_layout = QVBoxLayout(source_page)
        note = QLabel(self.tr_text(
            "Choose what you want to do, or select a file if you are unsure.",
            "Выбери, что хочешь сделать, или укажи файл, если не уверен.",
        ))
        note.setWordWrap(True)
        source_layout.addWidget(note)
        self.detect_button = QPushButton(self.tr_text("Not sure? Choose a file…", "Не уверен? Выбрать файл…"))
        self.detect_button.setProperty("primaryAction", True)
        self.detect_button.clicked.connect(self.choose_file)
        source_layout.addWidget(self.detect_button)
        self.detect_status = QLabel()
        self.detect_status.setTextFormat(Qt.TextFormat.PlainText)
        self.detect_status.setWordWrap(True)
        source_layout.addWidget(self.detect_status)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        source_layout.addWidget(scroll, 1)
        panel = QWidget()
        scroll.setWidget(panel)
        groups = QVBoxLayout(panel)
        groups.setContentsMargins(0, 0, 4, 0)
        groups.setSpacing(8)
        self.buttons = {}
        self.source_cards = []
        labels = {key: self.tr_text(en, ru) for key, en, ru in SOURCES}
        for title, description, keys in SOURCE_GROUPS:
            card = QFrame()
            card.setObjectName("toolCard")
            column = QVBoxLayout(card)
            column.setContentsMargins(12, 10, 12, 10)
            heading = QLabel(self.tr_text(*title))
            heading.setObjectName("sectionHeading")
            column.addWidget(heading)
            hint = QLabel(self.tr_text(*description))
            hint.setWordWrap(True)
            column.addWidget(hint)
            for key in keys:
                button = QPushButton(labels[key])
                button.clicked.connect(lambda _checked=False, value=key: self.choose(value))
                column.addWidget(button)
                self.buttons[key] = button
            groups.addWidget(card)
            self.source_cards.append(card)
        groups.addStretch(1)
        self.pages.addWidget(source_page)
        review_page = QWidget()
        self.review_scroll, review_layout = scrollable_layout(review_page)
        self.source_label = QLabel()
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.source_label.setWordWrap(True)
        review_layout.addWidget(self.source_label)
        self.plan = QLabel()
        self.plan.setTextFormat(Qt.TextFormat.PlainText)
        self.plan.setWordWrap(True)
        review_layout.addWidget(self.plan)
        self.notice = QLabel(self.tr_text(
            "Nothing is installed or launched by this wizard. Review and confirm those actions separately.",
            "Мастер ничего не устанавливает и не запускает. Эти действия нужно проверить и подтвердить отдельно.",
        ))
        self.notice.setWordWrap(True)
        review_layout.addWidget(self.notice)
        review_layout.addStretch()
        self.pages.addWidget(review_page)
        navigation = QHBoxLayout()
        self.back = QPushButton(self.tr_text("Back", "Назад"))
        self.back.clicked.connect(self.previous)
        navigation.addWidget(self.back)
        navigation.addStretch()
        self.next_button = QPushButton(self.tr_text("Continue", "Продолжить"))
        self.next_button.setProperty("primaryAction", True)
        self.next_button.clicked.connect(self.continue_workflow)
        navigation.addWidget(self.next_button)
        self.cancel_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.cancel_buttons.rejected.connect(self.reject)
        navigation.addWidget(self.cancel_buttons)
        layout.addLayout(navigation)
        self.show_step(0)
        fit_dialog(self, 620, 580)

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def show_step(self, index):
        self.pages.setCurrentIndex(index)
        self.step_label.setText(self.tr_text(
            f"Step {index + 1} of 2", f"Шаг {index + 1} из 2",
        ))
        self.step_title.setText(self.tr_text(
            "Where is your game?" if index == 0 else "What happens next?",
            "Где находится твоя игра?" if index == 0 else "Что будет дальше?",
        ))
        self.back.setEnabled(index == 1)
        self.next_button.setVisible(index == 1)
        self.next_button.setEnabled(index == 1 and self.source in ROUTES)
        self.next_button.setText(self.tr_text(*NEXT_LABELS.get(
            self.source, ("Continue", "Продолжить"),
        )))

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, self.detect_button.text(), "", "All files (*)")
        if path:
            self.detect_file(path)

    def detect_file(self, path):
        try:
            route, detail = detect_source(path)
        except (OSError, ValueError) as error:
            self.detect_status.setText(str(error))
            return
        if route is None:
            self.detect_status.setText(self.tr_text(
                "Unknown or unsupported source. Choose manually after review.",
                "Неизвестный или неподдерживаемый источник. Проверь и выбери вручную.",
            ) + " " + detail)
            return
        self.choose(route)
        self.source_path = str(path)
        self.source_label.setText(self.source_label.text() + "\n" + str(path) + "\n" + detail)
        if route == "exe":
            self.next_button.setText(self.tr_text("Review game", "Проверить игру"))

    def choose(self, source):
        if source not in ROUTES:
            return
        self.detect_status.clear()
        self.source_path = None
        self.source = source
        self.source_label.setText(next(
            self.tr_text(en, ru) for key, en, ru in SOURCES if key == source
        ))
        self.plan.setText("\n".join(
            f"{index}. {self.tr_text(en, ru)}"
            for index, (en, ru) in enumerate(ROUTES[source], 1)
        ))
        self.show_step(1)

    def previous(self):
        self.source = None
        self.source_path = None
        self.detect_status.clear()
        self.source_label.clear()
        self.plan.clear()
        self.show_step(0)

    def continue_workflow(self):
        if self.pages.currentIndex() == 1 and self.source in ROUTES:
            self.accept()

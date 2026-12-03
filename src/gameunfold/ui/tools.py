"""Entry point for optional technical tools; no probes run on opening this page."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

TOOLS = (
    ("proton", "Proton versions", "Версии Proton",
     "Install and manage compatibility versions for Windows games.",
     "Установка и управление версиями совместимости для Windows-игр."),
    ("prefixes", "Game environments", "Игровые окружения",
     "Manage game prefixes, dependencies and backups.",
     "Управление префиксами игр, зависимостями и резервными копиями."),
    ("hardware", "Hardware", "Оборудование",
     "Inspect CPU, memory, system and detected GPUs.",
     "Просмотр процессора, памяти, системы и обнаруженных GPU."),
    ("diagnostics", "Diagnostics", "Диагностика",
     "Check Vulkan, OpenGL, 32-bit libraries and gaming tools.",
     "Проверка Vulkan, OpenGL, 32-битных библиотек и игровых компонентов."),
    ("graphics", "Graphics", "Графика",
     "Review GPU selection and graphics configuration.",
     "Выбор GPU и проверка графической конфигурации."),
    ("launch", "Launch monitor / test", "Монитор запуска / тест",
     "Inspect the current launch, logs or manually test a trusted EXE.",
     "Текущий запуск, журналы или ручная проверка доверенного EXE."),
)


class ToolsPage(QWidget):
    def __init__(self, navigate):
        super().__init__()
        layout = QVBoxLayout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        layout.addWidget(self.heading)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(scroll, 1)
        panel = QWidget()
        scroll.setWidget(panel)
        cards = QVBoxLayout(panel)
        cards.setContentsMargins(0, 0, 4, 0)
        cards.setSpacing(10)
        self.entries = {}
        self.cards = {}
        self.titles = {}
        for key, *_ in TOOLS:
            card = QFrame()
            card.setObjectName("toolCard")
            column = QVBoxLayout(card)
            column.setContentsMargins(16, 12, 16, 12)
            title = QLabel()
            title.setObjectName("sectionHeading")
            title.setTextFormat(Qt.TextFormat.PlainText)
            description = QLabel()
            description.setObjectName("toolDescription")
            description.setTextFormat(Qt.TextFormat.PlainText)
            description.setWordWrap(True)
            button = QPushButton()
            button.clicked.connect(lambda _checked=False, page=key: navigate(page))
            column.addWidget(title)
            column.addWidget(description)
            column.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
            cards.addWidget(card)
            self.entries[key] = (button, description)
            self.cards[key] = card
            self.titles[key] = title
        cards.addStretch(1)
        self.set_language(False)

    def set_language(self, ru):
        self.heading.setText("Инструменты" if ru else "Tools")
        self.note.setText(
            "Дополнительные проверки и настройки. Выбери нужный инструмент."
            if ru else "Optional checks and configuration. Choose a tool."
        )
        for key, en, russian, desc, desc_ru in TOOLS:
            button, label = self.entries[key]
            title = russian if ru else en
            self.titles[key].setText(title)
            button.setText(("Открыть: " if ru else "Open: ") + title)
            label.setText(desc_ru if ru else desc)

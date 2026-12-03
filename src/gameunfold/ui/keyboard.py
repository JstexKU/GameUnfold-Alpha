"""Local on-screen keyboard with explicit apply and no system input injection."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from gameunfold.ui.icons import outline_icon
from gameunfold.ui.page_layout import fit_dialog, scrollable_layout

LAYOUTS = {
    "en": ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"),
    "ru": ("1234567890", "йцукенгшщзхъ", "фывапролджэ", "ячсмитьбюё"),
}
SYMBOLS = (
    ("1234567890", "-/:;()$&@\"", "", ".,?!'"),
    ("[]{}#%^*+=", "_\\|~<>₽€£·", "", ".,?!'\x60"),
)
ACTION_NAME = "gameunfoldScreenKeyboard"
KEY_STYLE = """
QPushButton[keyboardKey="true"] {
    font-size: 19px;
    padding: 5px 3px;
    min-height: 38px;
}
"""


class ScreenKeyboard(QDialog):
    def __init__(self, owner, text, maximum, ru):
        super().__init__(owner)
        self.ru = ru
        self.language = "ru" if ru else "en"
        self.symbol_page = 0
        self.shifted = False
        self.setWindowTitle("Экранная клавиатура" if ru else "On-screen keyboard")
        self.setStyleSheet(KEY_STYLE)
        layout = QVBoxLayout(self)
        edit_row = QHBoxLayout()
        self.draft = QLineEdit()
        self.draft.setMaxLength(maximum)
        self.draft.setText(text)
        self.draft.setCursorPosition(len(text))
        self.draft.setAccessibleName("Редактируемый текст" if ru else "Draft text")
        self.draft.returnPressed.connect(self.accept)
        edit_row.addWidget(self.draft, 1)
        self.key_buttons = []
        self.left_button = self.key("←", lambda: self.draft.cursorBackward(False), edit_row)
        self.right_button = self.key("→", lambda: self.draft.cursorForward(False), edit_row)
        self.delete_button = self.key("Del", self.draft.del_, edit_row)
        self.left_button.setAccessibleName("Курсор влево" if ru else "Cursor left")
        self.right_button.setAccessibleName("Курсор вправо" if ru else "Cursor right")
        self.delete_button.setAccessibleName("Удалить следующий символ" if ru else "Delete")
        self.close_button = self.key("×", self.reject, edit_row, draft=False)
        self.close_button.setAccessibleName("Отменить ввод" if ru else "Cancel input")
        for button in (self.left_button, self.right_button, self.delete_button, self.close_button):
            button.setToolTip(button.accessibleName())
            button.setMinimumWidth(42)
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        layout.addLayout(edit_row)

        keys = QWidget()
        self.key_scroll, self.rows = scrollable_layout(keys)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        layout.addWidget(keys, 1)
        self.character_rows = []
        self.row_widgets = []
        for row in range(4):
            panel = QWidget()
            line = QHBoxLayout(panel)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            self.rows.addWidget(panel, 1)
            self.row_widgets.append(panel)
            if row == 3:
                self.shift_button = self.key("⇧", self.toggle_shift, line, stretch=2)
                self.last_character_row = line
            buttons = []
            for _ in range(12):
                button = self.make_key("")
                button.clicked.connect(
                    lambda _checked=False, b=button: self.draft.insert(b.property("character")),
                )
                line.addWidget(button, 1)
                self.key_buttons.append(button)
                buttons.append(button)
            self.character_rows.append(buttons)
            if row == 3:
                self.backspace_button = self.key("⌫", self.draft.backspace, line, stretch=2)
                self.backspace_button.setAccessibleName("Удалить предыдущий символ" if ru else "Backspace")
                self.backspace_button.setToolTip(self.backspace_button.accessibleName())

        self.bottom_row = QHBoxLayout()
        self.symbol_button = self.key("123", self.switch_symbols, self.bottom_row, stretch=2)
        self.layout_button = self.key("", self.switch_language, self.bottom_row, stretch=2)
        self.layout_button.setIcon(outline_icon("globe", self.palette()))
        self.comma_button = self.key(",", lambda: self.draft.insert(","), self.bottom_row, stretch=2)
        self.space_button = self.key("", lambda: self.draft.insert(" "), self.bottom_row, stretch=10)
        self.space_button.setMinimumWidth(100)
        self.period_button = self.key(".", lambda: self.draft.insert("."), self.bottom_row, stretch=2)
        self.enter_button = self.key("↵", self.accept, self.bottom_row, stretch=4, draft=False)
        self.enter_button.setProperty("primaryAction", True)
        self.enter_button.setAccessibleName("Вставить текст и закрыть" if ru else "Apply text and close")
        self.enter_button.setToolTip(self.enter_button.accessibleName())
        layout.addLayout(self.bottom_row)
        self.render_keys()
        fit_dialog(self, 840, 490)

    @staticmethod
    def make_key(label):
        button = QPushButton(label)
        button.setProperty("keyboardKey", True)
        button.setAutoDefault(False)
        button.setMinimumSize(30, 44)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        return button

    def key(self, label, callback, layout, *, stretch=1, draft=True):
        button = self.make_key(label)
        button.clicked.connect(lambda _checked=False: callback())
        layout.addWidget(button, stretch)
        if draft:
            self.key_buttons.append(button)
        return button

    def switch_language(self):
        self.language = "ru" if self.language == "en" else "en"
        self.shifted = False
        self.render_keys()

    def switch_symbols(self):
        self.symbol_page = 0 if self.symbol_page else 1
        self.shifted = False
        self.render_keys()

    def toggle_shift(self):
        if self.symbol_page:
            self.symbol_page = 2 if self.symbol_page == 1 else 1
        else:
            self.shifted = not self.shifted
        self.render_keys()

    def render_keys(self):
        rows = SYMBOLS[self.symbol_page - 1] if self.symbol_page else LAYOUTS[self.language]
        for panel, buttons, chars in zip(self.row_widgets, self.character_rows, rows, strict=True):
            panel.setVisible(bool(chars))
            for i, button in enumerate(buttons):
                button.setVisible(i < len(chars))
                if i < len(chars):
                    char = chars[i].upper() if self.shifted else chars[i]
                    button.setProperty("character", char)
                    # QPushButton treats ampersands as mnemonic markers.
                    button.setText(char.replace("&", "&&"))
                    button.setAccessibleName(char)
        if self.symbol_page:
            self.shift_button.setText("#+=" if self.symbol_page == 1 else "123")
            self.shift_button.setAccessibleName(
                "Следующая страница символов" if self.ru else "Switch symbol page",
            )
        else:
            self.shift_button.setText("⇧")
            self.shift_button.setAccessibleName(
                ("Верхний регистр включён" if self.shifted else "Верхний регистр выключен")
                if self.ru else ("Shift on" if self.shifted else "Shift off"),
            )
        self.shift_button.setToolTip(self.shift_button.accessibleName())
        self.shift_button.setProperty("primaryAction", self.shifted)
        self.shift_button.style().unpolish(self.shift_button)
        self.shift_button.style().polish(self.shift_button)
        self.symbol_button.setText("ABC" if self.symbol_page else "123")
        self.symbol_button.setAccessibleName(
            "Буквы" if self.ru and self.symbol_page else
            "Символы" if self.ru else "Letters" if self.symbol_page else "Symbols",
        )
        language = "Русский" if self.language == "ru" else "English"
        self.space_button.setText(language)
        self.space_button.setAccessibleName("Пробел" if self.ru else "Space")
        self.layout_button.setAccessibleName(
            ("Переключить язык: " if self.ru else "Switch language: ") + language,
        )
        self.layout_button.setToolTip(self.layout_button.accessibleName())


class KeyboardAccess(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.enabled = False
        self.dialog = None

    def owns(self, field):
        parent = field
        while parent is not None:
            if isinstance(parent, ScreenKeyboard):
                return False
            if parent is self.window:
                return True
            parent = parent.parentWidget()
        return False

    def eligible(self, field):
        if not isinstance(field, QLineEdit) or not self.owns(field):
            return False
        return (
            field.isVisible() and field.isEnabled() and not field.isReadOnly()
            and field.echoMode() == QLineEdit.EchoMode.Normal
            and not field.inputMask() and field.validator() is None
            and not isinstance(field.parentWidget(), QAbstractSpinBox)
        )

    def set_enabled(self, enabled):
        if self.enabled == enabled:
            return
        self.enabled = enabled
        app = QApplication.instance()
        if enabled:
            app.installEventFilter(self)
            focus = app.focusWidget()
            if self.eligible(focus):
                self.add_action(focus)
        else:
            app.removeEventFilter(self)
            if self.dialog is not None:
                self.dialog.reject()
            for field in self.window.findChildren(QLineEdit):
                action = field.findChild(QAction, ACTION_NAME)
                if action is not None:
                    field.removeAction(action)
                    action.deleteLater()

    def add_action(self, field):
        action = field.findChild(QAction, ACTION_NAME)
        if action is None:
            action = QAction(field)
            action.setObjectName(ACTION_NAME)
            action.triggered.connect(lambda: self.open_for(field))
            field.addAction(action, QLineEdit.ActionPosition.TrailingPosition)
        action.setIcon(outline_icon("keyboard", field.palette()))
        action.setText(self.window.theme_text("On-screen keyboard", "Экранная клавиатура"))
        action.setToolTip(action.text())

    def eventFilter(self, watched, event):
        if not self.enabled:
            return False
        if (event.type() in (QEvent.Type.FocusIn, QEvent.Type.PaletteChange)
                and self.eligible(watched)):
            self.add_action(watched)
        if (event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_F8
                and self.eligible(watched)):
            return self.open_for(watched)
        return False

    def open_for(self, field):
        if not self.enabled or self.dialog is not None or not self.eligible(field):
            return False
        if QApplication.activeWindow() is not field.window() or QApplication.activePopupWidget():
            return False
        original = field.text()
        dialog = ScreenKeyboard(field.window(), original, field.maxLength(),
                                self.window.language.currentData() == "ru")
        self.dialog = dialog

        def finished(result):
            self.dialog = None
            if isValid(field) and self.eligible(field):
                if result == QDialog.DialogCode.Accepted and field.text() == original:
                    field.selectAll()
                    field.insert(dialog.draft.text())
                field.setFocus(Qt.FocusReason.OtherFocusReason)
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()
        dialog.draft.setFocus()
        return True

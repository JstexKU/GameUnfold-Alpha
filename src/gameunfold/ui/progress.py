"""Progress bars with a separate numeric label."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QWidget


class ProgressDisplay(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.label = QLabel("0%")
        self.label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.label.setMinimumWidth(self.label.fontMetrics().horizontalAdvance("100.0% *") + 8)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 1, 3, 1)
        layout.setSpacing(5)
        layout.addWidget(self.bar, 1)
        layout.addWidget(self.label)

    def setRange(self, minimum, maximum):
        self.bar.setRange(minimum, maximum)
        self.update_label()

    def setValue(self, value):
        self.bar.setValue(value)
        self.update_label()

    def update_label(self):
        span = self.bar.maximum() - self.bar.minimum()
        if span <= 0:
            self.set_label("…")
        else:
            percent = max(0, (self.bar.value() - self.bar.minimum()) * 100 / span)
            self.set_label(f"{percent:.0f}%")

    def set_label(self, text):
        self.label.setText(text)
        self.setAccessibleName(text)

    def format(self):
        return self.label.text()

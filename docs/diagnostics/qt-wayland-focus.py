"""Manual Qt-only focus reproduction; no GameUnfold imports, profiles or game launch."""
import sys

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import qVersion
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def describe(widget):
    # Never log input, window titles, object names or paths.
    return type(widget).__name__ if widget is not None else "none"


def main():
    app = QApplication(sys.argv)
    print(f"PySide6={pyside_version} Qt={qVersion()} platform={app.platformName()}", flush=True)
    app.focusChanged.connect(
        lambda old, new: print(f"focus: {describe(old)} -> {describe(new)}", flush=True),
    )
    window = QWidget()
    window.setWindowTitle("Qt-only focus probe")
    layout = QVBoxLayout(window)
    layout.addWidget(QLabel("Use dummy text only. Switch fields, open/close dialog, Alt+Tab."))
    layout.addWidget(QLineEdit())
    layout.addWidget(QLineEdit())
    combo = QComboBox()
    combo.addItems(["First", "Second"])
    layout.addWidget(combo)
    button = QPushButton("Open text dialog")
    layout.addWidget(button)
    dialog = QDialog(window)
    dialog.setWindowTitle("Qt-only dialog")
    inner = QVBoxLayout(dialog)
    inner.addWidget(QLineEdit())
    close = QPushButton("Close")
    inner.addWidget(close)
    close.clicked.connect(dialog.accept)
    button.clicked.connect(dialog.open)
    window.resize(480, 200)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

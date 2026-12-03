"""Shared scrollable technical page layout; preserve the outer widget identity."""
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget


def scrollable_layout(page):
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    body = QWidget()
    layout = QVBoxLayout(body)
    scroll.setWidget(body)
    outer.addWidget(scroll)
    return scroll, layout


def fit_dialog(dialog, width, height):
    """Bound the initial client size to available screen and visible owner.

    Scrollable dialog bodies absorb overflow; retain ordinary window-manager
    controls and never force a fullscreen or maximum size.
    """
    screen = dialog.screen()
    available = screen.availableGeometry().size() if screen is not None else None
    parent = dialog.parentWidget()
    owner = parent.window() if parent is not None else None
    if available is not None:
        width = min(width, max(240, available.width() - 48))
        height = min(height, max(200, available.height() - 64))
    if owner is not None and owner.isVisible():
        width = min(width, max(240, owner.width() - 32))
        height = min(height, max(200, owner.height() - 32))
    dialog.resize(width, height)

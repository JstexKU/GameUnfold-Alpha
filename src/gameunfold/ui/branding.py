"""Shared scalable brand artwork and compact navigation presentation."""
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def application_icon():
    return QIcon(str(ASSETS / "gameunfold.svg"))


def brand_pixmap(compact, device_ratio=1.0):
    # Both sidebar layouts use the same transparent GU monogram.
    name = "compact.svg"
    width, height = (52, 24) if compact else (48, 22)
    image = QPixmap(round(width * device_ratio), round(height * device_ratio))
    image.setDevicePixelRatio(device_ratio)
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(str(ASSETS / name))
    painter = QPainter(image)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    return image


class NavigationDelegate(QStyledItemDelegate):
    """Keep native list selection/focus behavior, but center compact decorations."""

    def __init__(self, parent):
        super().__init__(parent)
        self.compact = False

    @staticmethod
    def icon_rect(rect, size):
        return QStyle.alignedRect(
            Qt.LayoutDirection.LeftToRight, Qt.AlignmentFlag.AlignCenter, size, rect,
        )

    def sizeHint(self, option, index):
        if self.compact and index.data(Qt.ItemDataRole.UserRole):
            return QSize(40, 46)
        return super().sizeHint(option, index)

    def paint(self, painter, option, index):
        if not self.compact or not index.data(Qt.ItemDataRole.UserRole):
            super().paint(painter, option, index)
            return
        item = QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        # Copy the model decoration before clearing the style option. PySide may
        # otherwise return a reference to the option's mutable QIcon member.
        icon = QIcon(index.data(Qt.ItemDataRole.DecorationRole))
        item.icon = QIcon()
        item.text = ""
        item.features &= ~(
            QStyleOptionViewItem.ViewItemFeature.HasDecoration
            | QStyleOptionViewItem.ViewItemFeature.HasDisplay
        )
        style = item.widget.style() if item.widget is not None else QApplication.style()
        painter.save()
        try:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, item.widget)
        finally:
            painter.restore()
        if not item.state & QStyle.StateFlag.State_Enabled:
            mode = QIcon.Mode.Disabled
        elif item.state & QStyle.StateFlag.State_Selected:
            mode = QIcon.Mode.Selected
        else:
            mode = QIcon.Mode.Normal
        rect = self.icon_rect(QRect(option.rect), QSize(26, 26))
        icon.paint(painter, rect, Qt.AlignmentFlag.AlignCenter, mode)

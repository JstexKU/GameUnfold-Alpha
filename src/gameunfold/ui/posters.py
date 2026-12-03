"""Theme-aware compact poster cards with keyboard-compatible Qt selection."""
from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from gameunfold.ui.icons import glyph_pixmap, outline_icon

SOURCE_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class PosterDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.data(Qt.ItemDataRole.UserRole) is not None and option.icon.isNull():
            option.icon = outline_icon(
                "steam" if index.data(SOURCE_ROLE) == "Steam" else "game", option.palette,
            )
            option.features |= option.ViewItemFeature.HasDecoration

    def paint(self, painter, option, index):
        if (index.data(Qt.ItemDataRole.UserRole) is None
                or self.parent().viewMode() == QListView.ViewMode.ListMode):
            super().paint(painter, option, index)
            return
        painter.save()
        try:
            self.paint_card(painter, option, index)
        finally:
            painter.restore()

    def paint_card(self, painter, option, index):
        palette = option.palette
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        card = option.rect.adjusted(3, 3, -3, -3)
        painter.setBrush(palette.color(QPalette.ColorRole.Button if hovered else QPalette.ColorRole.Base))
        painter.setPen(QPen(palette.color(
            QPalette.ColorRole.Highlight if selected or focused else QPalette.ColorRole.Mid
        ), 2 if selected or focused else 1))
        painter.drawRoundedRect(QRectF(card), 8, 8)
        source = index.data(SOURCE_ROLE)
        footer = 52 if source else 36
        art = QRect(card.x() + 6, card.y() + 6, card.width() - 12, card.height() - footer)
        if art.width() <= 0 or art.height() <= 0:
            return
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(art), 5, 5)
        painter.save()
        try:
            painter.setClipPath(clip)
            painter.fillRect(art, palette.color(QPalette.ColorRole.Button))
            icon = index.data(Qt.ItemDataRole.DecorationRole)
            if icon is not None and not icon.isNull():
                pixmap = icon.pixmap(art.size())
            else:
                glyph = "steam" if source == "Steam" else "game"
                pixmap = glyph_pixmap(glyph, palette.color(QPalette.ColorRole.WindowText), 48)
            if not pixmap.isNull():
                size = pixmap.deviceIndependentSize().toSize()
                painter.drawPixmap(
                    art.x() + (art.width() - size.width()) // 2,
                    art.y() + (art.height() - size.height()) // 2, pixmap,
                )
        finally:
            painter.restore()
        painter.setPen(palette.color(QPalette.ColorRole.WindowText))
        title = option.fontMetrics.elidedText(
            str(index.data(Qt.ItemDataRole.DisplayRole)).split("\n", 1)[0],
            Qt.TextElideMode.ElideRight, card.width() - 12,
        )
        painter.drawText(QRect(card.x() + 6, art.bottom() + 2, card.width() - 12, 24),
                         Qt.AlignmentFlag.AlignCenter, title)
        if source:
            painter.setPen(palette.color(QPalette.ColorRole.WindowText))
            painter.drawText(
                QRect(card.x() + 6, art.bottom() + 24, card.width() - 12, 18),
                Qt.AlignmentFlag.AlignCenter, str(source),
            )

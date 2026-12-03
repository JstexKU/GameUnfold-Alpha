"""Application-owned outline icons, independent of platform icon themes."""
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Original geometric symbols, all using the same 24-unit grid and stroke.
GLYPHS = {
    "globe": "M12 2 A10 10 0 1 1 12 22 A10 10 0 1 1 12 2 Z "
             "M2 12 H22 M12 2 C5 7 5 17 12 22 C19 17 19 7 12 2 Z",
    "keyboard": "M2 5 H22 V19 H2 Z M5 9 H7 M11 9 H13 M17 9 H19 "
                "M5 12 H7 M11 12 H13 M17 12 H19 M7 16 H17",
    "home": "M3 11 L12 3 L21 11 M5 10 V21 H10 V15 H14 V21 H19 V10",
    "library": "M3 4 H7 V20 H3 Z M10 4 H14 V20 H10 Z M17 5 L20 4 L23 19 L20 20 Z",
    "steam": "M4 14 L9 17 M13 6 A5 5 0 1 1 18 11 A5 5 0 0 1 13 6 Z "
             "M9 13 A4 4 0 1 1 9 21 A4 4 0 0 1 9 13 Z M12 14 L15 10 M13 18 L19 11",
    "downloads": "M12 3 V15 M7 10 L12 15 L17 10 M4 16 V21 H20 V16",
    "installations": "M3 7 L12 3 L21 7 V17 L12 21 L3 17 Z M3 7 L12 12 L21 7 M12 12 V21 M8 5 L17 10",
    "storage": "M5 4 H19 L22 14 V20 H2 V14 Z M2 14 H22 M6 17 H8 M16 17 H18",
    "proton": "M10 3 H14 M11 3 V10 L5 19 Q4 21 7 21 H17 Q20 21 19 19 L13 10 V3 M8 15 H16",
    "prefixes": "M3 7 V5 H10 L12 8 H21 V20 H3 Z M7 12 H17 M7 16 H14",
    "tools": "M4 20 L13 11 M14 4 L17 7 L20 4 Q22 9 18 12 Q15 14 12 12 L5 21 Z",
    "hardware": "M6 6 H18 V18 H6 Z M9 9 H15 V15 H9 Z M9 2 V6 M15 2 V6 "
                "M9 18 V22 M15 18 V22 M2 9 H6 M2 15 H6 M18 9 H22 M18 15 H22",
    "diagnostics": "M3 12 H7 L10 5 L14 19 L17 12 H21 M3 3 H21 V21 H3 Z",
    "graphics": "M3 5 H21 V17 H3 Z M12 17 V21 M7 21 H17 M6 13 L10 9 L13 12 L18 7",
    "launch": "M8 4 L20 12 L8 20 Z",
    "settings": "M5 6 H19 M5 12 H19 M5 18 H19 M9 4 V8 M15 10 V14 M10 16 V20",
    "game": "M7 8 H17 Q20 8 21 12 L22 17 Q22 20 19 19 L15 16 H9 L5 19 Q2 20 2 17 "
            "L3 12 Q4 8 7 8 Z M6 12 H10 M8 10 V14 M15 12 H16 M18 14 H19",
}


def glyph_pixmap(key, color, size):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color.name()}" stroke-width="1.7" '
        f'stroke-linecap="round" stroke-linejoin="round"><path d="{GLYPHS[key]}"/></svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    return pixmap


def outline_icon(key, palette):
    icon = QIcon()
    for mode, group, role in (
        (QIcon.Mode.Normal, QPalette.ColorGroup.Active, QPalette.ColorRole.WindowText),
        (QIcon.Mode.Active, QPalette.ColorGroup.Active, QPalette.ColorRole.WindowText),
        (QIcon.Mode.Selected, QPalette.ColorGroup.Active, QPalette.ColorRole.HighlightedText),
        (QIcon.Mode.Disabled, QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText),
    ):
        for size in (20, 24, 40, 48, 132, 264):
            icon.addPixmap(glyph_pixmap(key, palette.color(group, role), size), mode)
    return icon

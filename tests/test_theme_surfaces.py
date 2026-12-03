from PySide6.QtGui import QPalette

from gameunfold.ui.theme import build_palette, palette_colors, semantic_style


def test_light_and_dark_styles_use_explicit_surface_and_text():
    for mode in ("light", "paper", "dark", "olive"):
        colors = palette_colors(mode, build_palette(mode, QPalette()))
        style = semantic_style(colors)
        assert "QWidget#gameunfoldRoot" in style
        assert "QComboBox QAbstractItemView" in style
        assert f"background-color: {colors['surface']};" in style
        assert f"color: {colors['on_surface']};" in style
        assert f"selection-background-color: {colors['primary']};" in style

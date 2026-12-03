"""Shared palette and modest, palette-aware widget styling."""
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtGui import QColor, QPalette, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gameunfold.ui.theme_image import image_seeds, read_wallpaper

WINDOW_STYLE = """
QListWidget#navigation {
    border: 1px solid transparent;
    background: palette(window);
    outline: 0;
}
QListWidget#navigation:focus {
    border-color: palette(highlight);
}
QListWidget#navigation::item {
    padding: 7px 9px;
    border-radius: 8px;
}
QListWidget#navigation::item:selected {
    background: palette(highlight);
    color: palette(highlighted-text);
}
QListWidget#navigation::item:hover:!selected {
    background: palette(button);
    color: palette(button-text);
}
QFrame#dashboardPanel, QFrame#gameHero, QFrame#toolCard {
    background: palette(base);
    border: 1px solid palette(button);
    border-radius: 10px;
}
QLabel#toolDescription {
    color: palette(text);
}
QLabel#sectionHeading {
    font-size: 16px;
    font-weight: bold;
}
QLabel#gameHeroCover {
    background: palette(button);
    border-radius: 8px;
}
QLabel#gameHeroSource {
    color: palette(text);
    font-weight: bold;
}
QListWidget#dashboardShelf {
    background: palette(window);
    border: 0;
}
QPushButton {
    padding: 7px 12px;
    min-height: 20px;
    border: 1px solid palette(button);
    border-radius: 8px;
    background: palette(button);
    color: palette(button-text);
}
QPushButton:hover:enabled {
    border-color: palette(highlight);
}
QPushButton:pressed:enabled {
    background: palette(base);
}
QPushButton:disabled {
    background: palette(window);
    color: palette(placeholder-text);
    border-color: palette(button);
}
QPushButton:checked:enabled {
    border-color: palette(highlight);
    font-weight: bold;
}
QPushButton:focus {
    border: 1px solid palette(highlight);
}
QPushButton[primaryAction="true"]:enabled {
    background: palette(highlight);
    color: palette(highlighted-text);
    border: 1px solid palette(highlight);
    border-radius: 7px;
    font-weight: bold;
}
QPushButton[primaryAction="true"]:focus {
    border: 2px solid palette(text);
}
QPushButton[primaryAction="true"]:hover:enabled {
    border-color: palette(text);
}
QPushButton[primaryAction="true"]:pressed:enabled {
    background: palette(button);
    color: palette(button-text);
    border-color: palette(highlight);
}
QLineEdit, QComboBox, QSpinBox {
    min-height: 26px;
    padding: 3px 7px;
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 6px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: palette(highlight);
}
QHeaderView::section {
    padding: 5px;
}
QTabBar::tab {
    padding: 7px 11px;
    background: palette(window);
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected {
    color: palette(text);
    border-bottom: 2px solid palette(highlight);
}
QProgressBar {
    min-height: 16px;
    text-align: center;
}
"""


# Opt-in density, appended after palette-specific styling. No palette overrides.
TOUCH_STYLE = """
QPushButton {
    min-height: 32px;
    padding: 7px 12px;
}
QLineEdit, QComboBox, QSpinBox {
    min-height: 36px;
}
QCheckBox {
    min-height: 44px;
    spacing: 10px;
}
QCheckBox::indicator {
    width: 22px;
    height: 22px;
}
QListWidget#navigation::item {
    min-height: 36px;
    padding: 7px 4px;
}
QTabBar::tab {
    min-height: 32px;
}
QComboBox QAbstractItemView::item, QMenu::item {
    min-height: 32px;
    padding: 6px 10px;
}
QScrollBar:vertical {
    width: 18px;
}
QScrollBar:horizontal {
    height: 18px;
}
"""


THEMES = (
    ("system", "System", "Системная"),
    ("dark", "GameUnfold Dark", "GameUnfold Тёмная"),
    ("light", "GameUnfold Light", "GameUnfold Светлая"),
    ("olive", "Olive / Sand", "Олива / Песок"),
    ("midnight", "Midnight Blue", "Полночный синий"),
    ("amethyst", "Amethyst", "Аметист"),
    ("graphite", "Graphite", "Графит"),
    ("paper", "Warm Paper", "Тёплая бумага"),
    ("custom", "Custom", "Пользовательская"),
)

# surface, base, container, text, primary, on_primary, muted, secondary, tertiary, error
PRESETS = {
    "olive": ("#161616", "#1b1b1b", "#414935", "#d3c6aa", "#a7c080",
              "#161616", "#a79d87", "#dbbc7f", "#7fbbb3", "#e67e80"),
    "midnight": ("#111827", "#0c1422", "#23344c", "#dbeafe", "#82b7f0",
                 "#102038", "#a2b3ca", "#c5a6f0", "#75c9d0", "#f18c91"),
    "amethyst": ("#211b2c", "#191422", "#392c49", "#eee5f6", "#c9a5ee",
                 "#251a34", "#b7a5c6", "#e4b5a1", "#8dcfc2", "#f193a4"),
    "graphite": ("#202124", "#17181b", "#303238", "#e8e9ec", "#b8c5d5",
                 "#202124", "#a7abb4", "#d3bf9c", "#9cbdb6", "#ed8c8c"),
    "paper": ("#f4efe4", "#fffaf0", "#e8dfce", "#342e25", "#536b36",
              "#ffffff", "#6b6254", "#78551f", "#276c68", "#a52d38"),
}


def build_palette(mode, system, custom=None):
    if mode == "custom" and custom:
        return custom_palette(custom, system)
    if mode in PRESETS:
        surface, base, container, text, primary, on_primary, muted, _, _, _ = PRESETS[mode]
        palette = QPalette(system)
        roles = {
            "Window": surface, "Base": base, "AlternateBase": container,
            "WindowText": text, "Text": text, "Button": container, "ButtonText": text,
            "Highlight": primary, "HighlightedText": on_primary, "ToolTipBase": container,
            "ToolTipText": text, "PlaceholderText": muted, "Link": primary,
        }
        for role, color in roles.items():
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
        for role in ("WindowText", "Text", "ButtonText", "PlaceholderText"):
            palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(muted))
        return palette
    if mode not in ("dark", "light"):
        return QPalette(system)
    dark = mode == "dark"
    palette = QPalette(system)
    roles = {
        "Window": "#19212a" if dark else "#f4f6f8",
        "WindowText": "#e8edf2" if dark else "#18212a",
        "Base": "#101820" if dark else "#ffffff",
        "AlternateBase": "#202d38" if dark else "#e8edf2",
        "Text": "#e8edf2" if dark else "#18212a",
        "Button": "#273643" if dark else "#e1e8ee",
        "ButtonText": "#e8edf2" if dark else "#18212a",
        "Highlight": "#206b59",
        "HighlightedText": "#ffffff",
        "ToolTipBase": "#273643" if dark else "#ffffff",
        "ToolTipText": "#e8edf2" if dark else "#18212a",
        "PlaceholderText": "#9ba9b7" if dark else "#556370",
        "Link": "#8bdac4" if dark else "#17624f",
    }
    for role, color in roles.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    for role in ("WindowText", "Text", "ButtonText", "PlaceholderText"):
        palette.setColor(
            QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role),
            QColor("#8794a0" if dark else "#687480"),
        )
    return palette


# Exact values visible in the two supplied Olive / Sand reference screenshots.
OLIVE_ROLES = {
    "source_color": "#a7c080", "primary_container": "#414935",
    "on_primary_container": "#a7c080", "primary_fixed": "#dff4be",
    "primary_fixed_dim": "#c8e996", "on_primary_fixed": "#282c21",
    "on_primary_fixed_variant": "#353b2b", "surface_tint": "#a7c080",
    "on_secondary": "#161616", "secondary_container": "#514735",
    "on_secondary_container": "#dbbc7f", "secondary_fixed": "#f4e1be",
    "secondary_fixed_dim": "#e9cd96", "on_secondary_fixed": "#2c2821",
    "on_secondary_fixed_variant": "#3b352b", "on_tertiary": "#161616",
    "tertiary_container": "#354745", "on_tertiary_container": "#7fbbb3",
    "tertiary_fixed": "#bef4ec", "tertiary_fixed_dim": "#96e9de",
    "on_tertiary_fixed": "#212c2a", "on_tertiary_fixed_variant": "#2b3b39",
    "on_error": "#161616", "error_container": "#543535",
    "on_error_container": "#f2898a", "hover": "#a7c080",
    "on_hover": "#161616", "scrim": "#000000", "inverse_surface": "#e8e3e3",
    "inverse_on_surface": "#282424", "inverse_primary": "#719933",
    "terminal_selection_bg": "#4c3743",
}
ANSI_NAMES = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")
OLIVE_ANSI = (
    "#202020", "#e67e80", "#a7c080", "#dbbc7f", "#7fbbb3", "#d699b6", "#83c092", "#d3c6aa",
    "#414b50", "#e69875", "#a7c080", "#dbbc7f", "#7fbbb3", "#d699b6", "#83c092", "#d3c6aa",
)


def mix_color(first, second, amount):
    a, b = QColor(first), QColor(second)
    return QColor(*(round(x + (y - x) * amount) for x, y in zip(
        (a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()),
    ))).name()


def relative_luminance(color):
    def linear(channel):
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    rgb = QColor(color)
    return sum(weight * linear(channel) for weight, channel in zip(
        (0.2126, 0.7152, 0.0722), (rgb.red(), rgb.green(), rgb.blue()),
    ))



def contrast_ratio(first, second):
    low, high = sorted((relative_luminance(first), relative_luminance(second)))
    return (high + 0.05) / (low + 0.05)


def contrast_text(color):
    return max(("#000000", "#ffffff"), key=lambda text: contrast_ratio(color, text))


CONTRAST_PAIRS = (
    ("on_surface", "surface"),
    ("on_surface", "base"),
    ("on_surface_container", "surface_container"),
    ("on_primary", "primary"),
    ("on_secondary", "secondary"),
    ("on_tertiary", "tertiary"),
    ("on_error", "error"),
    ("on_primary_container", "primary_container"),
    ("on_secondary_container", "secondary_container"),
    ("on_tertiary_container", "tertiary_container"),
    ("on_error_container", "error_container"),
    ("on_primary_fixed", "primary_fixed"),
    ("on_secondary_fixed", "secondary_fixed"),
    ("on_tertiary_fixed", "tertiary_fixed"),
    ("on_primary_fixed_variant", "primary_fixed_dim"),
    ("on_secondary_fixed_variant", "secondary_fixed_dim"),
    ("on_tertiary_fixed_variant", "tertiary_fixed_dim"),
    ("on_hover", "hover"),
    ("inverse_on_surface", "inverse_surface"),
    ("on_background", "background"),
    ("on_tooltip", "tooltip"),
    ("muted", "base"),
    ("link", "base"),
    ("terminal_foreground", "terminal_background"),
    ("terminal_cursor_text", "terminal_cursor"),
    ("terminal_selection_fg", "terminal_selection_bg"),
)


def contrast_audit(colors):
    return [(fg, bg, contrast_ratio(colors[fg], colors[bg])) for fg, bg in CONTRAST_PAIRS]


def repair_contrast_pair(colors, foreground, background):
    if (foreground, background) not in CONTRAST_PAIRS:
        raise ValueError("Unknown contrast pair")
    result = dict(colors)
    if contrast_ratio(result[foreground], result[background]) < 4.5:
        result[foreground] = contrast_text(result[background])
    return result


def palette_colors(mode, palette, custom=None, accents=None):
    if mode == "custom" and custom:
        return dict(custom)
    roles = {
        "surface": "Window", "on_surface": "WindowText", "base": "Base",
        "surface_container": "Button", "on_surface_container": "ButtonText",
        "primary": "Highlight", "on_primary": "HighlightedText",
        "muted": "PlaceholderText", "alternate_surface": "AlternateBase",
        "link": "Link", "tooltip": "ToolTipBase", "on_tooltip": "ToolTipText",
    }
    colors = {name: palette.color(getattr(QPalette.ColorRole, role)).name()
              for name, role in roles.items()}
    accents = accents or (PRESETS[mode][-3:] if mode in PRESETS else (
        ("#78551f", "#276c68", "#a52d38") if contrast_text(colors["surface"]) == "#000000"
        else ("#dbbc7f", "#7fbbb3", "#e67e80")
    ))
    colors.update(zip(("secondary", "tertiary", "error"), accents))
    surface, foreground = colors["surface"], colors["on_surface"]
    for role in ("primary", "secondary", "tertiary", "error"):
        accent = colors[role]
        colors.setdefault("on_" + role, contrast_text(accent))
        container = mix_color(surface, accent, 0.25)
        colors[role + "_container"] = container
        colors["on_" + role + "_container"] = contrast_text(container)
        if role != "error":
            fixed = mix_color(accent, "#ffffff", 0.65)
            colors[role + "_fixed"] = fixed
            colors[role + "_fixed_dim"] = mix_color(accent, "#ffffff", 0.35)
            colors["on_" + role + "_fixed"] = contrast_text(fixed)
            colors["on_" + role + "_fixed_variant"] = mix_color(
                contrast_text(fixed), fixed, 0.15,
            )
    colors.update({
        "source_color": colors["primary"], "surface_tint": colors["primary"],
        "hover": colors["primary"], "on_hover": colors["on_primary"],
        "scrim": "#000000", "inverse_surface": foreground,
        "inverse_on_surface": surface, "inverse_primary": mix_color(colors["primary"], surface, 0.25),
        "background": surface, "on_background": foreground,
        "terminal_foreground": foreground, "terminal_background": surface,
        "terminal_cursor": foreground, "terminal_cursor_text": surface,
        "terminal_selection_fg": colors["on_primary"],
        "terminal_selection_bg": colors["primary"],
    })
    normal = (surface, colors["error"], colors["primary"], colors["secondary"],
              colors["tertiary"], "#b78bbd", "#83c092", foreground)
    ansi = OLIVE_ANSI if mode == "olive" else normal + tuple(
        mix_color(color, foreground, 0.15) for color in normal
    )
    for index, color in enumerate(ansi):
        group = "normal" if index < 8 else "bright"
        colors[f"terminal_{group}_{ANSI_NAMES[index % 8]}"] = color
    if mode == "olive":
        colors.update(OLIVE_ROLES)
        colors["terminal_selection_fg"] = foreground
    return colors


class PaletteDialog(QDialog):
    def __init__(self, parent, mode, palette, ru, custom=None):
        super().__init__(parent)
        self.setWindowTitle("Инспектор палитры" if ru else "Palette inspector")
        self.resize(720, 480)
        self.colors = palette_colors(mode, palette, custom)
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по роли или HEX…" if ru else "Search by role or HEX…")
        filters = QHBoxLayout()
        filters.addWidget(self.search, 1)
        self.category = QComboBox()
        for label, key in (("Все цвета" if ru else "All colors", "all"),
                           ("Палитра" if ru else "Palette", "palette"),
                           ("Терминал" if ru else "Terminal", "terminal")):
            self.category.addItem(label, key)
        filters.addWidget(self.category)
        layout.addLayout(filters)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        self.grid = QGridLayout(panel)
        grid = self.grid
        self.cards = {}
        for index, (name, color) in enumerate(self.colors.items()):
            card = QWidget()
            column = QVBoxLayout(card)
            swatch = QLabel()
            swatch.setMinimumHeight(38)
            swatch.setStyleSheet(f"background: {color}; border: 1px solid palette(mid);")
            column.addWidget(swatch)
            column.addWidget(QLabel(name))
            copy = QPushButton(color)
            copy.clicked.connect(lambda _checked=False, value=color: self.copy_color(value))
            column.addWidget(copy)
            grid.addWidget(card, index // 3, index % 3)
            self.cards[name] = card
        scroll.setWidget(panel)
        layout.addWidget(scroll, 1)
        self.search.textChanged.connect(self.filter_colors)
        self.category.currentIndexChanged.connect(lambda _: self.filter_colors(self.search.text()))

    def filter_colors(self, query):
        query = query.strip().casefold()
        index = 0
        category = self.category.currentData()
        for name, card in self.cards.items():
            terminal = name.startswith("terminal_")
            visible = (query in name or query in self.colors[name]) and (
                category == "all" or (category == "terminal") == terminal
            )
            card.setVisible(visible)
            if visible:
                self.grid.removeWidget(card)
                self.grid.addWidget(card, index // 3, index % 3)
                index += 1

    def copy_color(self, value):
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(value)


QT_ROLES = {
    "surface": ("Window",), "on_surface": ("WindowText", "Text"),
    "base": ("Base",), "surface_container": ("Button",),
    "on_surface_container": ("ButtonText",), "primary": ("Highlight",),
    "on_primary": ("HighlightedText",), "muted": ("PlaceholderText",),
    "alternate_surface": ("AlternateBase",), "link": ("Link",),
    "tooltip": ("ToolTipBase",), "on_tooltip": ("ToolTipText",),
}


def validate_custom(colors):
    expected = set(palette_colors("dark", build_palette("dark", QPalette())))
    if not isinstance(colors, dict) or set(colors) != expected:
        raise ValueError("Invalid theme roles")
    if any(not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value)
           for value in colors.values()):
        raise ValueError("Invalid HEX color")
    return {key: value.lower() for key, value in colors.items()}


def load_custom(settings):
    try:
        return validate_custom(json.loads(str(settings.value("theme/custom", ""))))
    except (ValueError, TypeError):
        return None


def custom_palette(colors, system):
    colors = validate_custom(colors)
    palette = QPalette(system)
    for key, roles in QT_ROLES.items():
        for role in roles:
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(colors[key]))
    for role in ("WindowText", "Text", "ButtonText", "PlaceholderText"):
        palette.setColor(
            QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(colors["muted"]),
        )
    return palette


def generate_theme(source, dark, system):
    """Deterministic HSL palette, with readable foregrounds; no external processes."""
    if not isinstance(source, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", source):
        raise ValueError("Invalid source color")
    hue, saturation, _, _ = QColor(source).getHslF()
    hue = max(0.0, hue)
    saturation = max(0.12, min(0.75, saturation))

    def tone(offset, sat, light):
        return QColor.fromHslF((hue + offset) % 1.0, sat, light).name()

    surface = tone(0, saturation * 0.16, 0.10 if dark else 0.95)
    base = tone(0, saturation * 0.12, 0.07 if dark else 0.99)
    container = tone(0, saturation * 0.25, 0.19 if dark else 0.88)
    foreground = tone(0, saturation * 0.15, 0.91 if dark else 0.12)
    primary = tone(0, saturation, 0.73 if dark else 0.33)
    secondary = tone(0.12, saturation * 0.75, 0.73 if dark else 0.30)
    tertiary = tone(0.48, saturation * 0.75, 0.72 if dark else 0.30)
    error = "#f18c91" if dark else "#a52d38"
    muted = tone(0, saturation * 0.15, 0.66 if dark else 0.38)
    palette = QPalette(system)
    values = {
        "Window": surface, "Base": base, "AlternateBase": container,
        "WindowText": foreground, "Text": foreground,
        "Button": container, "ButtonText": foreground,
        "Highlight": primary, "HighlightedText": contrast_text(primary),
        "PlaceholderText": muted, "Link": primary,
        "ToolTipBase": container, "ToolTipText": foreground,
    }
    for role, color in values.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    colors = palette_colors("generated", palette, accents=(secondary, tertiary, error))
    colors["source_color"] = source.lower()
    return validate_custom(colors)


def matugen_colors(raw, source, dark, system):
    """Read Matugen's legacy mode-first JSON output, ignoring unknown roles."""
    if len(raw) > 1024 * 1024:
        raise ValueError("Matugen output too large")
    data = json.loads(raw)
    mode = "dark" if dark else "light"
    try:
        values = data["colors"][mode]
    except (KeyError, TypeError) as error:
        raise ValueError("Unsupported Matugen JSON") from error
    if not isinstance(values, dict):
        raise TypeError("Matugen palette must be an object")
    required = ("primary", "on_primary", "surface", "on_surface", "secondary", "tertiary", "error")
    for key in required:
        if not isinstance(values.get(key), str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", values[key]):
            raise ValueError("Incomplete Matugen palette")
    colors = generate_theme(source, dark, system)
    for key in colors.keys() & values.keys():
        value = values[key]
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("Invalid Matugen color")
        colors[key] = value.lower()
    for target, key in {
        "base": "surface_container_lowest", "alternate_surface": "surface_container_high",
        "muted": "on_surface_variant", "tooltip": "surface_container",
        "on_tooltip": "on_surface", "on_surface_container": "on_surface",
        "link": "primary", "hover": "primary", "on_hover": "on_primary",
        "terminal_foreground": "on_surface", "terminal_background": "surface",
        "terminal_cursor": "on_surface", "terminal_cursor_text": "surface",
        "terminal_selection_bg": "primary", "terminal_selection_fg": "on_primary",
    }.items():
        value = values.get(key)
        if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            colors[target] = value.lower()
    colors["source_color"] = source.lower()
    return validate_custom(colors)


class ThemeEditor(QDialog):
    def __init__(self, parent, colors, system, ru):
        super().__init__(parent)
        self.original = validate_custom(colors)
        self.colors = dict(self.original)
        self.system = system
        self.ru = ru
        self.setWindowTitle("Редактор темы" if ru else "Theme editor")
        self.resize(780, 580)
        layout = QVBoxLayout(self)
        generator = QHBoxLayout()
        self.source = QLineEdit(self.colors["source_color"])
        self.source.setMaxLength(7)
        self.source.setPlaceholderText("#a7c080")
        self.source_button = QPushButton("Цвет" if ru else "Color")
        self.source_button.clicked.connect(self.choose_source)
        self.mode = QComboBox()
        self.mode.addItem("Тёмная" if ru else "Dark", True)
        self.mode.addItem("Светлая" if ru else "Light", False)
        self.mode.setCurrentIndex(int(contrast_text(self.colors["surface"]) == "#000000"))
        self.generate_button = QPushButton("Создать палитру" if ru else "Generate palette")
        self.generate_button.clicked.connect(self.generate)
        self.generator_status = QLabel()
        self.generator_status.setWordWrap(True)
        self.backend = QComboBox()
        self.backend.addItem("GameUnfold", "builtin")
        self.backend.addItem("Matugen", "matugen")
        self.matugen = shutil.which("matugen")
        self.process = None
        self.temp = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.stop_matugen)
        if not self.matugen:
            self.backend.model().item(1).setEnabled(False)
            self.backend.setToolTip("Matugen не установлен" if ru else "Matugen is not installed")
        for widget in (self.source, self.source_button, self.mode, self.backend, self.generate_button):
            generator.addWidget(widget)
        layout.addLayout(generator)
        wallpaper = QHBoxLayout()
        self.image_button = QPushButton("Из изображения…" if ru else "From image…")
        self.image_button.clicked.connect(self.choose_image)
        wallpaper.addWidget(self.image_button)
        self.image_preview = QLabel()
        wallpaper.addWidget(self.image_preview)
        self.seed_row = QHBoxLayout()
        wallpaper.addLayout(self.seed_row, 1)
        layout.addLayout(wallpaper)
        layout.addWidget(self.generator_status)
        self.table = QTableWidget(len(self.colors), 2)
        self.table.setHorizontalHeaderLabels(
            ["Роль", "HEX"] if ru else ["Role", "HEX"]
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.keys = list(self.colors)
        self.fields = {}
        for index, key in enumerate(self.keys):
            self.table.setItem(index, 0, QTableWidgetItem(key))
            button = QPushButton()
            button.clicked.connect(lambda _checked=False, name=key: self.choose_color(name))
            self.table.setCellWidget(index, 1, button)
            self.fields[key] = button
        layout.addWidget(self.table, 1)
        self.preview = QWidget()
        self.preview.setAutoFillBackground(True)
        row = QHBoxLayout(self.preview)
        row.addWidget(QLabel("Предпросмотр" if ru else "Preview"))
        self.sample = QPushButton("Играть" if ru else "Play")
        self.sample.setProperty("primaryAction", True)
        row.addWidget(self.sample)
        row.addWidget(QLineEdit("GameUnfold"))
        layout.addWidget(self.preview)
        audit_row = QHBoxLayout()
        self.audit_summary = QLabel()
        self.audit_button = QPushButton("Контрастность…" if ru else "Contrast audit…")
        self.audit_button.clicked.connect(self.show_contrast)
        audit_row.addWidget(self.audit_summary, 1)
        audit_row.addWidget(self.audit_button)
        layout.addLayout(audit_row)
        self.reset = QPushButton("Восстановить" if ru else "Reset")
        self.reset.clicked.connect(self.reset_colors)
        layout.addWidget(self.reset)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.render()

    def show_contrast(self):
        dialog = ContrastDialog(self, self.colors, self.ru)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.colors = validate_custom(dialog.colors)
            self.render()

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.image_button.text(), "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            self.load_image(path)

    def load_image(self, path):
        if self.process is not None:
            return
        try:
            image = read_wallpaper(path)
            seeds = image_seeds(image)
        except (OSError, ValueError) as error:
            self.generator_status.setText(str(error))
            return
        self.image_preview.setPixmap(QPixmap.fromImage(image).scaledToHeight(64))
        while self.seed_row.count():
            item = self.seed_row.takeAt(0)
            item.widget().deleteLater()
        for seed in seeds:
            button = QPushButton(seed)
            button.setStyleSheet(f"background: {seed}; color: {contrast_text(seed)};")
            button.clicked.connect(lambda _checked=False, value=seed: self.select_seed(value))
            self.seed_row.addWidget(button)
        self.select_seed(seeds[0])

    def select_seed(self, seed):
        if self.process is not None:
            return
        self.source.setText(seed)
        self.generate()

    def choose_source(self):
        initial = QColor(self.source.text())
        if not initial.isValid():
            initial = QColor(self.colors["source_color"])
        color = QColorDialog.getColor(initial, self)
        if color.isValid():
            self.source.setText(color.name())

    def generate(self):
        if self.process is not None:
            return
        if self.backend.currentData() == "matugen":
            self.start_matugen()
            return
        try:
            colors = generate_theme(self.source.text(), self.mode.currentData(), self.system)
        except ValueError:
            self.generator_status.setText("Неверный HEX-код" if self.ru else "Invalid HEX color")
            return
        self.colors = colors
        self.generator_status.setText(
            "Палитра создана. Сохрани для применения." if self.ru else
            "Palette generated. Save to apply."
        )
        self.render()

    def start_matugen(self):
        source = self.source.text()
        if not self.matugen or not re.fullmatch(r"#[0-9a-fA-F]{6}", source):
            self.generator_status.setText("Matugen: invalid color or unavailable")
            return
        self.temp = TemporaryDirectory(prefix="gameunfold-matugen-")
        config = Path(self.temp.name) / "config.toml"
        config.write_text("[config]\n[templates]\n", encoding="utf-8")
        self.matugen_source = source
        self.matugen_dark = self.mode.currentData()
        self.process = QProcess(self)
        self.process.setWorkingDirectory(self.temp.name)
        self.process.finished.connect(self.matugen_finished)
        self.process.errorOccurred.connect(self.matugen_error)
        self.generate_button.setEnabled(False)
        self.generator_status.setText("Matugen…")
        self.run_matugen(True)

    def run_matugen(self, legacy):
        self.matugen_legacy = legacy
        args = [
            "color", "hex", self.matugen_source, "--mode",
            "dark" if self.matugen_dark else "light", "--json", "hex",
            "--config", str(Path(self.temp.name) / "config.toml"), "--dry-run",
        ]
        if legacy:
            args.append("--old-json-output")
        self.process.start(self.matugen, args)
        self.timer.start(10000)

    def matugen_finished(self, code, _status):
        if self.process is None:
            return
        self.timer.stop()
        raw = bytes(self.process.readAllStandardOutput())
        error = bytes(self.process.readAllStandardError())
        if code and self.matugen_legacy and b"old-json-output" in error:
            self.run_matugen(False)
            return
        try:
            if code:
                raise ValueError("Matugen failed")
            self.colors = matugen_colors(raw, self.matugen_source, self.matugen_dark, self.system)
            self.render()
            self.generator_status.setText("Matugen: OK")
        except (ValueError, TypeError, RecursionError):
            self.generator_status.setText(
                "Matugen: ошибка генерации. Доступен GameUnfold." if self.ru else
                "Matugen: generation failed. GameUnfold is available."
            )
        self.release_matugen()

    def matugen_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.generator_status.setText("Matugen: failed to start")
            self.release_matugen()

    def stop_matugen(self):
        if self.process is not None:
            self.process.kill()

    def release_matugen(self):
        self.timer.stop()
        if self.process is not None:
            self.process.deleteLater()
            self.process = None
        if self.temp is not None:
            self.temp.cleanup()
            self.temp = None
        self.generate_button.setEnabled(True)

    def done(self, result):
        if self.process is not None:
            self.process.blockSignals(True)
            self.process.kill()
            self.process.waitForFinished(1000)
            self.release_matugen()
        super().done(result)

    def choose_color(self, key):
        color = QColorDialog.getColor(QColor(self.colors[key]), self, key)
        if color.isValid():
            self.set_color(key, color.name())

    def set_color(self, key, value):
        updated = dict(self.colors)
        updated[key] = value
        self.colors = validate_custom(updated)
        self.render()

    def reset_colors(self):
        self.colors = dict(self.original)
        self.source.setText(self.colors["source_color"])
        self.mode.setCurrentIndex(int(contrast_text(self.colors["surface"]) == "#000000"))
        self.generator_status.clear()
        self.image_preview.clear()
        while self.seed_row.count():
            self.seed_row.takeAt(0).widget().deleteLater()
        self.render()

    def render(self):
        results = contrast_audit(self.colors)
        failed = sum(ratio < 4.5 for _, _, ratio in results)
        self.audit_summary.setText(
            f"Недостаточный контраст: {failed}/{len(results)}" if self.ru else
            f"Low contrast: {failed}/{len(results)}"
        )
        for key, button in self.fields.items():
            color = self.colors[key]
            button.setText(color)
            button.setStyleSheet(
                f"background: {color}; color: {contrast_text(color)};"
            )
        self.preview.setPalette(custom_palette(self.colors, self.system))
        self.sample.setStyleSheet(
            f"background: {self.colors['primary']}; color: {self.colors['on_primary']};"
        )


class ContrastDialog(QDialog):
    def __init__(self, parent, colors, ru):
        super().__init__(parent)
        self.colors = dict(colors)
        self.ru = ru
        self.setWindowTitle("Проверка контрастности" if ru else "Contrast audit")
        self.resize(750, 500)
        layout = QVBoxLayout(self)
        self.note = QLabel(
            "AA: 4,5:1 · AAA: 7:1. Проверка обычного текста; не полный аудит доступности."
            if ru else "AA: 4.5:1 · AAA: 7:1. Normal text; not a full accessibility audit."
        )
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.table = QTableWidget(len(CONTRAST_PAIRS), 4)
        self.table.setHorizontalHeaderLabels(
            ["Текст", "Фон", "Контраст", "Оценка"] if ru else
            ["Foreground", "Background", "Contrast", "Rating"]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        layout.addWidget(self.table, 1)
        self.fix = QPushButton("Исправить выбранную пару" if ru else "Repair selected pair")
        self.fix.clicked.connect(self.repair_selected)
        self.table.itemSelectionChanged.connect(self.update_controls)
        layout.addWidget(self.fix)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.render()

    def update_controls(self):
        row = self.table.currentRow()
        self.fix.setEnabled(
            0 <= row < len(CONTRAST_PAIRS) and bool(self.table.selectedIndexes())
            and contrast_audit(self.colors)[row][2] < 4.5
        )

    def repair_selected(self):
        row = self.table.currentRow()
        if self.fix.isEnabled() and 0 <= row < len(CONTRAST_PAIRS):
            self.colors = repair_contrast_pair(self.colors, *CONTRAST_PAIRS[row])
            self.render()

    def render(self):
        for index, (fg, bg, ratio) in enumerate(contrast_audit(self.colors)):
            sample = QTableWidgetItem(fg)
            sample.setForeground(QColor(self.colors[fg]))
            sample.setBackground(QColor(self.colors[bg]))
            self.table.setItem(index, 0, sample)
            self.table.setItem(index, 1, QTableWidgetItem(bg))
            self.table.setItem(index, 2, QTableWidgetItem(f"{ratio:.2f}:1"))
            rating = "AAA" if ratio >= 7 else "AA" if ratio >= 4.5 else (
                "Низкий" if self.ru else "Low"
            )
            self.table.setItem(index, 3, QTableWidgetItem(rating))
        self.table.resizeColumnsToContents()
        self.update_controls()


def semantic_style(colors):
    colors = validate_custom(colors)
    return WINDOW_STYLE + """
QMainWindow, QWidget#gameunfoldRoot, QStackedWidget, QDialog, QMessageBox {{
    background-color: {surface};
    color: {on_surface};
}}
QScrollArea, QScrollArea > QWidget > QWidget {{
    background-color: {surface};
    color: {on_surface};
}}
QLabel, QCheckBox, QRadioButton, QGroupBox {{
    color: {on_surface};
}}
QLabel:disabled, QCheckBox:disabled, QRadioButton:disabled {{
    color: {muted};
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
    background-color: {base};
    color: {on_surface};
    selection-background-color: {primary};
    selection-color: {on_primary};
}}
QAbstractItemView {{
    background-color: {base};
    alternate-background-color: {alternate_surface};
    color: {on_surface};
    selection-background-color: {primary};
    selection-color: {on_primary};
}}
QComboBox QAbstractItemView, QMenu {{
    background-color: {surface_container};
    color: {on_surface_container};
    selection-background-color: {primary};
    selection-color: {on_primary};
}}
QHeaderView::section, QTabBar::tab {{
    background-color: {surface_container};
    color: {on_surface_container};
}}
QToolTip {{
    background-color: {tooltip};
    color: {on_tooltip};
}}
QProgressBar {{
    background-color: {base};
    color: {on_surface};
    border: 1px solid palette(mid);
    border-radius: 4px;
}}
QProgressBar::chunk {{
    background-color: {primary};
}}
QListWidget#navigation::item:hover:!selected {{
    background: {hover};
    color: {on_hover};
}}
QLabel[themeRole="error"] {{ color: {error}; }}
QLabel[themeRole="secondary"] {{ color: {secondary}; }}
QLabel[themeRole="tertiary"] {{ color: {tertiary}; }}
QPlainTextEdit[themeRole="terminal"] {{
    background: {terminal_background};
    color: {terminal_foreground};
    selection-background-color: {terminal_selection_bg};
    selection-color: {terminal_selection_fg};
}}
""".format(**colors)


def set_theme_role(widget, role):
    if widget.property("themeRole") != role:
        widget.setProperty("themeRole", role)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

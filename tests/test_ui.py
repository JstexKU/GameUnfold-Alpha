from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QListView

from gameunfold.downloads.analysis import scan
from gameunfold.graphics.simulation import NVIDIA
from gameunfold.runners.diagnose import analyze
from gameunfold.ui.app import NAV_GROUPS, PAGES, Window
from gameunfold.ui.library import GameDialog, cover_icon


def test_navigation_and_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    first = Window(settings)
    assert first.nav.count() == len(PAGES) + len(NAV_GROUPS)
    first.show_page("installations")
    assert first.current_page() == "installations"
    assert first.stack.currentWidget() is first.analysis
    first.language.setCurrentIndex(first.language.findData("ru"))
    first.theme.setCurrentIndex(first.theme.findData("dark"))
    assert first.nav.item(first.nav_rows["home"]).text() == "Главная"
    assert first.current_page() == "installations"
    first.close()
    second = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    assert second.language.currentData() == "ru"
    assert second.theme.currentData() == "dark"
    second.close()
    app.processEvents()


def test_graphics_simulation_does_not_save_preference(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings)
    page = window.graphics
    page.gpus = (NVIDIA,)
    page.loaded = True
    page.populate()
    page.choice.setCurrentIndex(page.choice.findData(NVIDIA.pci))
    assert settings.value("graphics/preferred") == NVIDIA.pci
    page.mode.setCurrentIndex(page.mode.findData("amd_amd"))
    assert page.report["simulation"] is True
    assert page.report["plan"]["method"] == "mesa_prime"
    page.choice.setCurrentIndex(page.choice.findData("system"))
    assert settings.value("graphics/preferred") == NVIDIA.pci
    page.mode.setCurrentIndex(page.mode.findData("real"))
    assert page.report["simulation"] is False
    assert page.choice.currentData() == NVIDIA.pci
    window.close()
    app.processEvents()


def test_library_uses_saved_game_and_default_runner(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("proton/default", "/fake/GE-Proton")
    window = Window(settings, tmp_path / "library.sqlite3")
    executable = tmp_path / "Game.exe"
    executable.write_bytes(b"MZ")
    window.library.library.save("Game", executable, gamemode=True)
    window.show_page("library")
    assert window.library.list.count() == 1
    calls = []
    window.library.play = lambda game, runner: calls.append((game, runner))
    monkeypatch.setattr(window.library, "launch_checks", lambda _: ())
    monkeypatch.setattr(window.library, "show_launch_blockers", lambda *_: calls.append(("blocked", None)))
    window.library.play_game()
    assert calls[0][0].title == "Game"
    assert calls[0][0].gamemode
    assert calls[0][1] == "/fake/GE-Proton"
    window.close()
    app.processEvents()


def test_library_grid_search_favorites_and_cover(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.library
    for title in ("Alpha", "Beta"):
        exe = tmp_path / f"{title}.exe"
        exe.write_bytes(b"MZ")
        page.library.save(title, exe)
    window.show_page("library")
    assert page.list.count() == 2
    assert page.list.viewMode() == QListView.ViewMode.IconMode
    page.search.setText("beta")
    assert page.selected().title == "Beta"
    page.toggle_favorite()
    page.search.clear()
    page.favorites.setChecked(True)
    assert page.list.count() == 1
    assert page.selected().favorite
    image = QImage(32, 48, QImage.Format.Format_RGB32)
    image.fill(0xff336699)
    path = tmp_path / "cover.png"
    assert image.save(str(path))
    assert not cover_icon(str(path)).isNull()
    page.library.set_cover(page.selected().prefix_key, path)
    page.refresh()
    assert page.selected().cover == str(path)
    page.view.setCurrentIndex(page.view.findData("list"))
    assert page.list.viewMode() == QListView.ViewMode.ListMode
    assert settings.value("library/view") == "list"
    window.close()
    app.processEvents()


def test_game_dialog_runner_and_gpu_options(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.library
    monkeypatch.setattr(page, "runner_options", list)
    monkeypatch.setattr(page, "gpu_options", lambda: (NVIDIA,))
    dialog = GameDialog(page, "Game", "/game.exe", "/runner", gpu=NVIDIA.pci)
    assert dialog.runner.currentData() == "/runner"
    assert dialog.gpu.currentData() == NVIDIA.pci
    dialog.close()
    window.close()
    app.processEvents()


def test_monitor_ui_distinguishes_device_load_from_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.launch
    page.set_language(False)
    page.update_monitor({
        "expected": NVIDIA.pci, "observed": [], "status": "unknown", "samples": 1,
        "peaks": {}, "latest": {"metrics": [], "nvidia_status": "missing"}, "error": None,
    })
    assert "Unconfirmed" in page.monitor_view.toPlainText()
    assert "not game-only" in page.monitor_view.toPlainText()
    assert not page.report_button.isEnabled()
    page.monitor_report = tmp_path / "monitor.json"
    page.monitor_report.write_text("{}")
    page.render_monitor()
    assert page.report_button.isEnabled()
    window.close()
    app.processEvents()


def test_launch_diagnosis_ui(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.launch
    assert not page.proton_debug.isChecked()
    assert not page.diagnosis_button.isEnabled()
    assert page.analyze_button.isEnabled()
    path = tmp_path / "report.json"
    result = analyze("VK_ERROR_DEVICE_LOST", exit_code=1)
    page.update_diagnosis(page.store_diagnosis(result, path))
    assert page.diagnosis_button.isEnabled()
    assert page.diagnosis_report == path
    assert page.diagnosis == result
    window.close()
    app.processEvents()


def test_content_analysis_page(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.analysis
    window.show_page("installations")
    assert window.stack.currentWidget() is page
    folder = tmp_path / "payload"
    folder.mkdir()
    (folder / "archive.zip").write_bytes(bytes((80, 75, 3, 4)))
    page.accept_result(scan(folder))
    assert "Archive" in page.output.toPlainText()
    page.set_language(True)
    assert "Архив" in page.output.toPlainText()
    (folder / "fake.exe").write_bytes(b"not executable")
    page.accept_result(scan(folder))
    assert page.history.count() == 1
    assert len(page.results) == 1
    assert "Расширение без распознанной сигнатуры" in page.output.toPlainText()
    assert not window.downloads.analysis_button.isEnabled()
    window.close()
    app.processEvents()


def test_installation_plan_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.analysis
    folder = tmp_path / "payload"
    folder.mkdir()
    (folder / "fixture.msi").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1"))
    page.accept_result(scan(folder))
    assert "Installation plan (preview only)" in page.output.toPlainText()
    assert "Completeness not proven." in page.output.toPlainText()
    page.set_language(True)
    assert "План установки (предварительный)" in page.output.toPlainText()
    assert "Комплектность не доказана." in page.output.toPlainText()
    window.close()
    app.processEvents()


def test_library_primary_and_advanced_actions(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.library
    window.show_page("library")
    assert page.advanced.isHidden()
    assert page.empty_label.text().startswith("Your library is empty")
    assert not page.play_button.isEnabled()
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Game", exe)
    page.refresh()
    assert page.play_button.isEnabled()
    assert page.count_label.text() == "Showing: 1 / 1"
    page.advanced_button.click()
    assert not page.advanced.isHidden()
    assert page.advanced.count() == 3
    assert page.recommend_button.isEnabled()
    page.search.setText("missing")
    assert page.count_label.text() == "Showing: 0 / 1"
    assert page.empty_label.text().startswith("No matching games")
    assert not page.play_button.isEnabled()
    assert not page.recommend_button.isEnabled()
    page.advanced_button.click()
    assert page.advanced.isHidden()
    window.close()
    app.processEvents()


def test_game_detail_page_identity_and_actions(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("proton/default", "/fake/Proton")
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.library
    for title in ("Alpha", "Beta"):
        exe = tmp_path / f"{title}.exe"
        exe.write_bytes(b"MZ")
        page.library.save(title, exe)
    window.show_page("library")
    page.list.setCurrentRow(1)
    page.detail_button.click()
    assert page.views.currentWidget() is page.game_page
    assert page.game_title.text() == "Beta"
    assert page.game_tabs.count() == 4
    calls = []
    page.play = lambda game, runner: calls.append((game.title, runner))
    monkeypatch.setattr(page, "launch_checks", lambda _: ())
    monkeypatch.setattr(page, "show_launch_blockers", lambda *_: calls.append(("blocked", None)))
    page.game_actions[0][1].click()
    assert calls == [("Beta", "/fake/Proton")]
    page.refresh()
    assert page.game_title.text() == "Beta"
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert page.game_tabs.tabText(0) == "Обзор"
    page.search.setText("Alpha")
    assert page.views.currentWidget() is page.browse_page
    assert page.detail_key is None
    page.search.clear()
    page.detail_button.click()
    page.back_button.click()
    assert page.views.currentWidget() is page.browse_page
    window.close()
    app.processEvents()


def test_download_dashboard_summary_and_tools(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from gameunfold.ui.downloads import DownloadsPage

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    page = DownloadsPage(tmp_path / "downloads")
    assert page.advanced.isHidden()
    assert not page.analysis_button.isEnabled()
    assert "Tasks: 0" in page.summary.text()
    page.engine = SimpleNamespace()
    page.rows = [
        {"state": "downloading", "analysis_ready": False, "down": 1024, "up": 0},
        {"state": "complete", "analysis_ready": True, "down": 0, "up": 0},
    ]
    page.controls()
    assert "Tasks: 2" in page.summary.text()
    assert "Ready to review: 1" in page.summary.text()
    assert "1.0 KiB/s" in page.summary.text()
    page.more.click()
    assert not page.advanced.isHidden()
    page.more.click()
    assert page.advanced.isHidden()
    page.engine = None
    page.controls()
    assert "Tasks: 0" in page.summary.text()
    page.close()
    app.processEvents()


def test_shared_theme_palette_and_primary_actions(tmp_path, monkeypatch):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import build_palette

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    try:
        assert window.nav.objectName() == "navigation"
        assert window.library.play_button.property("primaryAction") is True
        assert window.downloads.analysis_button.property("primaryAction") is True
        assert not window.library.play_button.isEnabled()
        for mode in ("dark", "light"):
            window.theme.setCurrentIndex(window.theme.findData(mode))
            expected = build_palette(mode, window.system_palette)
            assert app.palette().color(QPalette.ColorRole.Window) == expected.color(
                QPalette.ColorRole.Window
            )
            assert app.palette().color(
                QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText,
            ) != app.palette().color(QPalette.ColorRole.ButtonText)
        window.theme.setCurrentIndex(window.theme.findData("system"))
        assert app.palette().color(QPalette.ColorRole.Window) == window.system_palette.color(
            QPalette.ColorRole.Window
        )
        assert settings.value("theme") == "system"
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_theme_presets_and_palette_inspector(tmp_path, monkeypatch):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import PRESETS, PaletteDialog, palette_colors

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    try:
        for mode, values in PRESETS.items():
            window.theme.setCurrentIndex(window.theme.findData(mode))
            assert settings.value("theme") == mode
            colors = palette_colors(mode, app.palette())
            assert colors["surface"] == values[0]
            assert colors["primary"] == values[4]
        window.theme.setCurrentIndex(window.theme.findData("olive"))
        dialog = PaletteDialog(window, "olive", app.palette(), False)
        assert dialog.colors["primary"] == "#a7c080"
        dialog.search.setText("#a7c080")
        assert not dialog.cards["primary"].isHidden()
        assert dialog.cards["surface"].isHidden()
        dialog.copy_color("#a7c080")
        assert app.clipboard().text() == "#a7c080"
        dialog.close()
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_semantic_palette_and_terminal_roles():
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import OLIVE_ANSI, THEMES, PaletteDialog, build_palette, palette_colors

    app = QApplication.instance() or QApplication([])
    for mode, _, _ in THEMES:
        colors = palette_colors(mode, build_palette(mode, QPalette()))
        assert len([key for key in colors if key.startswith("terminal_")]) == 22
        assert all(len(color) == 7 and color.startswith("#") for color in colors.values())
        assert "primary_fixed" in colors
        assert "error_container" in colors
    palette = build_palette("olive", QPalette())
    dialog = PaletteDialog(None, "olive", palette, False)
    assert dialog.colors["terminal_normal_red"] == OLIVE_ANSI[1]
    assert dialog.colors["terminal_bright_red"] == "#e69875"
    assert dialog.colors["primary_fixed"] == "#dff4be"
    dialog.category.setCurrentIndex(dialog.category.findData("terminal"))
    assert dialog.cards["primary"].isHidden()
    assert not dialog.cards["terminal_normal_red"].isHidden()
    dialog.search.setText("#e69875")
    assert dialog.cards["terminal_normal_red"].isHidden()
    assert not dialog.cards["terminal_bright_red"].isHidden()
    dialog.close()
    app.processEvents()


def test_custom_theme_editor_validation_and_persistence(tmp_path):
    import json

    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import ThemeEditor, build_palette, load_custom, palette_colors

    app = QApplication.instance() or QApplication([])
    system = QPalette()
    colors = palette_colors("olive", build_palette("olive", system))
    dialog = ThemeEditor(None, colors, system, False)
    dialog.set_color("primary", "#123456")
    assert dialog.colors["primary"] == "#123456"
    assert colors["primary"] == "#a7c080"
    dialog.reset_colors()
    assert dialog.colors == colors
    dialog.set_color("primary", "#abcdef")
    settings = QSettings(str(tmp_path / "theme.ini"), QSettings.Format.IniFormat)
    settings.setValue("theme/custom", json.dumps(dialog.colors))
    custom = load_custom(settings)
    assert custom == dialog.colors
    assert build_palette("custom", system, custom).color(QPalette.ColorRole.Highlight).name() == "#abcdef"
    settings.setValue("theme/custom", '{"primary":"invalid"}')
    assert load_custom(settings) is None
    dialog.close()
    app.processEvents()


def test_generated_theme_modes_and_editor(tmp_path):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import (
        ThemeEditor,
        build_palette,
        contrast_text,
        generate_theme,
        palette_colors,
        validate_custom,
    )

    app = QApplication.instance() or QApplication([])
    system = QPalette()
    for source in ("#a7c080", "#ff0000", "#000000", "#ffffff", "#82b7f0"):
        dark = generate_theme(source, True, system)
        light = generate_theme(source, False, system)
        assert dark == generate_theme(source, True, system)
        assert dark["source_color"] == source
        assert dark["surface"] != light["surface"]
        assert contrast_text(dark["surface"]) == "#ffffff"
        assert contrast_text(light["surface"]) == "#000000"
        for colors in (dark, light):
            assert validate_custom(colors) == colors
            assert colors["on_primary"] == contrast_text(colors["primary"])
            assert len([key for key in colors if key.startswith("terminal_")]) == 22
    original = palette_colors("olive", build_palette("olive", system))
    editor = ThemeEditor(None, original, system, False)
    editor.source.setText("invalid")
    editor.generate_button.click()
    assert editor.colors == original
    editor.source.setText("#82b7f0")
    editor.mode.setCurrentIndex(1)
    editor.generate_button.click()
    assert editor.colors == generate_theme("#82b7f0", False, system)
    editor.reset_colors()
    assert editor.colors == original
    editor.close()
    app.processEvents()


def test_named_theme_collection_and_json(tmp_path):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import generate_theme
    from gameunfold.ui.theme_collection import decode_theme, encode_theme, read_theme, write_theme

    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    colors = generate_theme("#a7c080", True, original)
    path = tmp_path / "theme.json"
    write_theme(path, "My Olive", colors)
    assert read_theme(path) == ("My Olive", colors)
    assert decode_theme(encode_theme("My Olive", colors).encode()) == ("My Olive", colors)
    window = Window(settings, tmp_path / "library.sqlite3")
    try:
        window.store_named_theme("My Olive", colors)
        assert window.theme.currentData() == "user:My Olive"
        assert window.delete_theme_button.isEnabled()
        window.close()
        second = Window(settings, tmp_path / "library.sqlite3")
        assert second.theme.currentData() == "user:My Olive"
        assert second.theme_data() == ("custom", colors)
        second.close()
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_theme_document_rejects_invalid_name_type():
    import json

    import pytest
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import generate_theme
    from gameunfold.ui.theme_collection import decode_theme, encode_theme

    data = json.loads(encode_theme("Example", generate_theme("#a7c080", True, QPalette())))
    data["name"] = 42
    with pytest.raises(TypeError, match="Theme name must be text"):
        decode_theme(json.dumps(data).encode())


def test_matugen_legacy_palette_mapping():
    import json

    import pytest
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import matugen_colors, validate_custom

    values = {
        "primary": "#adc6ff", "on_primary": "#002e69",
        "surface": "#111827", "on_surface": "#dbeafe",
        "secondary": "#bbc6e4", "tertiary": "#dec0ff", "error": "#ffb4ab",
        "surface_container_lowest": "#0c1422",
    }
    raw = json.dumps({"colors": {"dark": values}}).encode()
    colors = matugen_colors(raw, "#4285f4", True, QPalette())
    assert colors["primary"] == values["primary"]
    assert colors["base"] == values["surface_container_lowest"]
    assert validate_custom(colors) == colors
    with pytest.raises(ValueError):
        matugen_colors(raw, "#4285f4", False, QPalette())
    with pytest.raises(ValueError):
        matugen_colors(b"{}", "#4285f4", True, QPalette())
    with pytest.raises(TypeError, match="Matugen palette must be an object"):
        matugen_colors(b'{"colors":{"dark":[]}}', "#4285f4", True, QPalette())


def test_wallpaper_seed_generation(tmp_path):
    import pytest
    from PySide6.QtGui import QColor, QImage, QPalette

    from gameunfold.ui.theme import ThemeEditor, generate_theme
    from gameunfold.ui.theme_image import image_seeds, read_wallpaper

    app = QApplication.instance() or QApplication([])
    image = QImage(80, 60, QImage.Format.Format_ARGB32)
    image.fill(QColor("#a7c080"))
    for x in range(20):
        for y in range(60):
            image.setPixelColor(x, y, QColor("#4285f4"))
    path = tmp_path / "wallpaper.png"
    assert image.save(str(path))
    seeds = image_seeds(read_wallpaper(path))
    assert seeds[0] == "#a7c080"
    assert "#4285f4" in seeds
    system = QPalette()
    original = generate_theme("#ff0000", True, system)
    editor = ThemeEditor(None, original, system, False)
    editor.load_image(path)
    assert editor.colors["source_color"] == seeds[0]
    assert editor.seed_row.count() >= 2
    editor.select_seed("#4285f4")
    assert editor.colors["source_color"] == "#4285f4"
    editor.reset_colors()
    assert editor.colors == original
    assert editor.seed_row.count() == 0
    invalid = tmp_path / "invalid.png"
    invalid.write_bytes(b"not an image")
    with pytest.raises(ValueError):
        read_wallpaper(invalid)
    editor.load_image(invalid)
    assert editor.colors == original
    image.fill(QColor(0, 0, 0, 0))
    with pytest.raises(ValueError):
        image_seeds(image)
    editor.close()
    app.processEvents()


def test_theme_contrast_audit_and_repair():
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import (
        CONTRAST_PAIRS,
        ContrastDialog,
        contrast_audit,
        contrast_ratio,
        generate_theme,
        repair_contrast_pair,
    )

    app = QApplication.instance() or QApplication([])
    assert contrast_ratio("#000000", "#ffffff") == 21
    assert contrast_ratio("#ffffff", "#ffffff") == 1
    colors = generate_theme("#a7c080", True, QPalette())
    colors["on_primary"] = colors["primary"]
    index = CONTRAST_PAIRS.index(("on_primary", "primary"))
    assert contrast_audit(colors)[index][2] == 1
    repaired = repair_contrast_pair(colors, "on_primary", "primary")
    assert contrast_audit(repaired)[index][2] >= 4.5
    assert repaired["primary"] == colors["primary"]
    assert colors["on_primary"] == colors["primary"]
    dialog = ContrastDialog(None, colors, False)
    dialog.table.selectRow(index)
    assert dialog.fix.isEnabled()
    dialog.fix.click()
    assert contrast_audit(dialog.colors)[index][2] >= 4.5
    assert not dialog.fix.isEnabled()
    dialog.reject()
    assert colors["on_primary"] == colors["primary"]
    app.processEvents()


def test_semantic_theme_application(tmp_path):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import WINDOW_STYLE, generate_theme

    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    try:
        colors = generate_theme("#a7c080", True, original)
        colors["terminal_background"] = "#123456"
        colors["error"] = "#aa3344"
        window.store_named_theme("Semantic test", colors)
        assert "#123456" in window.styleSheet()
        assert "#aa3344" in window.styleSheet()
        assert window.launch.output.property("themeRole") == "terminal"
        window.downloads.fail("Example")
        assert window.downloads.status.property("themeRole") == "error"
        assert window.downloads.summary.property("themeRole") == "tertiary"
        window.theme.setCurrentIndex(window.theme.findData("system"))
        assert window.styleSheet() == WINDOW_STYLE
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_navigation_outline_icons_follow_theme(tmp_path):
    from PySide6.QtGui import QIcon, QPalette

    from gameunfold.ui.app import PAGE_IDS
    from gameunfold.ui.icons import GLYPHS

    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
                    tmp_path / "library.sqlite3")
    try:
        assert set(PAGE_IDS) <= GLYPHS.keys()
        window.theme.setCurrentIndex(window.theme.findData("olive"))
        icons = [window.nav.item(window.nav_rows[key]).icon() for key in PAGE_IDS]
        assert all(not icon.isNull() for icon in icons)
        home = window.nav.item(window.nav_rows["home"]).icon()
        normal = home.pixmap(24, 24, QIcon.Mode.Normal).toImage()
        selected = home.pixmap(24, 24, QIcon.Mode.Selected).toImage()
        assert normal != selected
        window.theme.setCurrentIndex(window.theme.findData("paper"))
        new_home = window.nav.item(window.nav_rows["home"]).icon()
        assert normal != new_home.pixmap(24, 24, QIcon.Mode.Normal).toImage()
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_dashboard_recent_hero(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    home = window.home
    library = window.library.library
    window.show_page("home")
    assert home.continue_panel.isHidden()
    for title, started in (("Alpha", 100), ("Beta", 200)):
        executable = tmp_path / f"{title}.exe"
        executable.write_bytes(b"MZ")
        game_id = library.save(title, executable)
        game = next(g for g in library.list() if g.id == game_id)
        library.record_session(game.prefix_key, 60, started, tmp_path / "launch.log")
    home.refresh()
    assert not home.continue_panel.isHidden()
    assert home.continue_title.text() == "Beta"
    assert home.continue_button.isEnabled()
    calls = []
    window.library.play = lambda game, runner: calls.append(game.id)
    monkeypatch.setattr(window.library, "launch_checks", lambda _: ())
    home.continue_button.click()
    assert calls == [game_id]
    assert window.library.selected().id == game_id
    window.show_page("home")
    home.set_language(True)
    assert home.continue_button.text() == "Играть"
    library.remove(game_id)
    home.refresh()
    assert home.continue_title.text() == "Alpha"
    (tmp_path / "Alpha.exe").unlink()
    home.refresh()
    assert not home.continue_button.isEnabled()
    library.remove(home.continue_id)
    home.refresh()
    assert home.continue_panel.isHidden()
    assert home.continue_id is None
    window.close()
    app.processEvents()


def test_dashboard_responsive_shortcuts(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QBoxLayout

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    home = window.home
    for width, columns in ((400, 1), (650, 2), (1000, 3), (400, 1)):
        home.reflow(width)
        assert home.action_columns == columns
        assert home.metrics.direction() == (
            QBoxLayout.Direction.TopToBottom if columns == 1 else QBoxLayout.Direction.LeftToRight
        )
        assert home.actions.count() == 4
        for index, button in enumerate((*home.buttons.values(), home.more_button)):
            assert home.actions.itemAtPosition(index // columns, index % columns).widget() is button
    window.close()
    app.processEvents()


def test_dashboard_hardware_snapshot(tmp_path, monkeypatch):
    from gameunfold.hardware.probe import Hardware

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    home = window.home
    home.set_language(False)
    assert "not checked yet" in home.hardware_summary.text()
    snapshot = Hardware(
        "Test CPU", 8, 16, 32 * 1024**3, 12 * 1024**3,
        None, "test", None, None, (NVIDIA,),
    )
    window.hardware.accept(snapshot)
    assert "Test CPU" in home.hardware_summary.text()
    assert "32.0 GiB" in home.hardware_summary.text()
    assert "12.0 GiB" in home.hardware_summary.text()
    assert NVIDIA.name in home.hardware_summary.text()
    home.set_language(True)
    assert "Последний снимок" in home.hardware_summary.text()
    window.hardware.fail("unavailable")
    assert "недоступен" in home.hardware_summary.text()
    assert "Test CPU" not in home.hardware_summary.text()
    window.close()
    app.processEvents()


def test_dashboard_storage_snapshot(tmp_path, monkeypatch):
    from gameunfold.storage.inventory import Filesystem, Inventory
    from gameunfold.storage.report import StorageReport

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    home = window.home
    home.set_language(False)
    assert "not scanned yet" in home.storage_summary.text()
    gib = 1024**3
    fs = Filesystem(1, tmp_path, 100 * gib, 12 * gib, 8 * gib)
    report = StorageReport(Inventory((), (fs,), False))
    window.storage.accept(report)
    assert "Last storage scan" in home.storage_summary.text()
    assert home.storage_rows.count() == 2
    label = home.storage_rows.itemAt(0).widget()
    assert "8.00 GiB" in label.text()
    assert "low space" in label.text()
    assert home.storage_rows.itemAt(1).widget().value() == 880
    window.storage.fail("unavailable")
    assert "refresh failed" in home.storage_summary.text()
    assert home.storage_rows.count() == 2
    home.set_language(True)
    assert "мало места" in home.storage_rows.itemAt(0).widget().text()
    window.storage.accept(StorageReport(Inventory((), (), True)))
    assert "неполный отчёт" in home.storage_summary.text()
    assert home.storage_rows.count() == 0
    window.storage.report_changed.emit(None, False)
    assert "ещё не проверено" in home.storage_summary.text()
    window.close()
    app.processEvents()

def test_dashboard_gpu_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    home = window.home
    launch = window.launch
    home.set_language(False)
    assert "No GPU observations" in home.gpu_summary.text()
    sample = {
        "expected": None, "observed": [], "status": "unknown", "samples": 1,
        "peaks": {}, "error": None,
        "latest": {"status": "unknown", "metrics": [
            {"name": "Test GPU", "pci": "0000:01:00.0", "load": 0,
             "used_mib": 512, "total_mib": 8192, "temperature": None},
        ]},
    }
    with monkeypatch.context() as patch:
        patch.setattr(launch, "thread", object())
        patch.setattr(launch, "operation", "launch")
        launch.monitor_changed.emit(sample)
        assert "Launch in progress" in home.gpu_summary.text()
        assert "GPU 0%" in home.gpu_summary.text()
        assert "512 MiB / 8192 MiB | —" in home.gpu_summary.text()
        assert "not game-only" in home.gpu_summary.text()
        launch.monitor_data = None
        launch.publish_monitor_snapshot()
        assert "No device metrics" in home.gpu_summary.text()
        assert "Test GPU" not in home.gpu_summary.text()
        launch.monitor_changed.emit(sample)
        launch.monitor_changed.emit({**sample, "history": []})
        assert "Last launch" in home.gpu_summary.text()
    launch.publish_monitor_snapshot()
    assert "Last launch" in home.gpu_summary.text()
    home.set_language(True)
    assert "Последний запуск" in home.gpu_summary.text()
    launch.monitor_changed.emit({**sample, "latest": None, "error": "unavailable"})
    assert "Ошибка мониторинга" in home.gpu_summary.text()
    assert "Test GPU" not in home.gpu_summary.text()
    window.close()
    app.processEvents()

def test_dashboard_content_priority_and_system_reflow(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QBoxLayout

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    home = window.home
    layout = home.dashboard_layout
    assert home.header.indexOf(home.add_game_button) >= 0
    assert layout.indexOf(home.continue_panel) < layout.indexOf(home.quick_label)
    assert layout.indexOf(home.quick_label) < layout.indexOf(home.recent)
    assert layout.indexOf(home.recent) < layout.indexOf(home.favorites)
    assert layout.indexOf(home.favorites) < layout.indexOf(home.system_label)
    assert home.system_panels.indexOf(home.hardware_panel) == 0
    assert home.system_panels.indexOf(home.storage_panel) == 1
    for width in (400, 700, 900, 1200, 400):
        home.reflow(width)
        vertical = QBoxLayout.Direction.TopToBottom
        horizontal = QBoxLayout.Direction.LeftToRight
        assert home.header.direction() == (vertical if width < 520 else horizontal)
        assert home.hero_actions.direction() == (vertical if width < 520 else horizontal)
        assert home.system_panels.direction() == (vertical if width < 850 else horizontal)
        assert home.hardware_actions.direction() == (
            horizontal if 520 <= width < 850 or width >= 1100 else vertical
        )
        assert home.hero_actions.count() == 2
        assert home.system_panels.count() == 2
        assert home.hardware_actions.count() == 2
    home.set_language(True)
    assert home.quick_label.text() == "Быстрые действия"
    assert home.system_label.text() == "Обзор системы"
    window.close()
    app.processEvents()


def test_friendly_tool_cards_and_shared_style(tmp_path, monkeypatch):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import WINDOW_STYLE

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    try:
        page = window.tools
        page.set_language(False)
        assert set(page.cards) == set(page.entries)
        for key, (button, description) in page.entries.items():
            card = page.cards[key]
            assert card.objectName() == "toolCard"
            assert card.isAncestorOf(button)
            assert card.isAncestorOf(description)
            assert page.titles[key].objectName() == "sectionHeading"
            assert button.text() == "Open: " + page.titles[key].text()
        page.set_language(True)
        assert page.entries["hardware"][0].text() == "Открыть: Оборудование"
        assert page.titles["hardware"].text() == "Оборудование"
        for mode in ("system", "graphite", "paper"):
            window.theme.setCurrentIndex(window.theme.findData(mode))
            assert WINDOW_STYLE in window.styleSheet()
            assert "QFrame#toolCard" in window.styleSheet()
            assert 'QPushButton[primaryAction="true"]:focus' in window.styleSheet()
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_simple_navigation_preserves_hidden_routes_and_mode(tmp_path, monkeypatch):
    from gameunfold.ui.app import BASIC_NAV, PAGE_IDS

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    database = tmp_path / "library.sqlite3"
    window = Window(settings, database)
    calls = []
    monkeypatch.setattr(window, "page_changed", calls.append)

    def visible():
        return {key for key, row in window.nav_rows.items() if not window.nav.item(row).isHidden()}

    assert visible() == BASIC_NAV
    assert not window.advanced_navigation
    window.show_page("launch")
    assert visible() == BASIC_NAV | {"launch"}
    assert window.current_page() == "launch"
    window.navigation_mode.click()
    assert visible() == set(PAGE_IDS)
    assert settings.value("ui/advanced_navigation", type=bool)
    window.navigation_mode.click()
    assert visible() == BASIC_NAV | {"launch"}
    assert window.current_page() == "launch"
    window.language.setCurrentIndex(window.language.findData("ru"))
    assert window.current_page() == "launch"
    assert window.navigation_mode.text() == "Расширенное меню"
    assert len(calls) == 1
    window.show_page("home")
    assert visible() == BASIC_NAV
    for key in ("steam", "installations", "proton", "prefixes"):
        window.show_page(key)
        assert visible() == BASIC_NAV | {key}
        assert window.current_page() == key
    window.navigation_mode.click()
    window.close()
    app.processEvents()
    restored = Window(settings, database)
    try:
        assert restored.advanced_navigation
        assert all(not restored.nav.item(row).isHidden() for row in restored.nav_rows.values())
    finally:
        restored.close()
        app.processEvents()


def test_dashboard_progressive_disclosure(tmp_path, monkeypatch):
    from gameunfold.storage.inventory import Filesystem, Inventory
    from gameunfold.storage.report import StorageReport

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
                    tmp_path / "library.sqlite3")
    home = window.home
    home.set_language(False)
    assert home.system_details.isHidden()
    assert home.system_hint.isHidden()
    assert set(home.buttons) == {"library", "installations", "steam"}
    assert set(home.extra_actions) == {"downloads", "proton", "diagnostics"}
    assert home.recent.height() == 36
    assert home.favorites.height() == 36
    routes = []
    home.navigate = routes.append
    for action in home.extra_actions.values():
        action.trigger()
    assert routes == ["downloads", "proton", "diagnostics"]
    home.set_storage(StorageReport(Inventory((), (
        Filesystem(1, tmp_path, 100, 8, 5),
    ), False)))
    assert not home.system_hint.isHidden()
    assert "Low disk space" in home.system_hint.text()
    home.set_gpu(None, True)
    assert "launch in progress" in home.system_hint.text()
    home.system_toggle.click()
    assert not home.system_details.isHidden()
    assert "Hide" in home.system_toggle.text()
    home.set_language(True)
    assert not home.system_details.isHidden()
    assert "Мало места" in home.system_hint.text()
    home.system_toggle.click()
    assert home.system_details.isHidden()
    home.set_storage(None)
    home.set_gpu(None, False)
    assert home.system_hint.isHidden()
    window.close()
    app.processEvents()


def test_library_friendly_browse_and_import_menu(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.library
    window.show_page("library")
    assert page.add.isHidden()
    assert page.folder.isHidden()
    assert page.details.isHidden()
    assert page.selection_summary.isHidden()
    calls = []
    # Replace the existing dialog routes without opening native dialogs.
    page.add.clicked.disconnect()
    page.folder.clicked.disconnect()
    page.add.clicked.connect(lambda: calls.append("exe"))
    page.folder.clicked.connect(lambda: calls.append("folder"))
    page.import_actions["exe"].trigger()
    page.import_actions["folder"].trigger()
    assert calls == ["exe", "folder"]
    exe = tmp_path / "Demo.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Demo", exe)
    page.refresh()
    assert "Demo" in page.selection_summary.text()
    assert str(exe) not in page.selection_summary.text()
    assert str(exe) in page.details.text()
    assert page.advanced.isHidden()
    assert page.advanced.widget(0).isAncestorOf(page.edit)
    page.detail_button.click()
    assert str(exe) in page.game_technical.text()
    page.close_game_page()
    exe.unlink()
    page.controls()
    assert "EXE missing" in page.selection_summary.text()
    assert not page.play_button.isEnabled()
    page.set_language(True)
    assert page.import_actions["exe"].text() == page.add.text()
    assert "EXE недоступен" in page.selection_summary.text()
    page.search.setText("missing")
    assert page.selection_summary.isHidden()
    window.close()
    app.processEvents()


def test_game_detail_progressive_disclosure(tmp_path, monkeypatch):
    from gameunfold.library.steam import scan_steam

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
                    tmp_path / "library.sqlite3")
    page = window.library
    exe = tmp_path / "Demo.exe"
    exe.write_bytes(b"MZ")
    page.library.save("Demo", exe)
    window.show_page("library")
    page.open_game_page()
    assert page.game_tabs.currentIndex() == 0
    assert page.game_tabs.tabBar().isHidden()
    assert all(not page.game_tabs.isTabVisible(i) for i in range(1, 4))
    assert page.game_play.isEnabled()
    assert "Proton" not in page.game_summary.text()
    page.game_settings_button.click()
    assert all(page.game_tabs.isTabVisible(i) for i in range(4))
    page.game_tabs.setCurrentIndex(3)
    assert str(exe) in page.game_technical.text()
    page.set_language(True)
    assert page.game_settings_button.isChecked()
    assert page.game_tabs.currentIndex() == 3
    page.game_settings_button.click()
    assert page.game_tabs.currentIndex() == 0
    exe.unlink()
    page.controls()
    assert "недоступен" in page.game_notice.text()
    assert not page.game_play.isEnabled()
    page.close_game_page()
    root = tmp_path / "steam"
    apps = root / "steamapps"
    (apps / "common/Demo").mkdir(parents=True)
    (apps / "appmanifest_100.acf").write_text(
        '"AppState" { "appid" "100" "name" "Steam demo" "installdir" "Demo" "StateFlags" "4" }'
    )
    scan = scan_steam((root,))
    assert len(scan.games) == 1
    window.steam_records.add(scan.games[0])
    page.refresh()
    page.list.setCurrentRow(len(page.games))
    page.open_game_page()
    assert page.views.currentWidget() is page.steam_page
    assert page.steam_details_panel.isHidden()
    assert page.steam_source.text() == "Steam"
    page.steam_settings_button.click()
    assert not page.steam_details_panel.isHidden()
    assert "AppID: 100" in page.steam_location.text()
    page.close_game_page()
    page.open_game_page()
    assert page.steam_details_panel.isHidden()
    window.close()
    app.processEvents()


def test_installation_friendly_summary_and_report(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    page = window.analysis
    window.show_page("installations")
    assert page.tools_panel.isHidden()
    assert page.history.isHidden()
    assert page.install_button.isHidden()
    assert page.import_button.isHidden()
    assert "Choose a folder or archive" in page.result_summary.text()
    folder = tmp_path / "payload"
    folder.mkdir()
    (folder / "archive.zip").write_bytes(bytes((80, 75, 3, 4)))
    page.accept_result(scan(folder))
    assert not page.history.isHidden()
    assert "payload" in page.result_summary.text()
    assert "Select archive for extraction" in page.result_summary.text()
    assert page.tools_panel.isHidden()
    page.tools_toggle.click()
    assert not page.tools_panel.isHidden()
    assert "Archive" in page.output.toPlainText()
    page.set_language(True)
    assert "Выбрать архив для распаковки" in page.result_summary.text()
    assert not page.tools_panel.isHidden()
    page.tools_toggle.click()
    page.operation_failed("fixture error")
    assert "fixture error" in page.result_summary.text()
    assert not page.tools_panel.isHidden()
    assert "fixture error" in page.output.toPlainText()
    window.close()
    app.processEvents()


def test_download_contextual_actions_and_verified_progress(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from gameunfold.ui.downloads import DownloadsPage

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    page = DownloadsPage(tmp_path / "downloads")
    assert page.table.isHidden()
    assert page.table.isColumnHidden(5) and page.table.isColumnHidden(6)
    row = {
        "key": "demo", "name": "Demo", "folder": str(tmp_path), "state": "paused",
        "progress": 100, "cached": True, "done": 100, "total": 100,
        "analysis_ready": False, "down": 0, "up": 0, "peers": 0, "seeds": 0,
        "eta": None, "error": "",
    }
    checked = []
    page.engine = SimpleNamespace(poll=lambda: None, rows=lambda: [row],
                                  recheck=checked.append)
    page.refresh()
    assert not page.table.isHidden()
    assert page.table.item(0, 1).text() == "Check pending"
    assert page.table.cellWidget(0, 2).format() == "100.0% *"
    assert not page.verify_button.isHidden()
    assert not page.analysis_button.isEnabled()
    page.verify_button.click()
    assert checked == ["demo"]
    row.update(state="checking_files", cached=False)
    page.refresh()
    assert not page.pause.isHidden()
    assert page.verify_button.isHidden()
    assert "Checking files" in page.selection_hint.text()
    row.update(state="complete", analysis_ready=True)
    page.refresh()
    assert page.analysis_button.isEnabled()
    assert not page.analysis_button.isHidden()
    assert page.verify_button.isHidden()
    assert page.table.item(0, 1).text() == "Ready to review"
    page.more.click()
    assert not page.table.isColumnHidden(5)
    assert not page.table.isColumnHidden(6)
    page.set_language(True)
    assert page.more.isChecked()
    assert page.table.item(0, 1).text() == "Готово к анализу"
    page.more.click()
    assert page.table.isColumnHidden(5)
    row.update(state="downloading", analysis_ready=False, progress=50, down=1024**2, eta=3700)
    page.refresh()
    assert page.table.item(0, 4).text() == "1.0 MiB/s"
    assert page.table.item(0, 7).text() == "1 ч 01 мин"
    assert not page.pause.isHidden()
    assert page.analysis_button.isHidden()
    page.engine = None
    page.controls()
    assert page.table.isHidden()
    page.close()
    app.processEvents()


def test_storage_friendly_drive_overview_and_details(tmp_path, monkeypatch):
    from gameunfold.storage.inventory import Filesystem, Inventory, Target, Usage
    from gameunfold.storage.report import StorageReport

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
                    tmp_path / "library.sqlite3")
    page = window.storage
    window.show_page("storage")
    assert page.tabs.isHidden()
    assert "Scan storage" in page.drive_hint.text()
    assert not page.review_button.isEnabled()
    gib = 1024**3
    filesystems = tuple(
        Filesystem(i, tmp_path / str(i), 100 * gib, free * gib, available * gib)
        for i, free, available in ((1, 50, 45), (2, 12, 8), (3, 30, 25), (4, 20, 15))
    )
    report = StorageReport(Inventory((
        Usage(Target("cache", "Cache", tmp_path), 1, 1024, 4096),
    ), filesystems, False))
    page.accept(report)
    page.controls()
    assert not page.tabs.isHidden()
    assert "Low space: 1" in page.drive_hint.text()
    assert "Showing 3" in page.drive_hint.text()
    assert page.drive_rows.count() == 6
    assert "8.00 GiB" in page.drive_rows.itemAt(0).widget().text()
    assert page.drive_rows.itemAt(1).widget().value() == 880
    assert not page.tabs.isTabVisible(1)
    assert not page.tabs.isTabVisible(2)
    assert page.categories.isColumnHidden(1)
    assert page.categories.isColumnHidden(3)
    assert page.categories.cellWidget(0, 4).value() == 1000
    assert page.filesystems.rowCount() == 4
    page.details_toggle.click()
    assert page.tabs.isTabVisible(1)
    assert page.tabs.isTabVisible(2)
    page.tabs.setCurrentIndex(2)
    page.set_language(True)
    assert page.tabs.currentIndex() == 2
    assert "Мало места: 1" in page.drive_hint.text()
    page.details_toggle.click()
    assert page.tabs.currentIndex() == 0
    page.review_button.click()
    assert page.tabs.currentIndex() == 3
    assert not page.clean_button.isEnabled()
    page.fail("fixture error")
    assert page.report is report
    assert page.drive_rows.count() == 6
    assert "fixture error" in page.status.text()
    window.close()
    app.processEvents()


def test_proton_friendly_versions_and_provider_guard(tmp_path, monkeypatch):
    from gameunfold.runners.cachyos_catalog import CachyRelease
    from gameunfold.runners.proton import Proton
    from gameunfold.runners.providers import ProviderRelease
    from gameunfold.ui.proton import ProtonPage

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    page = ProtonPage(settings)
    page.root = tmp_path / "managed"
    assert page.details_panel.isHidden()
    assert page.installed_list.isHidden()
    assert page.release_list.isHidden()
    assert page.progress_bar.isHidden()
    path = page.root / "GE-Proton10-1"
    page.installed = [Proton("GE-Proton10-1", path, "managed")]
    page.populate()
    assert not page.installed_list.isHidden()
    assert "GameUnfold" in page.installed_list.item(0).text()
    assert str(path) not in page.installed_list.item(0).text()
    page.default_button.click()
    assert page.preferred() == str(path)
    assert "Default" in page.installed_list.item(0).text()
    assert not page.remove_button.isEnabled()
    page.details_toggle.click()
    assert str(path) in page.installed_list.item(0).text()
    assert page.clear_button.isEnabled()
    page.clear_button.click()
    assert not page.preferred()
    page.details_toggle.click()
    release = CachyRelease("cachyos-10.0-20260101-slr",
                           "proton-cachyos-10.0-20260101-slr-x86_64_v3.tar.xz",
                           1024**2, "a" * 64, "")
    page.release_source = "cachyos"
    page.provider.setCurrentIndex(page.provider.findData("cachyos"))
    page.releases = [release]
    page.cpu_architectures = {"x86_64"}
    page.populate()
    assert release.tag in page.release_list.item(0).text()
    assert release.archive not in page.release_list.item(0).text()
    assert not page.install_button.isEnabled()
    assert "CPU support" in page.release_hint.text()
    page.cpu_architectures.add("x86_64_v3")
    page.controls()
    assert page.install_button.isEnabled()
    page.provider.setCurrentIndex(page.provider.findData("em"))
    assert not page.install_button.isEnabled()
    confirmations = []
    monkeypatch.setattr(page, "confirm", lambda *_: confirmations.append(True) or False)
    page.install_selected()
    assert not confirmations
    page.release_source = "em"
    page.releases = [ProviderRelease("em", "EM-10", "proton-EM-10.tar.xz", 1024**2, "a" * 64, "")]
    page.populate()
    assert not page.install_button.isEnabled()
    assert "Catalog only" in page.release_hint.text()
    page.set_language(True)
    assert "Только каталог" in page.release_hint.text()
    assert page.details_panel.isHidden()
    page.close()
    app.processEvents()


def test_hardware_friendly_snapshot_and_monitor(tmp_path, monkeypatch):
    from dataclasses import replace

    from gameunfold.graphics.simulation import NVIDIA
    from gameunfold.hardware.probe import Hardware
    from gameunfold.ui.hardware import HardwarePage

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    page = HardwarePage()
    assert page.output.isHidden()
    assert all(frame.isHidden() for frame, _, _ in page.cards)
    gpu = replace(NVIDIA, vram_bytes=12227 * 1024**2)
    snapshot = Hardware("Test CPU", 6, 12, 32 * 1024**3, 16 * 1024**3,
                        "Test Linux", "kernel", "wayland", "KDE", (gpu,))
    page.accept(snapshot)
    assert all(not frame.isHidden() for frame, _, _ in page.cards)
    assert "Test CPU" in page.cards[0][2].text()
    assert "32.00 GiB" in page.cards[1][2].text()
    assert "11.94 GiB" in page.cards[2][2].text()
    assert gpu.pci not in page.cards[2][2].text()
    page.details_toggle.click()
    assert not page.output.isHidden()
    assert gpu.pci in page.output.toPlainText()
    page.set_gpu({"latest": {"metrics": [
        {"name": gpu.name, "load": 75, "used_mib": 4096, "total_mib": 12227, "temperature": 60},
    ]}}, True)
    assert "75%" in page.monitor_summary.text()
    assert "Whole-device" in page.monitor_summary.text()
    page.set_language(True)
    assert "Мониторинг GPU" == page.monitor_heading.text()
    assert not page.output.isHidden()
    page.fail("fixture error")
    assert "fixture error" in page.summary.text()
    assert "Прежний снимок" in page.summary.text()
    assert gpu.pci in page.output.toPlainText()
    assert page.snapshot is snapshot
    page.close()
    app.processEvents()


def test_graphics_disclosure_and_exit_simulation(tmp_path, monkeypatch):
    from gameunfold.ui.gpu import GPUPage

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    page = GPUPage(settings)
    page.gpus = (NVIDIA,)
    page.loaded = True
    page.populate()
    assert page.developer_panel.isHidden()
    assert page.output.isHidden()
    assert "NVIDIA" in page.summary.text()
    assert "not implemented" not in page.output.toPlainText()
    page.choice.setCurrentIndex(page.choice.findData(NVIDIA.pci))
    page.developer_toggle.click()
    page.mode.setCurrentIndex(page.mode.findData("amd_amd"))
    assert page.report["simulation"]
    assert "SIMULATION" in page.summary.text()
    page.choice.setCurrentIndex(page.choice.findData("system"))
    assert settings.value("graphics/preferred") == NVIDIA.pci
    page.developer_toggle.click()
    assert page.developer_panel.isHidden()
    assert not page.simulated
    assert page.choice.currentData() == NVIDIA.pci
    page.details_toggle.click()
    assert not page.output.isHidden()
    assert page.copy_button.isEnabled()
    page.set_language(True)
    assert "ещё не реализован" not in page.output.toPlainText()
    assert not page.output.isHidden()
    page.close()
    app.processEvents()


def test_diagnostics_summary_and_report_disclosure(tmp_path, monkeypatch):
    from gameunfold.hardware.diagnostics import CommandResult, Diagnostics, NvidiaDevice
    from gameunfold.ui.diagnostics import DiagnosticsPage

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    page = DiagnosticsPage()
    assert page.output.isHidden()
    assert not page.copy_button.isEnabled()
    data = Diagnostics(
        CommandResult("ok"), (NvidiaDevice("0000:07:00.0", "RTX 5070", "580", 12227),),
        CommandResult("ok"), "1.4", (), CommandResult("missing"),
        ("libvulkan.so.1",), {"umu-run": "/test/umu-run", "mangohud": None},
    )
    page.accept(data)
    assert "Vulkan: Check completed" in page.summary.text()
    assert "OpenGL / GLX: Utility not installed" in page.summary.text()
    assert "12227 MiB" in page.summary.text()
    assert "1 / 4" in page.summary.text()
    assert "do not prove game compatibility" in page.summary.text()
    assert page.output.isHidden()
    page.details_toggle.click()
    assert not page.output.isHidden()
    assert "/test/umu-run" in page.output.toPlainText()
    page.copy_button.click()
    assert QApplication.clipboard().text() == page.output.toPlainText()
    page.set_language(True)
    assert "Проверка выполнена" in page.summary.text()
    assert not page.output.isHidden()
    page.fail("fixture failure")
    assert "fixture failure" in page.summary.text()
    page.close()
    app.processEvents()


def test_launch_friendly_readiness_options_and_logs(tmp_path, monkeypatch):
    from gameunfold.runners.proton import Proton
    from gameunfold.ui import launch as launch_ui

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(launch_ui.shutil, "which", lambda name: "/test/" + name)
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    runner = Proton("GE-Proton", tmp_path / "proton", "managed")
    settings.setValue("proton/default", str(runner.path))
    page = launch_ui.LaunchPage(settings)
    assert page.options_panel.isHidden()
    assert page.log_panel.isHidden()
    assert page.stop_button.isHidden()
    assert not page.start_button.isEnabled()
    page.operation = "scan"
    page.accept([runner])
    assert page.runner.currentData() == str(runner.path)
    assert page.status.text() == "Proton version selected"
    page.exe.setText(str(tmp_path / "game.exe"))
    assert page.start_button.isEnabled()
    assert "Ready for launch confirmation" in page.readiness.text()
    page.options_toggle.click()
    page.network_isolation.setChecked(True)
    assert page.process_isolation.isChecked()
    page.options_toggle.click()
    assert page.options_panel.isHidden()
    assert "network namespace" in page.options_summary.text()
    assert page.network_isolation.isChecked()
    page.update_monitor({
        "expected": NVIDIA.pci, "observed": [], "status": "unknown", "samples": 1,
        "peaks": {}, "latest": {"metrics": [], "nvidia_status": "missing"}, "error": None,
    })
    assert "Unconfirmed" in page.monitor_summary.text()
    assert "not game-only" in page.monitor_summary.text()
    page.log_toggle.click()
    assert not page.log_panel.isHidden()
    assert "Requested:" in page.monitor_view.toPlainText()
    page.operation = "launch"
    page.accept((0, False))
    assert "gameplay not verified" in page.status.text()
    page.accept((1, False))
    assert page.status.property("themeRole") == "error"
    assert "Nonzero exit" in page.status.text()
    page.update_diagnosis((analyze("VK_ERROR_DEVICE_LOST", exit_code=1), None, None))
    assert "Launch failed" in page.diagnosis_summary.text()
    assert page.diagnosis_button.isEnabled()
    page.set_language(True)
    assert "Ошибка запуска" in page.diagnosis_summary.text()
    assert not page.log_panel.isHidden()
    page.close()
    app.processEvents()


def test_categorized_settings_and_navigation_sync(tmp_path, monkeypatch):
    from PySide6.QtGui import QPalette

    from gameunfold.ui.theme import generate_theme

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    try:
        window.show_page("settings")
        assert window.current_page() == "settings"
        assert window.settings_heading.text() == "Settings"
        assert window.theme_tools_panel.isHidden()
        assert window.developer_settings_panel.isHidden()
        assert not window.advanced_menu_check.isChecked()
        window.advanced_menu_check.click()
        assert window.advanced_navigation
        assert not window.nav.item(window.nav_rows["graphics"]).isHidden()
        window.navigation_mode.click()
        assert not window.advanced_menu_check.isChecked()
        assert not settings.value("ui/advanced_navigation", type=bool)
        window.theme_tools_toggle.click()
        assert not window.theme_tools_panel.isHidden()
        assert window.delete_theme_button.isHidden()
        colors = generate_theme("#a7c080", True, original)
        window.store_named_theme("Fixture theme", colors)
        assert window.delete_theme_button.isEnabled()
        assert not window.delete_theme_button.isHidden()
        window.developer_settings_toggle.click()
        assert not window.developer_settings_panel.isHidden()
        window.language.setCurrentIndex(window.language.findData("ru"))
        assert window.settings_heading.text() == "Настройки"
        assert window.appearance_heading.text() == "Оформление"
        assert not window.theme_tools_panel.isHidden()
        assert not window.developer_settings_panel.isHidden()
        assert window.current_page() == "settings"
        window.theme.setCurrentIndex(window.theme.findData("system"))
        assert window.delete_theme_button.isHidden()
        assert "Fixture theme" in window.theme_collection
        window.close()
        second = Window(settings, tmp_path / "library.sqlite3")
        try:
            assert second.language.currentData() == "ru"
            assert second.theme.currentData() == "system"
            assert second.theme_tools_panel.isHidden()
            assert second.developer_settings_panel.isHidden()
            assert "Fixture theme" in second.theme_collection
        finally:
            second.close()
    finally:
        window.close()
        app.setPalette(original)
        app.processEvents()


def test_regular_library_launch_stays_in_library(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = Window(settings, tmp_path / "library.sqlite3")
    executable = tmp_path / "Game.exe"
    executable.write_bytes(b"MZ")
    window.library.library.save("Game", executable)
    window.show_page("library")
    game = window.library.selected()
    monkeypatch.setattr(window.launch, "launch_exe", lambda *args, **kwargs: True)
    window.play_library_game(game, "/runner")
    assert window.current_page() == "library"
    assert window.return_page == "library"
    window.return_from_launch(False)
    assert window.current_page() == "library"
    assert window.return_page is None
    window.play_library_game(game, "/runner", executable="/other.exe")
    assert window.current_page() == "launch"
    window.close()
    app.processEvents()


def test_test_launch_arguments_and_user_stop(tmp_path, monkeypatch):
    from gameunfold.ui.launch import LaunchPage

    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    page = LaunchPage(settings)
    page.exe.setText("/test/demo.exe")
    page.runner.addItem("Runner", "/test/runner")
    confirmed = []
    monkeypatch.setattr(page, "launch_exe", lambda *_args, **kwargs: confirmed.append(kwargs))
    page.test_arguments.setText('-dx11 "argument with spaces" ""')
    page.start_game()
    assert confirmed[-1]["test_arguments"] == ("-dx11", "argument with spaces", "")
    page.test_arguments.setText('"unterminated')
    page.start_game()
    assert len(confirmed) == 1
    page.set_language(True)
    assert "Аргументы" in page.test_arguments_label.text()
    page.operation = "launch"
    page.accept((241, True))
    assert "Остановлено пользователем" in page.status.text()
    assert "241" in page.status.text()
    assert "Ненулевой код" not in page.status.text()
    page.accept((241, False))
    assert "Ненулевой код" in page.status.text()
    page.close()
    app.processEvents()

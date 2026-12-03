import pytest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox

from gameunfold.library.environment import EnvironmentVariable
from gameunfold.ui.environment import EnvironmentDialog


@pytest.mark.parametrize("ru", [False, True])
def test_environment_editor_save_cancel_and_invalid(ru, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    original = (EnvironmentVariable("DXVK_HUD", "fps"),)
    dialog = EnvironmentDialog(original, ru)
    dialog.table.item(0, 2).setText("full")
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.entries == original
    dialog.close()

    dialog = EnvironmentDialog(original, ru)
    dialog.add_row("PATH", "/tmp")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog.error.text() == (
        "Неподдерживаемая переменная запуска: PATH" if ru else
        "Unsupported launch environment variable: PATH"
    )
    dialog.table.cellWidget(1, 0).setChecked(False)
    dialog.table.item(0, 2).setText("full")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.entries == (
        EnvironmentVariable("DXVK_HUD", "full"),
        EnvironmentVariable("PATH", "/tmp", False),
    )
    dialog.close()
    app.processEvents()


@pytest.mark.parametrize("ru", [False, True])
def test_environment_editor_small_window_keeps_actions_visible(ru, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    dialog = EnvironmentDialog((EnvironmentVariable("DXVK_HUD", "fps"),), ru)
    try:
        dialog.resize(420, 240)
        dialog.show()
        app.processEvents()
        assert dialog.form_scroll.widget().isAncestorOf(dialog.table)
        assert not dialog.form_scroll.isAncestorOf(dialog.buttons)
        for standard in (QDialogButtonBox.StandardButton.Save, QDialogButtonBox.StandardButton.Cancel):
            button = dialog.buttons.button(standard)
            assert button.isVisible()
            assert dialog.rect().contains(button.mapTo(dialog, button.rect().bottomRight()))
        dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel).click()
        assert dialog.result() == QDialog.DialogCode.Rejected
    finally:
        dialog.close()
        app.processEvents()

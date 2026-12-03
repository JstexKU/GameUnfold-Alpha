"""Container Alpha GUI acceptance, including an absent optional system UMU."""
import os
import shutil
import sys
import time
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gameunfold.runners import umu
from gameunfold.ui.proton import ProtonPage


def main():
    root = Path(sys.argv[1]).resolve(strict=True)
    assert root.is_dir() and not any(root.iterdir())
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        folder = root / key.lower()
        folder.mkdir()
        os.environ[key] = str(folder)
    assert not umu.is_flatpak() and umu.MANAGED_UMU_PAUSED
    system = shutil.which("umu-run")
    assert umu.selected_version() == "system"
    print("Container system UMU:", system, flush=True)
    saved = umu.managed_umu_root() / "1.4.4"
    saved.mkdir(parents=True)
    executable = saved / "umu-run"
    executable.write_bytes(b"preserved user data")
    selection = umu.selection_path()
    selection.parent.mkdir(parents=True, exist_ok=True)
    selection.write_text("1.4.4\n")
    assert umu.resolve_umu() is None
    assert umu.list_releases() == []
    app = QApplication([])
    settings = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
    page = ProtonPage(settings)
    page.show()
    deadline = time.monotonic() + 120
    while page.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert not page.busy
    page.umu_toggle.click()
    assert page.umu_panel.isVisible()
    assert not page.umu_find.isEnabled()
    assert not page.umu_install_button.isEnabled()
    assert page.umu_versions.findData("1.4.4") == -1
    assert umu.selected_version() == "1.4.4"
    page.confirm = lambda *_: True
    page.umu_versions.setCurrentIndex(page.umu_versions.findData("system"))
    assert page.umu_select_button.isEnabled()
    page.umu_select_button.click()
    assert umu.selected_version() == "system" and umu.resolve_umu() == system
    if system is None:
        assert umu.resolve_umu() is None
        assert umu.selected_version() == "system"
    assert executable.read_bytes() == b"preserved user data"
    page.close()
    app.processEvents()
    print("PASS: container Alpha UMU pause and explicit GUI system selection", flush=True)


if __name__ == "__main__":
    main()

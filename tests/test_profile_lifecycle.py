"""Exercise the actual launcher lifecycle in disposable, isolated subprocesses."""
import os
import sqlite3
import subprocess
import sys
from contextlib import closing

from PySide6.QtCore import QSettings

from gameunfold.library.local import Library
from gameunfold.storage import profile_backup, profile_relocation, profile_restore
from gameunfold.storage.paths import Paths

LAUNCHER = r"""
import os
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from gameunfold.ui.app import Window, main
from gameunfold.ui.downloads import DownloadsPage
from gameunfold.ui.profile_backup import ProfileProgress

# Avoid opening a torrent network session in this profile-only regression.
DownloadsPage.connect_engine = lambda self: None
mode = os.environ["GU_TEST_MODE"]
show = Window.show
finished = ProfileProgress.finished_operation


def complete(self):
    finished(self)
    print("PROFILE_RESULT_OK" if self.worker.count is not None else "PROFILE_RESULT_FAILED",
          flush=True)
    self.close_button.click()


def warning(*args, **kwargs):
    print("PROFILE_WARNING", flush=True)
    return QMessageBox.StandardButton.Ok


def ready(self):
    show(self)

    def action():
        if mode == "export":
            self.request_profile_export(Path(os.environ["GU_TEST_OUTPUT"]))
        elif mode == "restore":
            self.request_profile_restore(
                Path(os.environ["GU_TEST_SOURCE"]), Path(os.environ["GU_TEST_OUTPUT"]),
                os.environ["GU_TEST_PIN"],
            )
        elif mode == "restart":
            games = self.library.library.list()
            if (len(games) == 1 and games[0].title == os.environ["GU_TEST_TITLE"]
                    and games[0].executable == os.environ["GU_TEST_EXE"]
                    and not self.settings.contains("launch/trusted/test")):
                print("PROFILE_RESTART_OK", flush=True)
            else:
                print("PROFILE_RESTART_FAILED", flush=True)
            self.close()
        else:
            print("UNEXPECTED_STARTUP", flush=True)
            self.close()

    QTimer.singleShot(0, action)


Window.show = ready
ProfileProgress.finished_operation = complete
QMessageBox.warning = warning
raise SystemExit(main())
"""

CRASH = r"""
import os
from pathlib import Path

from gameunfold.storage import profile_restore as restore
from gameunfold.storage.paths import Paths

original = restore.replace_one


def interrupt(paths, source, name, expected):
    original(paths, source, name, expected)
    if name == "data/library.sqlite3":
        # Exit without executing Python cleanup or exception handlers.
        os._exit(79)


restore.replace_one = interrupt
paths = Paths.discover()
with restore.profile_lock(paths):
    restore.restore_locked(
        paths, Path(os.environ["GU_TEST_SOURCE"]), Path(os.environ["GU_TEST_OUTPUT"]),
        os.environ["GU_TEST_PIN"],
    )
raise SystemExit(90)
"""


def environment(root):
    root.mkdir()
    env = dict(os.environ)
    home = root / "home"
    home.mkdir()
    env["HOME"] = str(home)
    for variable, folder in (
        ("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"),
        ("XDG_CACHE_HOME", "cache"), ("XDG_STATE_HOME", "state"),
    ):
        env[variable] = str(root / folder)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    paths = Paths(*(root / name / "gameunfold" for name in ("config", "data", "cache", "state")))
    paths.prepare()
    return paths, env


def run(env, script, expected=0, **values):
    result = subprocess.run(
        [sys.executable, "-c", script], env=env | values, capture_output=True, text=True,
        timeout=90, check=False,
    )
    assert result.returncode == expected, result.stdout + result.stderr
    return result.stdout


def seed(paths, title, exe, *, optional=False, trust=False):
    library = Library(paths.data / "library.sqlite3")
    library.save(title, exe, gamemode=True, arguments="--fixture")
    settings = QSettings(str(paths.config / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "ru")
    if trust:
        settings.setValue("launch/trusted/test", "old-fixture")
    settings.sync()
    del settings
    if optional:
        with closing(sqlite3.connect(paths.data / "library.environment.sqlite3")) as conn, conn:
            conn.execute("CREATE TABLE environment (game_key TEXT PRIMARY KEY, entries TEXT NOT NULL)")
            conn.execute("INSERT INTO environment VALUES (?, ?)",
                         (library.list()[0].prefix_key, "[]"))
    return library.list()[0]


def test_profile_actual_export_relocation_restore_restart(tmp_path):
    source, source_env = environment(tmp_path / "source")
    destination, destination_env = environment(tmp_path / "destination")
    old, new = tmp_path / "old-games", tmp_path / "new-games"
    old.mkdir()
    new.mkdir()
    for root in (old, new):
        (root / "Game.exe").write_bytes(b"MZfixture")
    game = seed(source, "Portable fixture", old / "Game.exe", optional=True, trust=True)
    seed(destination, "Original fixture", new / "Game.exe")
    untouched = destination.data / "unrelated-prefix-data"
    untouched.write_bytes(b"untouched")
    exported = tmp_path / "exported"
    output = run(source_env, LAUNCHER, GU_TEST_MODE="export", GU_TEST_OUTPUT=str(exported))
    assert "PROFILE_RESULT_OK" in output
    profile_backup.verify(exported)
    moved = tmp_path / "relocated"
    review = profile_relocation.inspect(exported, old, new)
    assert profile_relocation.relocate(exported, moved, review) == 1
    safety = tmp_path / "safety"
    output = run(
        destination_env, LAUNCHER, GU_TEST_MODE="restore",
        GU_TEST_SOURCE=str(moved), GU_TEST_OUTPUT=str(safety),
        GU_TEST_PIN=profile_restore.manifest_pin(moved),
    )
    assert "PROFILE_RESULT_OK" in output
    assert "PROFILE_RESTART_OK" in run(
        destination_env, LAUNCHER, GU_TEST_MODE="restart",
        GU_TEST_TITLE="Portable fixture", GU_TEST_EXE=str(new / "Game.exe"),
    )
    restored = Library(destination.data / "library.sqlite3").list()[0]
    assert restored.prefix_key == game.prefix_key
    assert restored.arguments == "--fixture" and restored.gamemode
    with closing(sqlite3.connect(destination.data / "library.environment.sqlite3")) as conn:
        assert conn.execute("SELECT game_key,entries FROM environment").fetchone() == (
            game.prefix_key, "[]",
        )
    assert Library(safety / profile_backup.REQUIRED).list()[0].title == "Original fixture"
    assert untouched.read_bytes() == b"untouched"
    assert not (destination.data / profile_restore.PENDING).exists()
    for path in (exported, moved, safety):
        profile_backup.verify(path)


def test_profile_real_process_exit_blocks_startup_and_rolls_back(tmp_path):
    source, _ = environment(tmp_path / "source")
    destination, env = environment(tmp_path / "destination")
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"MZfixture")
    seed(source, "Incoming", exe)
    original = seed(destination, "Original", exe, optional=True)
    exported, safety = tmp_path / "exported", tmp_path / "safety"
    profile_backup.create(source, exported)
    run(env, CRASH, expected=79, GU_TEST_SOURCE=str(exported), GU_TEST_OUTPUT=str(safety),
        GU_TEST_PIN=profile_restore.manifest_pin(exported))
    assert (destination.data / profile_restore.PENDING).is_dir()
    output = run(env, LAUNCHER, expected=1, GU_TEST_MODE="blocked")
    assert "PROFILE_WARNING" in output and "UNEXPECTED_STARTUP" not in output
    rollback = (
        "from gameunfold.storage.profile_restore import main; "
        "raise SystemExit(main(['rollback', '--confirm-closed']))"
    )
    assert "PASS:" in run(env, rollback)
    assert not (destination.data / profile_restore.PENDING).exists()
    assert "PROFILE_RESTART_OK" in run(
        env, LAUNCHER, GU_TEST_MODE="restart", GU_TEST_TITLE="Original", GU_TEST_EXE=str(exe),
    )
    assert Library(destination.data / "library.sqlite3").list()[0].prefix_key == original.prefix_key
    assert (destination.data / "library.environment.sqlite3").exists()
    profile_backup.verify(safety)


def test_launcher_reports_corrupt_library_without_modifying_it(tmp_path):
    paths, env = environment(tmp_path / "corrupt")
    database = paths.data / "library.sqlite3"
    corrupt = b"not a SQLite database"
    database.write_bytes(corrupt)

    output = run(env, r"""
from PySide6.QtWidgets import QMessageBox
from gameunfold.ui.app import main

QMessageBox.critical = lambda _parent, _title, message: print(message)
raise SystemExit(main())
""", expected=1)
    assert "Could not open the game library" in output
    assert "Сохраните копию" in output
    assert database.read_bytes() == corrupt

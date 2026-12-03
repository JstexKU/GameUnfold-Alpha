"""Native package transaction test in a disposable root, never the host.

Dependencies are checked on the host and represented by their installed versions
in the empty transaction root. This is not a full distribution installation.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from validate_arch_package import REQUIRED_DEPENDENCIES, validate_manifest


def dependency_versions():
    requirements = sorted(REQUIRED_DEPENDENCIES)
    subprocess.run(["pacman", "-T", *requirements], check=True)
    result = []
    for requirement in requirements:
        name = requirement.split(">=", 1)[0]
        actual, version = subprocess.check_output(["pacman", "-Q", name], text=True).split()
        if actual != name:
            raise ValueError(f"Unexpected dependency: {actual}")
        result.extend(("--assume-installed", f"{name}={version}"))
    return result


def digest_files(home):
    return {
        str(path.relative_to(home)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(home.rglob("*")) if path.is_file()
    }


def assert_empty_database(result, local_db):
    """An empty pacman query may exit 1 without printing anything."""
    if result.returncode not in (0, 1) or result.stdout.strip() or result.stderr.strip():
        raise RuntimeError(f"Unexpected package query result: {result}")
    # Independently verify the actual local database, not just query output.
    if any(entry.name != "ALPM_DB_VERSION" for entry in local_db.iterdir()):
        raise RuntimeError("Package records remain in the transaction database")


def managed_umu_acceptance(purelib, fixtures):
    """Execute the existing real probes against the pacman-installed package."""
    tests = Path(__file__).resolve().parents[1] / "tests"
    bootstrap = """
import runpy
import sys
from pathlib import Path
site, script = map(Path, sys.argv[1:3])
sys.path[:0] = [str(site), str(script.parent)]
import gameunfold.runners.umu as umu
assert Path(umu.__file__).resolve().is_relative_to(site.resolve()), umu.__file__
print("Pacman-installed UMU backend:", umu.__file__, flush=True)
sys.argv = [str(script), *sys.argv[3:]]
runpy.run_path(str(script), run_name="__main__")
"""
    for script, args, timeout in (
        ("managed_umu_smoke.py", [fixtures / "gui"], 360),
        ("managed_umu_runtime.py", [
            fixtures / "home-root", fixtures / "proton/GE-Proton11-14-x86_64",
            fixtures / "game/launch-fixture.exe", "--launch-and-msi",
        ], 1800),
    ):
        subprocess.run(
            ["xvfb-run", "-a", "env", "QT_QPA_PLATFORM=xcb",
             sys.executable, "-I", "-B", "-c", bootstrap, str(purelib),
             str(tests / script), *map(str, args)],
            check=True, timeout=timeout,
        )
    print("PASS: Arch installed package UMU security pause, system GUI selection and Windows execution.", flush=True)
    print("PASS: Arch installed package MSI execution and adopted PE relaunch.", flush=True)


def lifecycle(first, second, version, managed_umu_work=None):
    if os.geteuid() == 0:
        raise RuntimeError("Run this test as an unprivileged user")
    for path, release in ((first, 1), (second, 2)):
        if path.name != f"gameunfold-{version}-{release}-x86_64.pkg.tar.zst":
            raise ValueError(f"Unexpected fixture package: {path}")
        validate_manifest(subprocess.check_output(["bsdtar", "-tf", str(path)], text=True).splitlines())
    assumptions = dependency_versions()
    with tempfile.TemporaryDirectory(prefix="gu-arch-lifecycle-") as directory:
        work = Path(directory).resolve()
        root = work / "root"
        home = work / "home"
        for path in (root, home, work / "db", work / "cache", work / "hooks", work / "gpg"):
            path.mkdir()
        config = work / "pacman.conf"
        # Only unsigned local CI fixtures; no repositories and no host configuration.
        config.write_text("[options]\nArchitecture = x86_64\nSigLevel = Never\n", encoding="utf-8")
        command = [
            "bwrap", "--unshare-user", "--uid", "0", "--gid", "0", "--unshare-pid",
            "--unshare-net", "--die-with-parent", "--ro-bind", "/", "/",
            "--bind", str(work), str(work), "--dev", "/dev", "--proc", "/proc",
            "--chdir", str(work), "--setenv", "HOME", str(home),
            "pacman", "--config", str(config), "--root", str(root),
            "--dbpath", str(work / "db"), "--cachedir", str(work / "cache"),
            "--hookdir", str(work / "hooks"), "--gpgdir", str(work / "gpg"),
            "--logfile", str(work / "pacman.log"),
        ]

        def pacman(*args, capture=False):
            return subprocess.run(
                [*command, *args], check=True, text=True, capture_output=capture,
            ).stdout

        def installed(release):
            assert pacman("-Q", "gameunfold", capture=True).strip() == f"gameunfold {version}-{release}"
            pacman("-Qk", "gameunfold")
            assert (root / "usr/bin/gameunfold").is_file()
            assert (root / "usr/share/applications/gameunfold.desktop").is_file()

        def install(path):
            pacman("-U", "--noconfirm", "--noscriptlet", *assumptions, str(path))

        install(first)
        installed(1)
        purelib = root / f"usr/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
        if managed_umu_work is not None:
            managed_umu_acceptance(purelib, managed_umu_work)
        env = dict(os.environ)
        env.update({
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local/share"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_STATE_HOME": str(home / ".local/state"),
        })
        # Create actual GameUnfold data with the installed package, without a GUI,
        # downloads, or game launch. All paths belong to the disposable home.
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", """
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from gameunfold.storage.paths import Paths
from gameunfold.storage.database import initialize
paths = Paths.discover()
paths.prepare()
db = paths.data / "library.sqlite3"
initialize(db)
with closing(sqlite3.connect(db)) as conn, conn:
    conn.execute("INSERT INTO games(title, executable, prefix_key) VALUES (?, ?, ?)",
                 ("Fixture game", "/unused/game.exe", "fixture-prefix"))
(paths.config / "settings.ini").write_text("[General]\\nlanguage=ru\\n", encoding="utf-8")
(paths.data / "prefix-save.bin").write_bytes(b"fixture save")
(paths.cache / "cover.bin").write_bytes(b"fixture cover")
(paths.state / "launch.log").write_bytes(b"fixture log")
game = Path.home() / "Games" / "Fixture" / "game.exe"
game.parent.mkdir(parents=True)
game.write_bytes(b"not an executable")
""", str(purelib)], env=env, check=True,
        )
        before = digest_files(home)
        assert len(before) == 6, before
        install(second)
        installed(2)
        assert digest_files(home) == before, "Upgrade changed user data"
        pacman("-R", "--noconfirm", "--noscriptlet", "gameunfold")
        assert not (root / "usr/bin/gameunfold").exists()
        assert not (root / "usr/share/applications/gameunfold.desktop").exists()
        assert not (root / "usr/share/icons/hicolor/scalable/apps/gameunfold.svg").exists()
        assert not (purelib / "gameunfold/ui/app.py").exists()
        result = subprocess.run(
            [*command, "-Qq"], check=False, text=True, capture_output=True,
        )
        assert_empty_database(result, work / "db" / "local")
        assert digest_files(home) == before, "Uninstall changed user data"
        install(first)
        installed(1)
        assert digest_files(home) == before, "Reinstall changed user data"
        print("PASS: install, pkgrel upgrade, uninstall, reinstall; six XDG/game fixtures preserved.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("version")
    parser.add_argument("--managed-umu-work", type=Path)
    args = parser.parse_args()
    lifecycle(
        args.first.resolve(strict=True), args.second.resolve(strict=True), args.version,
        args.managed_umu_work.resolve(strict=True) if args.managed_umu_work else None,
    )


if __name__ == "__main__":
    main()

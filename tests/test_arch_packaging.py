"""Exercise packaging preparation without touching system packages."""
import hashlib
import runpy
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
prepare = runpy.run_path(str(ROOT / "scripts/prepare_arch_package.py"))["prepare"]


@pytest.mark.parametrize("version", ["0.0.30", "0.1.0a1"])
def test_arch_snapshot_recipe(tmp_path, version):
    repo = tmp_path / "checkout"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")
    recipe = repo / "packaging/arch/PKGBUILD.in"
    recipe.parent.mkdir(parents=True)
    recipe.write_bytes((ROOT / "packaging/arch/PKGBUILD.in").read_bytes())
    desktop = repo / "packaging/linux/gameunfold.desktop"
    desktop.parent.mkdir(parents=True)
    desktop.write_bytes((ROOT / "packaging/linux/gameunfold.desktop").read_bytes())
    assets = repo / "src/gameunfold/assets"
    assets.mkdir(parents=True)
    for name in ("gameunfold.svg", "compact.svg"):
        (assets / name).write_bytes((ROOT / "src/gameunfold/assets" / name).read_bytes())
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"],
        check=True,
    )
    (repo / "private.txt").write_text("untracked", encoding="utf-8")
    desktop.write_text("uncommitted edit", encoding="utf-8")
    output = tmp_path / "package"
    archive = prepare(repo, output)
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    generated = (output / "PKGBUILD").read_text(encoding="utf-8")
    assert f"pkgver={version}" in generated
    assert f"sha256sums=('{digest}')" in generated
    assert "SKIP" not in generated
    assert "@VERSION@" not in generated
    assert "umu-launcher" in generated
    assert "libtorrent-rasterbar" in generated
    assert "python -m installer" in generated
    subprocess.run(["bash", "-n", str(output / "PKGBUILD")], check=True)
    with tarfile.open(archive, "r:gz") as packed:
        names = packed.getnames()
        assert all(name == f"gameunfold-{version}" or name.startswith(f"gameunfold-{version}/") for name in names)
        assert not any("private.txt" in name for name in names)
        stream = packed.extractfile(f"gameunfold-{version}/packaging/linux/gameunfold.desktop")
        assert stream is not None
        assert b"Exec=gameunfold --handheld" in stream.read()
        assert f"gameunfold-{version}/src/gameunfold/assets/gameunfold.svg" in names
        assert f"gameunfold-{version}/src/gameunfold/assets/compact.svg" in names
    with pytest.raises(FileExistsError):
        prepare(repo, output)


def test_arch_package_manifest_and_metadata():
    validator = runpy.run_path(str(ROOT / "scripts/validate_arch_package.py"))
    purelib = Path(f"usr/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    files = [
        ".PKGINFO", ".BUILDINFO", ".MTREE",
        "usr/bin/gameunfold",
        "usr/share/applications/gameunfold.desktop",
        "usr/share/icons/hicolor/scalable/apps/gameunfold.svg",
        str(purelib / "gameunfold/ui/app.py"),
        str(purelib / "gameunfold/assets/gameunfold.svg"),
        str(purelib / "gameunfold/assets/compact.svg"),
    ]
    assert validator["validate_manifest"](files) == purelib
    for extra in ("home/user/gameunfold", "../escape", "/usr/bin/gameunfold", ".INSTALL",
                  "opt/venv/lib/python/site-packages/gameunfold/ui/app.py"):
        with pytest.raises(ValueError):
            validator["validate_manifest"]([*files, extra])
    with pytest.raises(ValueError, match="Missing package entries"):
        validator["validate_manifest"](files[:-1])
    metadata = "pkgname = gameunfold\npkgver = 0.0.30-1\narch = x86_64\n"
    metadata += "".join(f"depend = {item}\n" for item in validator["REQUIRED_DEPENDENCIES"])
    validator["validate_metadata"](metadata, "0.0.30")
    with pytest.raises(ValueError, match="Missing dependencies"):
        validator["validate_metadata"](metadata.replace("depend = umu-launcher\n", ""), "0.0.30")
    with pytest.raises(ValueError, match="Unexpected pkgver"):
        validator["validate_metadata"](metadata, "0.0.31")


def test_arch_lifecycle_digest_tracks_user_data(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    lifecycle = runpy.run_path(str(ROOT / "scripts/test_arch_lifecycle.py"))
    home = tmp_path / "home"
    home.mkdir()
    (home / "settings.ini").write_bytes(b"settings")
    before = lifecycle["digest_files"](home)
    assert set(before) == {"settings.ini"}
    (home / "settings.ini").write_bytes(b"changed")
    assert lifecycle["digest_files"](home) != before
    (home / "settings.ini").write_bytes(b"settings")
    assert lifecycle["digest_files"](home) == before
    (home / "save.bin").write_bytes(b"save")
    assert lifecycle["digest_files"](home) != before


@pytest.mark.parametrize("code", [0, 1])
def test_arch_empty_database_query(tmp_path, monkeypatch, code):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    lifecycle = runpy.run_path(str(ROOT / "scripts/test_arch_lifecycle.py"))
    check = lifecycle["assert_empty_database"]
    local = tmp_path / "local"
    local.mkdir()
    (local / "ALPM_DB_VERSION").write_text("9", encoding="ascii")
    result = subprocess.CompletedProcess(["pacman", "-Qq"], code, "", "")
    check(result, local)
    for status, stdout, stderr in ((2, "", ""), (1, "", "database error"), (0, "gameunfold", "")):
        with pytest.raises(RuntimeError, match="Unexpected package query"):
            check(subprocess.CompletedProcess(["pacman", "-Qq"], status, stdout, stderr), local)
    (local / "gameunfold-0.0.30-2").mkdir()
    with pytest.raises(RuntimeError, match="Package records remain"):
        check(result, local)


def test_arch_managed_umu_probe_requires_installed_package_msi(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    lifecycle = runpy.run_path(str(ROOT / "scripts/test_arch_lifecycle.py"))
    calls = []

    def record(args, *, check, timeout):
        assert check and timeout > 0
        calls.append(args)

    monkeypatch.setattr(subprocess, "run", record)
    lifecycle["managed_umu_acceptance"](tmp_path / "site", tmp_path / "fixtures")
    assert calls[-1][-1] == "--launch-and-msi"
    assert "MSI execution" in capsys.readouterr().out

import hashlib
import io
import tarfile
import zipfile

import pytest

from gameunfold.runners import umu


def archive_bytes(extra=None):
    executable = io.BytesIO()
    executable.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(executable, "a") as package:
        package.writestr("__main__.py", "print('fixture')\n")
    payload = executable.getvalue()
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w") as tar:
        folder = tarfile.TarInfo("umu")
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
        member = tarfile.TarInfo("umu/umu-run")
        member.size = len(payload)
        tar.addfile(member, io.BytesIO(payload))
        link = tarfile.TarInfo("umu/umu_run.py")
        link.type = tarfile.SYMTYPE
        link.linkname = "umu-run"
        tar.addfile(link)
        if extra:
            tar.addfile(extra)
    return result.getvalue()


def release_for(payload, version="1.4.4"):
    return umu.UmuRelease(version, len(payload), hashlib.sha256(payload).hexdigest())


def test_catalog_rejects_unofficial_missing_and_duplicate_assets():
    with pytest.raises(TypeError, match="Invalid UMU release catalog"):
        umu.parse_releases({})
    release = release_for(b"fixture")
    asset = {
        "name": release.filename, "size": release.size,
        "digest": "sha256:" + release.sha256, "browser_download_url": release.url,
    }
    item = {"tag_name": release.version, "assets": [asset]}
    assert umu.parse_releases([item]) == [release]
    for invalid in (
        {**item, "draft": True}, {**item, "prerelease": True},
        {**item, "tag_name": "../1.4.4"},
        {**item, "assets": [asset, asset]},
        {**item, "assets": [{**asset, "digest": None}]},
        {**item, "assets": [{**asset, "browser_download_url": "https://example.org/file"}]},
    ):
        assert umu.parse_releases([invalid]) == []


def test_install_versions_and_detect_changed_zipapp(tmp_path, monkeypatch):
    monkeypatch.setattr(umu, "MANAGED_UMU_PAUSED", False)
    payload = archive_bytes()
    monkeypatch.setattr(umu, "small_download", lambda *_: payload)
    root = tmp_path / "managed"
    progress = []
    first = umu.install(release_for(payload), root, lambda: False, progress.append)
    assert first.is_file() and first.stat().st_mode & 0o100
    assert progress == [0, 60, 100]
    second = umu.install(release_for(payload, "1.5.0"), root, lambda: False, lambda _: None)
    assert umu.installed_versions(root) == ("1.5.0", "1.4.4")
    with pytest.raises(FileExistsError):
        umu.install(release_for(payload), root, lambda: False, lambda _: None)
    second.write_bytes(b"changed")
    assert umu.installed_versions(root) == ("1.4.4",)


def test_checksum_and_archive_escape_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(umu, "MANAGED_UMU_PAUSED", False)
    root = tmp_path / "managed"
    payload = archive_bytes()
    monkeypatch.setattr(umu, "small_download", lambda *_: b"wrong")
    with pytest.raises(ValueError, match="checksum"):
        umu.install(release_for(payload), root, lambda: False, lambda _: None)
    extra = tarfile.TarInfo("../escaped")
    extra.type = tarfile.DIRTYPE
    malicious = archive_bytes(extra)
    monkeypatch.setattr(umu, "small_download", lambda *_: malicious)
    with pytest.raises(ValueError, match="Unexpected UMU archive"):
        umu.install(release_for(malicious), root, lambda: False, lambda _: None)
    assert not (root / "1.4.4").exists()
    assert not (tmp_path / "escaped").exists()
    assert not list(root.glob(".install-*"))


def test_cancel_never_publishes_version(tmp_path, monkeypatch):
    monkeypatch.setattr(umu, "MANAGED_UMU_PAUSED", False)
    payload = archive_bytes()
    cancelled = False

    def download(*_):
        nonlocal cancelled
        cancelled = True
        return payload

    monkeypatch.setattr(umu, "small_download", download)
    root = tmp_path / "managed"
    with pytest.raises(InterruptedError):
        umu.install(release_for(payload), root, lambda: cancelled, lambda _: None)
    assert umu.installed_versions(root) == ()
    assert not (root / "1.4.4").exists()


def test_explicit_selection_and_no_silent_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(umu, "MANAGED_UMU_PAUSED", False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(umu, "is_flatpak", lambda: False)
    payload = archive_bytes()
    monkeypatch.setattr(umu, "small_download", lambda *_: payload)
    monkeypatch.setattr(umu.shutil, "which", lambda name: "/usr/bin/" + name)
    root = umu.managed_umu_root()
    first = umu.install(release_for(payload), root, lambda: False, lambda _: None)
    second = umu.install(release_for(payload, "1.5.0"), root, lambda: False, lambda _: None)
    assert umu.selected_version() == "system"
    assert umu.resolve_umu() == "/usr/bin/umu-run"
    umu.select_version("1.5.0")
    assert umu.resolve_umu() == str(second)
    umu.select_version("1.4.4")
    assert umu.resolve_umu() == str(first)
    first.write_bytes(b"changed")
    assert umu.resolve_umu() is None
    with pytest.raises(ValueError):
        umu.select_version("1.4.4")
    umu.select_version("system")
    assert umu.resolve_umu() == "/usr/bin/umu-run"
    umu.selection_path().write_text("../bad")
    assert umu.resolve_umu() is None
    monkeypatch.setattr(umu, "is_flatpak", lambda: True)
    assert umu.selected_version() == "bundled"
    assert umu.resolve_umu() == "/usr/bin/umu-run"
    with pytest.raises(ValueError):
        umu.select_version("system")


def test_alpha_managed_policy_blocks_download_and_existing_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(umu, "is_flatpak", lambda: False)
    payload = archive_bytes()
    monkeypatch.setattr(umu, "small_download", lambda *_: payload)
    root = umu.managed_umu_root()
    monkeypatch.setattr(umu, "MANAGED_UMU_PAUSED", False)
    executable = umu.install(release_for(payload), root, lambda: False, lambda _: None)
    umu.select_version("1.4.4")
    before = executable.read_bytes()
    monkeypatch.setattr(umu, "MANAGED_UMU_PAUSED", True)

    def unexpected_download(*_):
        pytest.fail("Managed UMU must not contact upstream while paused")

    monkeypatch.setattr(umu, "small_download", unexpected_download)
    assert umu.list_releases() == []
    assert umu.installed_versions(root) == ()
    assert umu.selected_version() == "1.4.4"
    assert umu.resolve_umu() is None
    with pytest.raises(ValueError, match="temporarily unavailable"):
        umu.install(release_for(payload), root, lambda: False, lambda _: None)
    with pytest.raises(ValueError, match="temporarily unavailable"):
        umu.select_version("1.4.4")
    monkeypatch.setattr(umu.shutil, "which", lambda name: "/usr/bin/" + name)
    umu.select_version("system")
    assert umu.resolve_umu() == "/usr/bin/umu-run"
    assert executable.read_bytes() == before

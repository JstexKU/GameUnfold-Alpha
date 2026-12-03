import hashlib
import io
import os
import tarfile

import pytest

from gameunfold.runners import releases
from gameunfold.runners.proton import discover, valid_proton
from gameunfold.runners.releases import (
    RELEASE_BASE,
    Release,
    checksum_for,
    extract,
    install,
    parse_releases,
    remove,
)

TAG = "GE-Proton10-99"


def make_proton(path):
    (path / "files/bin").mkdir(parents=True)
    (path / "files/bin/wine").touch()
    script = path / "proton"
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)


def make_archive(path, extra=None):
    with tarfile.open(path, "w:gz") as tar:
        for name, data in (
            (f"{TAG}/proton", b"#!/bin/sh\n"),
            (f"{TAG}/files/bin/wine", b"fake runner"),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(data))
        if extra is not None:
            tar.addfile(extra, io.BytesIO(b""))


def test_discover_deduplicates_steam_and_custom(tmp_path):
    home = tmp_path / "home"
    managed = tmp_path / "managed"
    custom = tmp_path / "custom"
    steam = home / ".local/share/Steam/compatibilitytools.d"
    make_proton(managed / TAG)
    make_proton(steam / "Proton Example")
    custom.mkdir()
    (custom / "alias").symlink_to(steam / "Proton Example", target_is_directory=True)
    found = discover(managed, (custom,), home, system_roots=())
    assert len(found) == 2
    assert {p.source for p in found} == {"managed", "steam-custom"}
    assert valid_proton(managed / TAG)


def test_parse_releases():
    base = f"{RELEASE_BASE}{TAG}/"
    assets = [
        {"name": f"{TAG}.tar.gz", "size": 123, "browser_download_url": base + TAG + ".tar.gz"},
        {"name": f"{TAG}.sha512sum", "browser_download_url": base + TAG + ".sha512sum"},
    ]
    payload = {"tag_name": TAG, "assets": assets}
    found = parse_releases([payload, {**payload, "prerelease": True}])
    assert len(found) == 1
    assert found[0].size == 123
    assert parse_releases([{**payload, "assets": assets[:1]}]) == []
    assert parse_releases([{"tag_name": "../bad", "assets": assets}]) == []


def test_checksum_requires_matching_filename():
    digest = "a" * 128
    assert checksum_for(f"{digest}  {TAG}.tar.gz\n", f"{TAG}.tar.gz") == digest
    with pytest.raises(ValueError):
        checksum_for(f"{digest}  other.tar.gz", f"{TAG}.tar.gz")


def test_safe_extract(tmp_path):
    archive = tmp_path / "test.tar.gz"
    make_archive(archive)
    stage = tmp_path / "stage"
    stage.mkdir()
    assert valid_proton(extract(archive, stage, TAG, lambda: False))


@pytest.mark.parametrize("name", ["../escape", "/tmp/escape", f"{TAG}/../escape", "other/file"])
def test_reject_archive_traversal(tmp_path, name):
    archive = tmp_path / "test.tar.gz"
    make_archive(archive, tarfile.TarInfo(name))
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ValueError):
        extract(archive, stage, TAG, lambda: False)


def test_reject_symlink_escape(tmp_path):
    archive = tmp_path / "test.tar.gz"
    link = tarfile.TarInfo(f"{TAG}/escape")
    link.type = tarfile.SYMTYPE
    link.linkname = "../../outside"
    make_archive(archive, link)
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ValueError):
        extract(archive, stage, TAG, lambda: False)


def test_cancel_extract(tmp_path):
    archive = tmp_path / "test.tar.gz"
    make_archive(archive)
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(InterruptedError):
        extract(archive, stage, TAG, lambda: True)


def test_install_and_protection(tmp_path, monkeypatch):
    source = tmp_path / "source.tar.gz"
    make_archive(source)
    data = source.read_bytes()
    digest = hashlib.sha512(data).hexdigest()
    base = f"{RELEASE_BASE}{TAG}/"
    release = Release(TAG, TAG + ".tar.gz", base + TAG + ".tar.gz",
                      base + TAG + ".sha512sum", len(data))
    monkeypatch.setattr(releases, "small_download",
                        lambda *_args: f"{digest}  {release.archive}".encode())

    def fake_download(_release, destination, _cancel, _progress):
        destination.write_bytes(data)
        return digest

    monkeypatch.setattr(releases, "download", fake_download)
    root = tmp_path / "managed"
    progress = []
    path = install(release, root, lambda: False, progress.append)
    assert valid_proton(path)
    assert progress[-1] == 100
    with pytest.raises(FileExistsError):
        install(release, root, lambda: False, progress.append)
    with pytest.raises(ValueError):
        remove(path, root, str(path.resolve()))
    external = tmp_path / "external"
    make_proton(external)
    with pytest.raises(ValueError):
        remove(external, root, "")
    remove(path, root, "")
    assert not path.exists()


def test_checksum_failure_leaves_no_installation(tmp_path, monkeypatch):
    base = f"{RELEASE_BASE}{TAG}/"
    release = Release(TAG, TAG + ".tar.gz", base + TAG + ".tar.gz",
                      base + TAG + ".sha512sum", 10)
    monkeypatch.setattr(releases, "small_download",
                        lambda *_args: f"{'a' * 128}  {release.archive}".encode())
    monkeypatch.setattr(releases, "download", lambda *_args: "b" * 128)
    root = tmp_path / "managed"
    with pytest.raises(ValueError, match="checksum mismatch"):
        install(release, root, lambda: False, lambda _percent: None)
    assert not (root / TAG).exists()
    assert not list(root.glob(".install-*"))

def test_remove_checks_live_references_under_lock(tmp_path):
    root = tmp_path / "managed"
    path = root / TAG
    make_proton(path)

    def referenced(candidate):
        assert candidate == path.resolve()
        with pytest.raises(BlockingIOError), releases.managed_lock(root):
            pass
        return ["Game"]

    with pytest.raises(ValueError, match="Game"):
        remove(path, root, "", references=referenced)
    assert path.is_dir()
    remove(path, root, "", references=lambda _candidate: [])
    assert not path.exists()


def test_remove_fails_closed_on_reference_read_error(tmp_path):
    root = tmp_path / "managed"
    path = root / TAG
    make_proton(path)

    def unreadable(_path):
        raise OSError("Library unavailable")

    with pytest.raises(OSError, match="Library unavailable"):
        remove(path, root, "", references=unreadable)
    assert path.is_dir()



def test_system_cachyos_discovery_and_deduplication(tmp_path):
    system = tmp_path / "system"
    managed = tmp_path / "managed"
    home = tmp_path / "home"
    custom = tmp_path / "custom"
    path = system / "proton-cachyos-slr"
    make_proton(path)
    make_proton(system / "proton-cachyos-native")
    custom.mkdir()
    (custom / "alias").symlink_to(path)
    found = discover(managed, (custom,), home, system_roots=(system,))
    assert len(found) == 2
    assert {item.source for item in found} == {"system"}
    assert {item.path for item in found} == {path, system / "proton-cachyos-native"}
    with pytest.raises(ValueError, match="Only managed"):
        remove(path, managed, "")
    assert path.is_dir()


def test_internal_relative_link_supported(tmp_path):
    archive = tmp_path / "test.tar.gz"
    link = tarfile.TarInfo(f"{TAG}/files/bin/wine-alias")
    link.type = tarfile.SYMTYPE
    link.linkname = "wine"
    make_archive(archive, link)
    stage = tmp_path / "stage"
    stage.mkdir()
    root = extract(archive, stage, TAG, lambda: False)
    assert (root / "files/bin/wine-alias").is_symlink()
    assert (root / "files/bin/wine-alias").read_bytes() == b"fake runner"


def test_duplicate_proton_member_rejected(tmp_path):
    archive = tmp_path / "test.tar.gz"
    make_archive(archive, tarfile.TarInfo(f"{TAG}/proton"))
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ValueError, match="Duplicate"):
        extract(archive, stage, TAG, lambda: False)


def test_proton_extraction_reserve(tmp_path, monkeypatch):
    archive = tmp_path / "test.tar.gz"
    make_archive(archive)
    stage = tmp_path / "stage"
    stage.mkdir()
    monkeypatch.setattr(releases.shutil, "disk_usage",
                        lambda _: releases.shutil._ntuple_diskusage(100, 100, 0))
    with pytest.raises(OSError, match="free disk space"):
        extract(archive, stage, TAG, lambda: False)


def test_download_reserve_before_network(tmp_path, monkeypatch):
    release = Release(TAG, TAG + ".tar.gz", "unused", "unused", 1024)
    monkeypatch.setattr(releases.shutil, "disk_usage",
                        lambda _: releases.shutil._ntuple_diskusage(100, 100, 0))
    calls = []
    monkeypatch.setattr(releases, "open_url", lambda url: calls.append(url))
    with pytest.raises(OSError, match="free disk space"):
        releases.download(release, tmp_path / "download", lambda: False, lambda _: None)
    assert not calls


def test_managed_lock_private_and_legacy_permissions(tmp_path):
    root = tmp_path / "managed"
    root.mkdir(mode=0o700)
    lock = root / ".lock"
    lock.touch(mode=0o644)
    lock.chmod(0o644)
    identity = lock.stat().st_ino
    with releases.managed_lock(root):
        assert lock.stat().st_mode & 0o777 == 0o600
        assert lock.stat().st_ino == identity
        with pytest.raises(BlockingIOError), releases.managed_lock(root):
            pass
    with releases.managed_lock(root):
        assert lock.stat().st_ino == identity


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "fifo", "directory", "writable"])
def test_managed_lock_rejects_unsafe_inode(tmp_path, kind):
    root = tmp_path / "managed"
    root.mkdir(mode=0o700)
    outside = tmp_path / "outside"
    outside.write_text("unchanged")
    lock = root / ".lock"
    if kind == "symlink":
        lock.symlink_to(outside)
    elif kind == "hardlink":
        os.link(outside, lock)
    elif kind == "fifo":
        os.mkfifo(lock)
    elif kind == "directory":
        lock.mkdir()
    else:
        lock.touch()
        lock.chmod(0o666)
    with pytest.raises((OSError, ValueError)), releases.managed_lock(root):
        pytest.fail("Unsafe lock accepted")
    assert outside.read_text() == "unchanged"


def test_managed_lock_rejects_unsafe_root(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    with pytest.raises((OSError, ValueError)), releases.managed_lock(alias):
        pytest.fail("Symlink root accepted")
    real.chmod(0o777)
    with pytest.raises(ValueError, match="Unsafe managed directory"), releases.managed_lock(real):
        pytest.fail("Writable root accepted")
    assert not (real / ".lock").exists()

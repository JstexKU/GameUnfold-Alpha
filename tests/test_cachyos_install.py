import hashlib
import io
import tarfile

import pytest

from gameunfold.runners import cachyos_install
from gameunfold.runners.cachyos_catalog import BASE, CachyRelease
from gameunfold.runners.cpu_arch import V3, supports_architecture
from gameunfold.runners.proton import valid_proton

TAG = "cachyos-11.0-20261015-slr"
STEM = "proton-" + TAG + "-x86_64"


def make_archive(path, extra=None):
    with tarfile.open(path, "w:xz") as tar:
        for name, data in (
            (STEM + "/proton", b"#!/bin/sh\n"),
            (STEM + "/files/bin/wine", b"fake"),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(data))
        if extra:
            tar.addfile(extra, io.BytesIO(b""))


def setup_install(tmp_path, monkeypatch, extra=None):
    source = tmp_path / "source.tar.xz"
    make_archive(source, extra)
    data = source.read_bytes()
    asset = STEM + ".tar.xz"
    release = CachyRelease(
        TAG, asset, len(data), hashlib.sha256(data).hexdigest(),
        BASE + TAG + "/" + STEM + ".sha512sum",
    )
    checksum = hashlib.sha512(data).hexdigest()
    monkeypatch.setattr(cachyos_install, "supports_architecture", lambda _arch: True)
    monkeypatch.setattr(cachyos_install, "small_download", lambda *_args: f"{checksum}  {asset}".encode())
    monkeypatch.setattr(cachyos_install, "open_url", lambda _url: io.BytesIO(data))
    return release


def test_verified_install_and_duplicate(tmp_path, monkeypatch):
    release = setup_install(tmp_path, monkeypatch)
    root = tmp_path / "managed"
    progress = []
    path = cachyos_install.install_cachyos(release, root, lambda: False, progress.append)
    assert path.name == STEM and valid_proton(path)
    assert progress[-1] == 100
    with pytest.raises(FileExistsError):
        cachyos_install.install_cachyos(release, root, lambda: False, progress.append)


def test_wrong_checksum_and_cpu_leave_no_installation(tmp_path, monkeypatch):
    release = setup_install(tmp_path, monkeypatch)
    root = tmp_path / "managed"
    monkeypatch.setattr(cachyos_install, "small_download",
                        lambda *_args: ("0" * 128 + "  " + release.archive).encode())
    with pytest.raises(ValueError, match="checksum mismatch"):
        cachyos_install.install_cachyos(release, root, lambda: False, lambda _: None)
    assert not (root / STEM).exists()
    assert not list(root.glob(".install-*"))
    monkeypatch.setattr(cachyos_install, "supports_architecture", lambda _arch: False)
    with pytest.raises(ValueError, match="architecture"):
        cachyos_install.install_cachyos(release, root, lambda: False, lambda _: None)


def test_xz_traversal_rejected(tmp_path, monkeypatch):
    release = setup_install(tmp_path, monkeypatch, tarfile.TarInfo(STEM + "/../escape"))
    root = tmp_path / "managed"
    with pytest.raises(ValueError, match="Unsafe archive"):
        cachyos_install.install_cachyos(release, root, lambda: False, lambda _: None)
    assert not (root / STEM).exists()
    assert not list(root.glob(".install-*"))


def test_cpu_v3_requires_all_processors_and_os_flags():
    flags = " ".join(sorted(V3 | {"pni", "abm"}))
    good = "processor : 0\nflags : " + flags
    assert supports_architecture("x86_64_v3", machine="x86_64", cpuinfo=good)
    bad = good + "\n\nprocessor : 1\nflags : " + flags.replace("avx2", "")
    assert not supports_architecture("x86_64_v3", machine="x86_64", cpuinfo=bad)
    assert not supports_architecture("x86_64_v3", machine="x86_64", cpuinfo="")
    assert not supports_architecture("x86_64", machine="aarch64")
    assert supports_architecture("x86_64", machine="x86_64")

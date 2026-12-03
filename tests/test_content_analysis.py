import os
import struct
from types import SimpleNamespace

import pytest

from gameunfold.downloads.analysis import scan
from gameunfold.downloads.engine import Engine, Task


def pe(path, *, dll=False):
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)
    data[128:132] = b"PE\x00\x00"
    struct.pack_into("<H", data, 132, 0x8664)
    struct.pack_into("<H", data, 148, 0xF0)
    struct.pack_into("<H", data, 150, 0x2002 if dll else 2)
    struct.pack_into("<H", data, 152, 0x20B)
    path.write_bytes(data)


@pytest.mark.parametrize(("name", "signature", "kind"), [
    ("a.bin", b"7z\xbc\xaf\x27\x1c", "archive"),
    ("a.bin", b"Rar!\x1a\x07\x00", "archive"),
    ("a.bin", b"Rar!\x1a\x07\x01\x00", "archive"),
    ("a.bin", b"PK\x03\x04", "archive"),
    ("a.zip", b"PK\x05\x06", "archive"),
    ("a.msi", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "installer"),
    ("a.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "container"),
    ("a.iso", bytes(32769) + b"CD001", "iso"),
    ("fake.exe", b"MZ", "unknown"),
    ("fake.zip", b"not a zip", "unknown"),
])
def test_signatures(tmp_path, name, signature, kind):
    (tmp_path / name).write_bytes(signature)
    result = scan(tmp_path)
    assert len(result.findings) == 1
    assert result.findings[0].kind == kind


def test_game_candidates_and_dependencies(tmp_path):
    pe(tmp_path / "Game.exe")
    pe(tmp_path / "Launcher.exe")
    pe(tmp_path / "CrashReportClient.exe")
    pe(tmp_path / "unins000.exe")
    pe(tmp_path / "native.dll", dll=True)
    redist = tmp_path / "_CommonRedist"
    redist.mkdir()
    pe(redist / "Setup.exe")
    result = scan(tmp_path)
    assert result.recommendation == "windows"
    assert result.findings[0].path == "Game.exe"
    assert sum(f.kind == "windows" for f in result.findings) == 2
    assert sum(f.kind == "auxiliary" for f in result.findings) == 2
    assert sum(f.kind == "dependency" for f in result.findings) == 2


def test_installer_and_mixed_content(tmp_path):
    pe(tmp_path / "setup_game.exe")
    assert scan(tmp_path).recommendation == "installer"
    pe(tmp_path / "Game.exe")
    assert scan(tmp_path).recommendation == "review"


def test_elf_executable_and_library(tmp_path):
    data = bytearray(64)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<H", data, 16, 3)
    path = tmp_path / "game"
    path.write_bytes(data)
    path.chmod(0o700)
    lib = tmp_path / "libgame.so"
    lib.write_bytes(data)
    lib.chmod(0o700)
    result = scan(tmp_path)
    assert result.recommendation == "linux"
    assert {f.kind for f in result.findings} == {"linux", "dependency"}


def test_links_and_fifo_are_not_read(tmp_path):
    inside = tmp_path / "inside"
    inside.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    pe(outside / "Game.exe")
    (inside / "link.exe").symlink_to(outside / "Game.exe")
    (inside / "linkdir").symlink_to(outside, target_is_directory=True)
    os.mkfifo(inside / "pipe.exe")
    result = scan(inside)
    assert not result.findings
    assert result.skipped == 3
    with pytest.raises(OSError):
        scan(inside / "linkdir")


def test_limits_and_cancel(tmp_path):
    pe(tmp_path / "Game.exe")
    nested = tmp_path / "nested"
    nested.mkdir()
    pe(nested / "Other.exe")
    assert scan(tmp_path, max_depth=0).limited
    assert scan(tmp_path, max_entries=1).recommendation == "review"
    assert scan(tmp_path, cancelled=lambda: True).limited


def test_analysis_gate_rejects_cached_and_partial(tmp_path, monkeypatch):
    manager = object.__new__(Engine)
    task = Task(object(), frozenset(), approved=True)
    manager.tasks = {"key": task}
    assert manager.analysis_folder("key") is None
    status = SimpleNamespace(
        is_seeding=False, is_finished=True, errc=SimpleNamespace(value=lambda: 0),
    )
    task.handle = SimpleNamespace(status=lambda: status)
    task.disk_ready = True
    assert manager.analysis_folder("key") is None
    status.is_seeding = True
    task.checking = True
    assert manager.analysis_folder("key") is None
    task.checking = False
    task.paused = False
    assert manager.analysis_folder("key") is None
    task.paused = True
    task.disk_ready = False
    monkeypatch.setattr("gameunfold.downloads.engine.validate_folder", lambda _record: tmp_path)
    assert manager.analysis_folder("key") is None
    task.disk_ready = True
    assert manager.analysis_folder("key") == tmp_path
    task.approved = False
    assert manager.analysis_folder("key") is None
    task.approved = True
    task.error = "disk error"
    assert manager.analysis_folder("key") is None


def test_unreal_bootstrap_shipping_helper_and_backup(tmp_path):
    pe(tmp_path / "MOProject.exe")
    binaries = tmp_path / "MOProject" / "Binaries" / "Win64"
    binaries.mkdir(parents=True)
    pe(binaries / "MOProject-Win64-Shipping.exe")
    pe(binaries / "MOProject-Win64-Shipping.exe.bak")
    pe(binaries / "EpicWebHelper.exe")
    pe(binaries / "UnrealCEFSubProcess.exe")
    result = scan(tmp_path)
    assert [f.path for f in result.findings if f.kind == "windows"] == [
        "MOProject.exe", "MOProject/Binaries/Win64/MOProject-Win64-Shipping.exe",
    ]
    assert sum(f.kind == "backup" for f in result.findings) == 1
    assert sum(f.kind == "auxiliary" for f in result.findings) == 2


def test_pe_without_exe_extension_is_not_launch_candidate(tmp_path):
    pe(tmp_path / "data.bin")
    result = scan(tmp_path)
    assert result.recommendation == "unknown"
    assert result.findings[0].kind == "unknown"

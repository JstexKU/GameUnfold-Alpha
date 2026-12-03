import struct

import pytest

from gameunfold.downloads.analysis import scan


def pe(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)
    data[128:132] = b"PE\0\0"
    struct.pack_into("<H", data, 132, 0x8664)
    struct.pack_into("<HHH", data, 148, 0xF0, 2, 0x20B)
    path.write_bytes(data)


@pytest.mark.parametrize("engine,resources", [
    ("Unity", ["UnityPlayer.dll", "Demo_Data/globalgamemanagers"]),
    ("Godot", ["Demo.pck"]),
    ("GameMaker", ["data.win"]),
])
def test_engine_hints(tmp_path, engine, resources):
    pe(tmp_path / "Demo.exe")
    pe(tmp_path / "Launcher.exe")
    for name in resources:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    result = scan(tmp_path)
    assert result.candidates[0].path == "Demo.exe"
    assert result.candidates[0].engine == engine
    assert result.candidates[0].score > result.candidates[1].score


def test_unreal_bootstrap_and_helpers(tmp_path):
    pe(tmp_path / "Demo.exe")
    pe(tmp_path / "Demo/Binaries/Win64/Demo-Win64-Shipping.exe")
    pe(tmp_path / "Demo/Binaries/Win64/CrashReportClient.exe")
    pe(tmp_path / "EasyAntiCheat/Helper.exe")
    pe(tmp_path / "BEService.exe")
    pe(tmp_path / "UnrealEditor.exe")
    result = scan(tmp_path)
    assert [item.path for item in result.candidates] == [
        "Demo.exe", "Demo/Binaries/Win64/Demo-Win64-Shipping.exe",
    ]
    assert all(item.engine == "Unreal" for item in result.candidates)
    assert result.candidates[0].reasons == ("windows_pe", "unreal_bootstrap")


def test_symlink_resource_does_not_prove_engine(tmp_path):
    pe(tmp_path / "Demo.exe")
    (tmp_path / "Demo.pck").symlink_to(tmp_path / "Demo.exe")
    result = scan(tmp_path)
    assert result.candidates[0].engine == "unknown"

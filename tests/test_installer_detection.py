import struct

import pytest

from gameunfold.downloads.analysis import scan
from gameunfold.downloads.installers import MSI_CLSID


def executable(path, overlay=b"", marker=b""):
    """Minimal PE section table and bounded overlay, not executable code."""
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)
    data[128:132] = b"PE\0\0"
    struct.pack_into("<HH", data, 132, 0x8664, 1)
    struct.pack_into("<HHH", data, 148, 0xF0, 2, 0x20B)
    struct.pack_into("<II", data, 128 + 24 + 0xF0 + 16, 512, 512)
    data[512:512 + len(marker)] = marker
    path.write_bytes(data + overlay)


def nsis_header():
    return struct.pack("<II12sII", 0, 0xDEADBEEF, b"NullsoftInst", 10, 40) + bytes(12)


@pytest.mark.parametrize(("overlay", "marker", "technology", "confidence"), [
    (b"Inno Setup Setup Data (6.7.3)", b"", "Inno Setup", "signature"),
    (b"", b"rDlPtS\xcd\xe6\xd7{\x0b*", "Inno Setup", "signature"),
    (nsis_header(), b"", "NSIS", "signature"),
    (b"", b"InstallShield Wizard\0InstallScript", "InstallShield", "heuristic"),
    (b"Inno Setup Setup Data (6.7.3)", b"GOG.com", "GOG / Inno Setup", "heuristic"),
    (b"7z\xbc\xaf\x27\x1c", b"", "7z SFX", "heuristic"),
    (b"Rar!\x1a\x07\x01\x00", b"", "RAR SFX", "heuristic"),
    (b"PK\x03\x04", b"", "ZIP SFX", "heuristic"),
])
def test_named_independent_installers(tmp_path, overlay, marker, technology, confidence):
    executable(tmp_path / "neutral.exe", overlay, marker)
    result = scan(tmp_path)
    assert result.recommendation == "installer"
    plan, = result.plans
    assert plan.evidence.technology == technology
    assert plan.evidence.confidence == confidence
    assert plan.evidence.architecture == "x86_64"
    assert plan.completeness == "unknown"
    assert plan.action == ("extract_review" if technology.endswith(" SFX") else "proton_exe")


def test_false_nsis_marker_and_backup(tmp_path):
    executable(tmp_path / "Game.exe", b"\xef\xbe\xad\xdeNullsoftInst")
    executable(tmp_path / "old.exe.bak", nsis_header())
    result = scan(tmp_path)
    assert result.recommendation == "windows"
    assert not result.plans
    assert {item.kind for item in result.findings} == {"windows", "backup"}


def test_msi_root_signature_without_extension(tmp_path):
    data = bytearray(1024)
    data[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHH", data, 26, 3, 0xFFFE, 9)
    struct.pack_into("<I", data, 48, 0)
    data[512 + 66] = 5
    data[512 + 80:512 + 96] = MSI_CLSID
    (tmp_path / "package.bin").write_bytes(data)
    plan, = scan(tmp_path).plans
    assert plan.evidence.technology == "MSI"
    assert plan.evidence.confidence == "signature"
    assert plan.action == "msiexec"
    assert plan.evidence.architecture == "unknown"


def test_ole_not_msi_and_invalid_directory_sector(tmp_path):
    data = bytearray(1024)
    data[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHH", data, 26, 3, 0xFFFE, 9)
    struct.pack_into("<I", data, 48, 0xFFFFFFFE)
    (tmp_path / "not-an-installer.doc").write_bytes(data)
    result = scan(tmp_path)
    assert not result.plans
    assert result.findings[0].kind == "container"


def test_companion_association_and_possible_gaps(tmp_path):
    executable(tmp_path / "setup-demo.exe", b"Inno Setup Setup Data (6.7.3)")
    (tmp_path / "setup-demo-1.bin").write_bytes(b"data")
    (tmp_path / "setup-demo-3.bin").touch()
    (tmp_path / "other-2.bin").write_bytes(b"unrelated")
    nested = tmp_path / "other"
    nested.mkdir()
    (nested / "setup-demo-2.bin").write_bytes(b"unrelated")
    plan, = scan(tmp_path).plans
    assert plan.companions == ("setup-demo-1.bin", "setup-demo-3.bin")
    assert plan.missing == (2,)
    assert plan.empty == ("setup-demo-3.bin",)
    assert plan.completeness == "suspect"


def test_filename_only_plan(tmp_path):
    executable(tmp_path / "setup.exe")
    plan, = scan(tmp_path).plans
    assert plan.evidence.technology == "Unknown EXE installer"
    assert plan.evidence.confidence == "heuristic"
    assert plan.evidence.reason == "filename"


def test_installshield_companions(tmp_path):
    executable(tmp_path / "setup.exe", marker=b"InstallShield Wizard")
    (tmp_path / "data1.cab").write_bytes(b"payload")
    (tmp_path / "data1.hdr").write_bytes(b"header")
    plan, = scan(tmp_path).plans
    assert plan.companions == ("data1.cab", "data1.hdr")

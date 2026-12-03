import binascii
import ctypes.util
import json
import os
import shutil
import stat
import struct
import subprocess
import zipfile
from pathlib import Path

import pytest

from gameunfold.downloads.extract import Cancelled, extract, safe_parts

pytestmark = pytest.mark.skipif(
    not ctypes.util.find_library("archive"), reason="System libarchive unavailable",
)


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            archive.writestr(name, data)


def test_extract_zip_without_library_discovery(tmp_path, monkeypatch):
    source = tmp_path / "fixture.zip"
    make_zip(source, [("demo/game.txt", b"hello")])
    monkeypatch.setattr(ctypes.util, "find_library", lambda _name: None)
    result = extract([source], tmp_path)
    assert (result / "demo/game.txt").read_bytes() == b"hello"


def test_extract_zip_preserves_source_and_rescans(tmp_path):
    source = tmp_path / "fixture.zip"
    make_zip(source, [("demo/game.txt", b"hello"), ("demo/data.bin", b"world")])
    before = source.read_bytes()
    progress = []
    result = extract([source], tmp_path, progress=lambda *args: progress.append(args))
    assert result.parent == tmp_path
    assert (result / "demo/game.txt").read_bytes() == b"hello"
    assert (result / "demo/data.bin").read_bytes() == b"world"
    assert source.read_bytes() == before
    assert progress[-1] == ("extract", 10, 10)
    second = extract([source], tmp_path)
    assert second != result


@pytest.mark.parametrize("name", ["../escape", "/absolute", "a/../../escape", "C:/file", "a\\b"])
def test_unsafe_names(name):
    with pytest.raises(ValueError):
        safe_parts(name)


def test_reject_traversal_before_writing(tmp_path):
    source = tmp_path / "bad.zip"
    make_zip(source, [("valid.txt", b"ok"), ("../escape", b"bad")])
    with pytest.raises(ValueError):
        extract([source], tmp_path)
    assert list(tmp_path.iterdir()) == [source]


def test_reject_links(tmp_path):
    source = tmp_path / "link.zip"
    entry = zipfile.ZipInfo("link")
    entry.create_system = 3
    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr(entry, "../outside")
    with pytest.raises(ValueError):
        extract([source], tmp_path)
    assert list(tmp_path.iterdir()) == [source]


def test_size_limit_and_cancel(tmp_path):
    source = tmp_path / "large.zip"
    make_zip(source, [("a.bin", b"x" * 1024)])
    with pytest.raises(ValueError, match="size limit"):
        extract([source], tmp_path, max_bytes=100)
    with pytest.raises(Cancelled):
        extract([source], tmp_path, cancelled=lambda: True)
    assert list(tmp_path.iterdir()) == [source]


def test_cancel_during_extraction_cleans_output(tmp_path):
    source = tmp_path / "fixture.zip"
    make_zip(source, [("a.bin", b"x" * (3 * 1024**2))])
    with pytest.raises(Cancelled):
        extract(
            [source], tmp_path,
            cancelled=lambda: any(tmp_path.glob("GameUnfold-extracted-*")),
        )
    assert list(tmp_path.iterdir()) == [source]


def test_insufficient_space(tmp_path, monkeypatch):
    source = tmp_path / "fixture.zip"
    make_zip(source, [("a.bin", b"x" * 1024)])
    monkeypatch.setattr(
        "gameunfold.downloads.extract.shutil.disk_usage",
        lambda _path: shutil._ntuple_diskusage(100, 100, 0),
    )
    with pytest.raises(ValueError, match="free disk space"):
        extract([source], tmp_path)


@pytest.mark.parametrize("fmt", ["7zip", "iso9660"])
def test_native_archive_format(tmp_path, fmt):
    tool = shutil.which("bsdtar")
    if not tool:
        pytest.skip("bsdtar unavailable")
    payload = tmp_path / "payload"
    payload.mkdir()
    (payload / "hello.txt").write_text("hello")
    source = tmp_path / ("fixture." + fmt)
    subprocess.run(
        [tool, "--format", fmt, "-cf", str(source), "-C", str(payload), "hello.txt"],
        check=True, capture_output=True, timeout=20,
    )
    result = extract([source], tmp_path)
    assert (result / "hello.txt").read_text() == "hello"


def test_password_zip(tmp_path):
    tool = shutil.which("zip")
    if not tool:
        pytest.skip("zip unavailable")
    payload = tmp_path / "hello.txt"
    payload.write_text("test fixture")
    source = tmp_path / "encrypted.zip"
    subprocess.run(
        [tool, "-P", "fixture-password", str(source), payload.name],
        cwd=tmp_path, check=True, capture_output=True, timeout=20,
    )
    with pytest.raises(ValueError):
        extract([source], tmp_path, password="incorrect")
    result = extract([source], tmp_path, password="fixture-password")
    assert (result / payload.name).read_text() == "test fixture"


def rar_fixture(tmp_path, name):
    fixtures = Path(__file__).parent / "fixtures/libarchive/rar-fixtures.json"
    encoded = json.loads(fixtures.read_text(encoding="utf-8"))[name + ".uu"]
    lines = encoded.splitlines()
    assert lines[0].startswith("begin ")
    payload = b"".join(
        binascii.a2b_uu(line) for line in lines[1:] if line not in ("end", "`", " ")
    )
    path = tmp_path / name
    path.write_bytes(payload)
    return path


@pytest.mark.parametrize("solid", [False, True])
def test_real_rar5(tmp_path, solid):
    suffix = "_solid" if solid else ""
    source = rar_fixture(tmp_path, f"test_read_format_rar5_multiple_files{suffix}.rar")
    before = source.read_bytes()
    output = extract([source], tmp_path)
    assert sorted(p.name for p in output.iterdir()) == [
        "test1.bin", "test2.bin", "test3.bin", "test4.bin",
    ]
    for magic in range(1, 5):
        expected = b"".join(
            struct.pack("<I", max(0, k * k - 3 * k + 1 + magic))
            for k in range(1, 1025)
        )
        assert (output / f"test{magic}.bin").read_bytes() == expected
    assert source.read_bytes() == before


def test_real_rar_multivolume(tmp_path):
    sources = [
        rar_fixture(tmp_path, f"test_rar_multivolume_single_file.part{i}.rar")
        for i in range(1, 4)
    ]
    before = [source.read_bytes() for source in sources]
    output = extract(sources, tmp_path)
    payload = (output / "LibarchiveAddingTest.html").read_bytes()
    assert len(payload) == 20111
    assert payload.startswith(b"<!DOCTYPE HTML PUBLIC")
    assert payload.endswith(b"</HTML>")
    assert [source.read_bytes() for source in sources] == before


def test_real_rar_missing_volume(tmp_path):
    source = rar_fixture(tmp_path, "test_rar_multivolume_single_file.part1.rar")
    with pytest.raises(ValueError):
        extract([source], tmp_path)
    assert not list(tmp_path.glob("GameUnfold-extracted-*"))


def test_free_space_drops_during_extraction(tmp_path, monkeypatch):
    source = tmp_path / "fixture.zip"
    make_zip(source, [("a.bin", b"x" * 1024)])
    readings = iter((1024**3, 0))
    monkeypatch.setattr(
        "gameunfold.downloads.extract.shutil.disk_usage",
        lambda _: shutil._ntuple_diskusage(1024**3, 0, next(readings, 0)),
    )
    with pytest.raises(ValueError, match="free disk space"):
        extract([source], tmp_path)
    assert list(tmp_path.iterdir()) == [source]


def test_source_mutation_during_inspection(tmp_path):
    source = tmp_path / "fixture.zip"
    make_zip(source, [("a.bin", b"x" * 1024)])

    def progress(phase, *_):
        if phase == "inspect":
            info = source.stat()
            os.utime(source, ns=(info.st_atime_ns, info.st_mtime_ns + 1_000_000_000))

    with pytest.raises(ValueError, match="source changed"):
        extract([source], tmp_path, progress=progress)
    assert not list(tmp_path.glob("GameUnfold-extracted-*"))


def test_excessive_total_path_length():
    with pytest.raises(ValueError, match="Unsafe archive path"):
        safe_parts("/".join(["a" * 200] * 30))

import hashlib

from gameunfold.runners.fingerprint import capture, digest_file, driver_identity
from gameunfold.storage.log_inventory import inventory


def test_full_hash_detects_same_size_replacement(tmp_path):
    path = tmp_path / "game.exe"
    path.write_bytes(b"MZaaa")
    assert digest_file(path) == hashlib.sha256(b"MZaaa").hexdigest()
    path.write_bytes(b"MZbbb")
    assert digest_file(path) == hashlib.sha256(b"MZbbb").hexdigest()
    assert digest_file(path, limit=4) is None
    assert digest_file(path, cancelled=lambda: True) is None


def test_driver_and_runner_evidence(tmp_path):
    module = tmp_path / "module/nvidia"
    module.mkdir(parents=True)
    (module / "version").write_text("580.1")
    (module / "srcversion").write_text("ABC")
    assert driver_identity("nvidia", tmp_path) == "version=580.1;srcversion=ABC"
    assert driver_identity("../outside", tmp_path) is None
    assert driver_identity("missing", tmp_path) is None
    runner = tmp_path / "runner"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "proton").write_bytes(b"runner")
    (runner / "files/bin/wine").write_bytes(b"wine")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    evidence = capture(exe, runner, "nvidia", sys_root=tmp_path)
    assert all(evidence.values())
    (runner / "files/bin/wine").write_bytes(b"new")
    assert capture(exe, runner, "nvidia", sys_root=tmp_path)["wine_sha256"] != (
        evidence["wine_sha256"]
    )


def test_inventory_is_read_only_and_skips_links(tmp_path):
    root = tmp_path / "logs"
    root.mkdir()
    name = "20261126-123456-" + "a" * 32
    (root / (name + ".log")).write_bytes(b"abc")
    folder = root / (name + ".mangohud")
    folder.mkdir()
    (folder / "record.csv").write_bytes(b"12345")
    outside = tmp_path / "outside"
    outside.write_bytes(b"secret")
    (folder / "link").symlink_to(outside)
    (root / "unrelated.log").write_bytes(b"ignore")
    assert inventory(root)["launch"] == {"files": 1, "bytes": 3}
    assert inventory(root)["telemetry"] == {"files": 1, "bytes": 5}
    assert inventory(root, limit=1)["limited"]
    assert inventory(root, cancelled=lambda: True)["limited"]
    assert outside.read_bytes() == b"secret"
    assert (folder / "record.csv").exists()

"""Offline regression checks against historical lock, with synthetic plan files."""
import copy
import hashlib
import json
import runpy
import sys
import tempfile
from pathlib import Path

helpers = runpy.run_path(str(Path(__file__).with_name("upstream-lock.py")))
lock_path = Path(sys.argv[1])
digest = hashlib.sha256(lock_path.read_bytes()).hexdigest()
lock = helpers["read_lock"](lock_path, digest)


def rejects(callback):
    try:
        callback()
    except ValueError:
        return
    raise AssertionError("Invalid input accepted")


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    rows = lock["packages"]

    def write(name, lines):
        (root / name).write_text("\n".join(lines) + "\n")

    write("snapshot.txt", [lock["snapshot"]])
    write("required-host-providers.txt", lock["external_host_providers"])
    write("host-graphics-packages.txt", ["|".join(row) for row in lock["external_host_graphics"]])
    for filename, fields in [
        ("bundle-dependencies.txt", ("repo", "name", "version", "url")),
        ("bundle-sizes.txt", ("repo", "name", "version", "size")),
        ("verified-packages.txt", ("repo", "name", "version", "sha256", "signature_sha256")),
    ]:
        write(filename, ["|".join(str(row[field]) for field in fields) for row in rows])
    helpers["match"](lock, root, False)
    helpers["match"](lock, root, True)
    path = root / "verified-packages.txt"
    original = path.read_text()
    path.write_text(original.replace(rows[0]["signature_sha256"], "0" * 64, 1))
    rejects(lambda: helpers["match"](lock, root, True))
    path.write_text(original)
    path = root / "bundle-dependencies.txt"
    path.write_text(path.read_text().replace(rows[0]["url"], "https://example.invalid/file", 1))
    rejects(lambda: helpers["match"](lock, root, False))
    rejects(lambda: helpers["read_lock"](lock_path, "0" * 64))
    modified = copy.deepcopy(lock)
    modified["packages"][0]["url"] = "https://example.invalid/file"
    rejects(lambda: helpers["validate"](modified))
    tampered = root / "tampered.json"
    tampered.write_text(json.dumps(modified))
    rejects(lambda: helpers["read_lock"](tampered, digest))
print("PASS: matching historical plan and synthetic verified rows; five tamper refusals")

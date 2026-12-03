"""Build the resolver input files from an independently pinned historical lock."""
import hashlib
import runpy
import sys
from pathlib import Path

HELPERS = runpy.run_path(str(Path(__file__).resolve().parents[1] / "offline/upstream-lock.py"))


def main():
    lock_path, pin, directory = sys.argv[1:]
    lock = HELPERS["read_lock"](Path(lock_path), pin)
    work = Path(directory)
    if not work.is_dir() or work.is_symlink() or any(work.iterdir()):
        raise ValueError("New empty work directory required")
    rows = lock["packages"]
    files = {
        "snapshot.txt": lock["snapshot"] + "\n",
        "bundle-dependencies.txt": "".join(
            "|".join(row[key] for key in ("repo", "name", "version", "url")) + "\n"
            for row in rows
        ),
        "bundle-sizes.txt": "".join(
            "|".join(str(row[key]) for key in ("repo", "name", "version", "size")) + "\n"
            for row in rows
        ),
        "bundle-total.txt": f"{len(rows)} packages | {sum(row['size'] for row in rows)} bytes\n",
        "required-host-providers.txt": "\n".join(lock["external_host_providers"]) + "\n",
        "host-graphics-packages.txt": "".join(
            "|".join(row) + "\n" for row in lock["external_host_graphics"]
        ),
    }
    for name, content in files.items():
        (work / name).write_text(content)
    (work / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256((work / name).read_bytes()).hexdigest()}  {name}\n"
        for name in sorted(files)
    ))
    HELPERS["match"](lock, work, False)
    print("PASS: resolver inputs reconstructed from exact historical lock")


if __name__ == "__main__":
    main()

"""Compare historical ELF evidence without loading or modifying the binaries."""
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def readelf(path, option):
    return subprocess.check_output(
        ["readelf", "-W", option, str(path)],
        text=True, errors="replace", env={**os.environ, "LC_ALL": "C"},
    )


def inspect(path):
    sections = readelf(path, "-S")
    executable = {}
    for line in sections.splitlines():
        match = re.match(r"\s*\[\s*\d+\]\s+(\S+)\s+\S+\s+\S+\s+(\S+)\s+(\S+)\s+\S+\s+(\S+)", line)
        if match and "X" in match[4]:
            name, offset, size, _ = match.groups()
            with path.open("rb") as handle:
                handle.seek(int(offset, 16))
                data = handle.read(int(size, 16))
            assert len(data) == int(size, 16)
            assert name not in executable
            executable[name] = hashlib.sha256(data).hexdigest()
    dynamic = readelf(path, "-d")
    symbols = readelf(path, "--dyn-syms")
    return {
        "size": path.stat().st_size,
        "sha256": digest(path),
        "build_ids": re.findall(r"Build ID: (\S+)", readelf(path, "-n")),
        "section_headers": sections,
        "dynamic_entries": dynamic,
        "dynamic_symbols": symbols,
        "executable_section_sha256": executable,
        "rpath": [line.strip() for line in dynamic.splitlines()
                  if "(RPATH)" in line or "(RUNPATH)" in line],
    }


def main():
    root, cache = map(Path, sys.argv[1:])
    index = json.loads((root / "index/qt-wheel-full-index.json").read_text())
    lock = json.loads((root / "lock/flatpak-wheel-review.json").read_text())["wheel_lock"]
    rows = [row for row in index["rows"] if row["binary_identity"] != "EXACT_WHEEL_BYTES"]
    expected = {"libicudata.so.73", "libicui18n.so.73", "libicuuc.so.73",
                "libPySidePlugin.so", "QtQmlFeatures.abi3.so"}
    assert len(rows) == 5
    assert {PurePosixPath(row["path"]).name for row in rows} == expected
    reports = []
    verified = set()
    for i, row in enumerate(rows):
        assert row["format"] == "flatpak" and len(row["basename_candidates"]) == 1
        candidate = row["basename_candidates"][0]
        entry = lock[candidate["wheel"]]
        filename = entry["filename"]
        assert Path(filename).name == filename
        sha = index["wheel_archive_sha256"][candidate["wheel"]]
        assert sha == entry["digests"]["sha256"]
        archive = cache / f"{sha}-{filename}"
        if archive not in verified:
            assert digest(archive) == sha
            verified.add(archive)
        original = root / f"original-{i}.elf"
        with zipfile.ZipFile(archive) as wheel:
            original.write_bytes(wheel.read(candidate["path"]))
        assert digest(original) == candidate["sha256"]
        checkout = (root / "checkout/files").resolve()
        target = (checkout / row["path"]).resolve()
        assert target.is_relative_to(checkout)
        assert digest(target) == row["sha256"]
        before, after = inspect(original), inspect(target)
        stripped = root / f"stripped-{i}.elf"
        subprocess.run(["objcopy", "--strip-debug", str(original), str(stripped)], check=True)
        comparison = {
            "path": row["path"], "original": before, "flatpak": after,
            "same_build_id": bool(before["build_ids"]) and before["build_ids"] == after["build_ids"],
            "same_executable_sections": bool(before["executable_section_sha256"]) and before["executable_section_sha256"] == after["executable_section_sha256"],
            "same_dynamic_symbols_text": before["dynamic_symbols"] == after["dynamic_symbols"],
            "strip_debug_exact_match": digest(stripped) == after["sha256"],
            "status": "OPEN",
        }
        reports.append(comparison)
        print(row["path"], {k: v for k, v in comparison.items()
                            if isinstance(v, bool)})
    output = root / "reports"
    output.mkdir()
    (output / "qt-flatpak-elf-differences.json").write_text(json.dumps({
        "rows": reports, "release_status": "NO-GO",
        "limits": ["Executable section equality is not full semantic equivalence",
                   "No source correspondence or security clearance inferred",
                   "All five discrepancies remain open pending review"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: collected five historical ELF comparisons")


if __name__ == "__main__":
    main()

"""Index every ELF member of the two exact cached Qt wheels, without installing them."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path, PurePosixPath


def main():
    root, cache, output = map(Path, sys.argv[1:])
    previous = json.loads((root / "previous/qt-binary-correspondence.json").read_text())
    lock = json.loads((root / "lock/flatpak-wheel-review.json").read_text())["wheel_lock"]
    index, basenames, wheel_counts = {}, {}, {}
    for name, expected in previous["wheel_archive_sha256"].items():
        entry = lock[name]
        filename = entry["filename"]
        assert Path(filename).name == filename
        assert entry["digests"]["sha256"] == expected
        path = cache / f"{expected}-{filename}"
        with path.open("rb") as handle:
            assert hashlib.file_digest(handle, "sha256").hexdigest() == expected
        count = 0
        with zipfile.ZipFile(path) as archive:
            assert len(archive.namelist()) == len(set(archive.namelist()))
            for member in archive.infolist():
                rel = PurePosixPath(member.filename)
                assert not rel.is_absolute() and ".." not in rel.parts
                if member.is_dir():
                    continue
                assert member.file_size <= 512 * 1024 * 1024
                with archive.open(member) as handle:
                    if handle.read(4) != b"\x7fELF":
                        continue
                with archive.open(member) as handle:
                    digest = hashlib.file_digest(handle, "sha256").hexdigest()
                record = {"wheel": name, "path": str(rel), "sha256": digest,
                          "size": member.file_size}
                index.setdefault(digest, []).append(record)
                basenames.setdefault(rel.name, []).append(record)
                count += 1
        wheel_counts[name] = count
        print("Verified wheel ELF members:", name, count)
    rows, counts = [], {}
    for row in previous["rows"]:
        exact = index.get(row["sha256"], [])
        if row["binary_identity"] == "EXACT_WHEEL_BYTES":
            assert exact, row["path"]
        candidates = [] if exact else basenames.get(PurePosixPath(row["path"]).name, [])
        state = ("EXACT_WHEEL_BYTES" if exact else
                 "OPEN_SAME_BASENAME_DIFFERENT_HASH" if candidates else "OPEN_NO_BASENAME_MATCH")
        rows.append({**row, "wheel_matches": exact, "basename_candidates": candidates,
                     "binary_identity": state})
        totals = counts.setdefault(row["format"], {})
        totals[state] = totals.get(state, 0) + 1
        if not exact:
            print("OPEN:", row["format"], row["path"], row["sha256"],
                  "basename candidates:", len(candidates))
    assert len(rows) == 940
    assert all(sum(c.values()) == 235 for c in counts.values())
    output.mkdir(parents=True, exist_ok=True)
    (output / "qt-wheel-full-index.json").write_text(json.dumps({
        "wheel_archive_sha256": previous["wheel_archive_sha256"],
        "wheel_elf_counts": wheel_counts, "counts": counts, "rows": rows,
        "release_status": "NO-GO",
        "limits": ["Full ELF index of two exact historical wheels only",
                   "Basename candidates are not proof of identity or packaging changes",
                   "No build-source correspondence, security clearance or new candidate verified"],
    }, indent=2, sort_keys=True) + "\n")
    for fmt, totals in sorted(counts.items()):
        print(fmt, json.dumps(totals, sort_keys=True))
    print("PASS: complete original wheel ELF index compared with 940 historical occurrences")


if __name__ == "__main__":
    main()

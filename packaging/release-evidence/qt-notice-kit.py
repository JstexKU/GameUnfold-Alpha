"""Assemble a private Qt notice evidence kit, not a release license bundle."""
import hashlib
import json
import shutil
import sys
from pathlib import Path, PurePosixPath


def main():
    root, output = map(Path, sys.argv[1:])
    attribution = json.loads((root / "attribution/qt-attribution-register.json").read_text())
    obligations = json.loads((root / "obligations/qt-source-obligations.json").read_text())
    assert len(attribution["archives"]) == 10
    assert len(attribution["notice_digest_index"]) == 223
    assert len(attribution["attributions"]) == 120
    assert len(attribution["parse_findings"]) == 7
    assert len(obligations["binary_source_candidates"]) == 940
    assert sum(not row["source_family_candidates"] for row in obligations["binary_source_candidates"]) == 608
    output.mkdir(parents=True, exist_ok=True)
    seen = {}
    for scope in ("base", "modules"):
        report = json.loads((root / scope / "source-notices.json").read_text())
        for name, archive in report["archives"].items():
            module = name.removesuffix("-everywhere-src-6.12.0.tar.xz")
            assert archive == attribution["archives"][module]
            assert obligations["sources"][module]["sha256"] == archive["archive_sha256"]
            for rel, meta in archive["candidates"].items():
                path = PurePosixPath(rel)
                assert not path.is_absolute() and ".." not in path.parts
                src = root / scope / name.removesuffix(".tar.xz") / str(path)
                raw = src.read_bytes()
                assert len(raw) == meta["bytes"] and hashlib.sha256(raw).hexdigest() == meta["sha256"]
                dest = output / "original-notices" / module / str(path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as target:
                    target.write(raw)
                seen[dest.relative_to(output).as_posix()] = meta["sha256"]
    assert len(seen) == 314
    assert len(set(seen.values())) == 223
    for directory, name in (("attribution", "qt-attribution-register.json"),
                            ("obligations", "qt-source-obligations.json")):
        shutil.copyfile(root / directory / name, output / name)
    (output / "README.txt").write_text(
        "GameUnfold private Qt 6.12.0 notice evidence kit.\n"
        "NOT FOR RELEASE: source-tree notices are not a complete distribution license set.\n"
        "314 originals, 223 distinct digests, 120 attribution entries, 7 open JSON findings.\n"
        "940 Qt-related ELF occurrences, 608 without filename-based source family candidates.\n"
        "All 940 require exact corresponding-source review, including mapped candidates.\n"
        "Original source notices include files for examples, tests and unshipped modules.\n"
        "No commercial license grant or GameUnfold license decision assumed.\n"
        "Qt security gate, source delivery, LGPL replacement/relink and final package review remain open.\n",
        encoding="utf-8")
    (output / "notice-index.json").write_text(json.dumps(seen, indent=2, sort_keys=True) + "\n")
    print("PASS: private Qt notice evidence kit: 314 originals verified, 223 unique digests")
    print("OPEN: 608 unmapped of 940 Qt-related ELF occurrences; all corresponding-source obligations unresolved")


if __name__ == "__main__":
    main()

"""Reconcile original Qt notice candidates and attribution metadata."""
import hashlib
import json
import sys
from pathlib import Path, PurePosixPath


def main():
    root, output = map(Path, sys.argv[1:])
    archives, digests, attributions = {}, {}, []
    parse_findings = []
    counts = {"pyside-setup": 23, "qtbase": 159, "qtdeclarative": 35, "qtsvg": 8,
              "qtwayland": 9, "qtshadertools": 19, "qttools": 30,
              "qtimageformats": 11, "qt5compat": 16, "qttranslations": 4}
    for scope in ("base", "modules"):
        source = root / scope
        report = json.loads((source / "source-notices.json").read_text())
        for name, archive in report["archives"].items():
            module = name.removesuffix("-everywhere-src-6.12.0.tar.xz")
            assert module in counts and module not in archives
            assert len(archive["candidates"]) == counts[module]
            archives[module] = archive
            for rel, metadata in archive["candidates"].items():
                path = PurePosixPath(rel)
                assert not path.is_absolute() and ".." not in path.parts
                local = source / name.removesuffix(".tar.xz") / str(path)
                assert local.is_file() and not local.is_symlink()
                raw = local.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                assert digest == metadata["sha256"] and len(raw) == metadata["bytes"]
                digests.setdefault(digest, []).append({"module": module, "path": rel})
                if path.name.endswith("qt_attribution.json"):
                    try:
                        parsed = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        finding = {"module": module, "path": rel, "sha256": digest,
                                   "error": exc.msg, "line": exc.lineno, "column": exc.colno,
                                   "status": "OPEN_UNPARSED"}
                        if exc.msg.startswith("Invalid control character"):
                            try:
                                parsed = json.loads(raw, strict=False)
                            except json.JSONDecodeError:
                                parsed = None
                            else:
                                finding["status"] = "OPEN_NONSTANDARD_JSON"
                        else:
                            parsed = None
                        parse_findings.append(finding)
                        print("OPEN: attribution metadata", module, rel, finding["status"])
                        if parsed is None:
                            continue
                    if isinstance(parsed, dict):
                        parsed = [parsed]
                    assert isinstance(parsed, list)
                    for entry in parsed:
                        assert isinstance(entry, dict)
                        attributions.append({"module": module, "path": rel, "metadata": entry,
                                             "binary_correspondence": "UNVERIFIED"})
    assert archives.keys() == counts.keys()
    assert sum(counts.values()) == 314
    result = {"archives": archives, "notice_digest_index": digests, "attributions": attributions,
              "parse_findings": parse_findings,
              "limits": ["Source-tree metadata, not proof of inclusion in a shipped binary",
                         "Do not infer a license grant from file names or SPDX labels",
                         "Exact corresponding source, build options and other module families remain open"]}
    output.mkdir(parents=True, exist_ok=True)
    (output / "qt-attribution-register.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: 314 verified original notice candidates across 10 archives")
    print("Distinct notice digests:", len(digests))
    print("Attribution entries:", len(attributions))
    print("Open metadata parse findings:", len(parse_findings))


if __name__ == "__main__":
    main()

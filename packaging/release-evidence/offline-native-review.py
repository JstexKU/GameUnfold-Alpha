"""Inventory ELF bytes and source-package hints from the exact cached Arch snapshot."""
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    source, cache, output = map(Path, sys.argv[1:])
    report = json.loads(source.read_text())
    assert report["snapshot"] == "2026/11/26"
    assert len(report["packages"]) == 322
    assert sum(p["size"] for p in report["packages"]) == 397300691
    records = {}
    hashes = set()
    for package in report["packages"]:
        name = package["name"]
        assert re.fullmatch(r"[a-z0-9@._+:-]+", name)
        filename = package["url"].rsplit("/", 1)[-1]
        assert re.fullmatch(r"[A-Za-z0-9@._+:%~-]+\.pkg\.tar\.(?:zst|xz|gz)", filename)
        path = cache / filename
        signature = cache / (filename + ".sig")
        assert path.is_file() and not path.is_symlink()
        assert signature.is_file() and not signature.is_symlink()
        assert path.stat().st_size == package["size"]
        assert digest(path) == package["sha256"]
        assert digest(signature) == package["signature_sha256"]
        entries = {}
        links = {}
        metadata = {}
        codec = {"zst": ["zstd", "-dc", "--"], "xz": ["xz", "-dc", "--"],
                 "gz": ["gzip", "-dc", "--"]}[path.suffix[1:]]
        with subprocess.Popen([*codec, str(path)], stdout=subprocess.PIPE) as process:
            assert process.stdout is not None
            with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
                for member in archive:
                    rel = PurePosixPath(member.name)
                    assert not rel.is_absolute() and ".." not in rel.parts
                    key = str(rel)
                    if member.islnk():
                        links[key] = member.linkname
                    if not member.isfile():
                        continue
                    handle = archive.extractfile(member)
                    assert handle is not None
                    with handle:
                        if key in (".PKGINFO", ".BUILDINFO"):
                            assert member.size <= 16 * 1024 * 1024
                            raw = handle.read()
                            for line in raw.decode("utf-8").splitlines():
                                if " = " not in line:
                                    continue
                                field, value = line.split(" = ", 1)
                                if field in ("pkgbase", "pkgname", "pkgver", "pkgarch", "pkgbuild_sha256sum", "builddate"):
                                    metadata.setdefault(key, {}).setdefault(field, []).append(value)
                            continue
                        prefix = handle.read(64)
                        if prefix[:4] != b"\x7fELF":
                            continue
                        h = hashlib.sha256(prefix)
                        while chunk := handle.read(1024 * 1024):
                            h.update(chunk)
                        sha = h.hexdigest()
                        entries[key] = {"sha256": sha, "bytes": member.size,
                                        "class": prefix[4] if len(prefix) > 4 else None,
                                        "encoding": prefix[5] if len(prefix) > 5 else None}
                        hashes.add(sha)
            while process.stdout.read(1024 * 1024):
                pass
            assert process.wait() == 0
        assert metadata[".PKGINFO"]["pkgname"] == [name]
        assert metadata[".PKGINFO"]["pkgver"] == [package["version"]]
        hardlinks = {}
        for link, target in links.items():
            normalized = str(PurePosixPath(target))
            if normalized in entries:
                hardlinks[link] = normalized
        records[name] = {"version": package["version"], "archive_sha256": package["sha256"],
                         "declared_licenses": package["declared_licenses"],
                         "metadata": metadata, "elf": entries, "elf_hardlink_candidates": hardlinks,
                         "upstream_url": package["upstream_url"],
                         "status": "OPEN_SOURCE_AND_EMBEDDED_CODE_REVIEW"}
        print("Package:", name, "ELF files:", len(entries), flush=True)
    output.mkdir(parents=True, exist_ok=True)
    total = sum(len(p["elf"]) for p in records.values())
    (output / "offline-native-review.json").write_text(json.dumps({
        "snapshot": report["snapshot"], "packages": records, "elf_occurrences": total,
        "distinct_elf_digests": len(hashes),
        "limits": ["Regular ELF members only; direct hardlink candidates separate",
                   "Package metadata and PKGBUILD hashes are source hints, not corresponding source",
                   "No ELF execution, installation, new signature trust decision or license clearance",
                   "Static archives, embedded third-party code and dynamic dependencies remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: inventoried 322 verified snapshot packages")
    print("Regular ELF occurrences:", total)
    print("Distinct ELF hashes:", len(hashes))
    print("Packages containing ELF:", sum(bool(p["elf"]) for p in records.values()))
    print("Packages with PKGBUILD hash:", sum(bool(p["metadata"].get(".BUILDINFO", {}).get("pkgbuild_sha256sum")) for p in records.values()))


if __name__ == "__main__":
    main()

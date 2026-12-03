"""Read-only ELF inventory of an extracted development payload."""
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path


def main():
    root, package, output = map(Path, sys.argv[1:4])
    root = root.resolve(strict=True)
    revision = sys.argv[4]
    target = sys.argv[5]
    assert target == "flatpak"
    assert package.name == f"GameUnfold-development-{revision[:12]}-x86_64.flatpak"
    site = root / "lib/python3.13/site-packages"
    manifest_path = root / "share/gameunfold/qt-pruning-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert len(manifest) == 148 and all(not (site / p).exists() for p in manifest)
    entries, notices, links = {}, {}, {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in sorted(dirs + files):
            p = Path(directory) / name
            key = p.relative_to(root).as_posix()
            if p.is_symlink():
                links[key] = os.readlink(p)
                continue
            if not p.is_file():
                continue
            with p.open("rb") as f:
                elf = f.read(4) == b"\x7fELF"
                f.seek(0)
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            if re.match(r"(?i)^(license|copying|notice|copyright)", name) or "/licenses/" in key.lower():
                notices[key] = digest
            if not elf:
                continue
            dynamic = subprocess.run(["readelf", "-dW", str(p)], check=True, capture_output=True, text=True, timeout=20).stdout
            tags = {tag: sorted(set(re.findall(r"\(" + tag + r"\).*?\[(.*?)\]", dynamic))) for tag in ("SONAME", "NEEDED", "RPATH", "RUNPATH")}
            entries[key] = {"sha256": digest, "bytes": p.stat().st_size, **tags}
    assert entries
    providers = {}
    for key, info in entries.items():
        for name in {Path(key).name, *info["SONAME"]}:
            providers.setdefault(name, []).append(key)
    for key in links:
        p = root / key
        resolved = p.resolve()
        if resolved.is_relative_to(root) and resolved.relative_to(root).as_posix() in entries:
            providers.setdefault(p.name, []).append(resolved.relative_to(root).as_posix())
    needs = sorted({n for info in entries.values() for n in info["NEEDED"]})
    with package.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    report = {"format": target, "source_revision": revision, "package_sha256": digest, "elf": entries, "symlinks": links, "notice_candidates": notices, "bundled_name_candidates": {n: sorted(set(providers[n])) for n in needs if n in providers}, "external_or_unresolved": [n for n in needs if n not in providers], "limits": ["Name matching is not loader resolution; no execution, ABI, CVE or license clearance", "External dependencies and dynamic plugins need separate review"]}
    umu = root / "libexec/gameunfold/umu-run"
    assert umu.is_file() and not umu.is_symlink()
    with zipfile.ZipFile(umu) as archive:
        members = sorted(archive.namelist())
        assert "__main__.py" in members and len(members) == len(set(members))
        report["umu_zipapp"] = {"sha256": hashlib.sha256(umu.read_bytes()).hexdigest(),
                                "members": members,
                                "notice_candidates": [p for p in members if re.match(r"(?i)^(license|copying|notice|copyright)", Path(p).name)]}
    report["ostree_commit"] = sys.argv[6]
    assert re.fullmatch(r"[0-9a-f]{64}", report["ostree_commit"])
    assert all((root / "share/licenses/mit-kerberos" / name).is_file() for name in ("README", "NOTICE"))
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"PASS: {target}: {len(entries)} ELF files, {len(notices)} notice candidates, {len(report['external_or_unresolved'])} external or unresolved names")

if __name__ == "__main__":
    main()

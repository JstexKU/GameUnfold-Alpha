"""Inventory the actual portable payload; external runtimes remain separate."""
import argparse
import email
import json
import re
import runpy
import zipfile
from pathlib import Path

helpers = runpy.run_path(str(Path(__file__).with_name("package-provenance.py")))
sha = helpers["sha"]
payload = helpers["payload"]
canonical = helpers["canonical"]


def inventory(args):
    root = args.root.resolve(strict=True)
    files = payload(root)
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        raise ValueError("Invalid source revision")
    suffix = "AppImage" if args.format == "appimage" else "flatpak"
    if args.package.name != f"GameUnfold-development-{args.revision[:12]}-x86_64.{suffix}":
        raise ValueError("Unexpected portable package identity")
    prefix = ("usr/lib/python3.12/site-packages/" if args.format == "appimage"
              else "lib/python3.13/site-packages/")
    versions, components = {}, []
    for info in sorted((root / prefix).glob("*.dist-info")):
        if info.is_symlink() or not info.is_dir():
            raise ValueError(f"Invalid distribution: {info}")
        path = info.relative_to(root).as_posix() + "/METADATA"
        if files.get(path, {}).get("type") != "file":
            raise ValueError(f"Missing METADATA: {path}")
        meta = email.message_from_bytes((root / path).read_bytes())
        name, version = meta["Name"], meta["Version"]
        if not name or not version or canonical(name) in versions:
            raise ValueError(f"Invalid distribution metadata: {path}")
        key = canonical(name)
        versions[key] = version
        components.append({
            "type": "application" if key == "gameunfold" else "library",
            "name": name, "version": version, "bom-ref": f"python:{key}@{version}",
            "properties": [
                {"name": "gameunfold:metadata-path", "value": path},
                {"name": "gameunfold:declared-license-expression",
                 "value": str(meta["License-Expression"] or "UNKNOWN")},
                {"name": "gameunfold:declared-license-classifiers",
                 "value": "; ".join(c for c in meta.get_all("Classifier", [])
                                    if c.startswith("License ::")) or "UNKNOWN"},
            ],
        })
    required = {"gameunfold", "pyside6-essentials", "shiboken6"}
    if args.format == "flatpak":
        required |= {"libtorrent", "setuptools", "wheel"}
    if set(versions) != required:
        raise ValueError(f"Unexpected distribution set: {versions}")
    notices = {p: entry["sha256"] for p, entry in files.items()
               if entry["type"] == "file" and (
                   re.match(r"(?i)^(license|copying|notice|copyright)", Path(p).name)
                   or "/licenses/" in p.lower())}
    elf = []
    for path, entry in files.items():
        if entry["type"] == "file":
            with (root / path).open("rb") as handle:
                if handle.read(4) == b"\x7fELF":
                    elf.append(path)
    qt = [p for p in files if p.startswith(prefix + "PySide6/Qt/")]
    if not qt or not elf:
        raise ValueError("Missing Qt or native payload")
    zipapp = None
    if args.format == "flatpak":
        name = "libexec/gameunfold/umu-run"
        if files.get(name, {}).get("type") != "file":
            raise ValueError("Missing bundled UMU")
        with zipfile.ZipFile(root / name) as archive:
            members = sorted(archive.namelist())
            if len(members) != len(set(members)) or "__main__.py" not in members:
                raise ValueError("Invalid UMU zipapp directory")
            zipapp = {"path": name, "sha256": files[name]["sha256"], "members": members,
                      "notice_candidates": [p for p in members if re.match(
                          r"(?i)^(license|copying|notice|copyright)", Path(p).name)]}
        if not re.fullmatch(r"[0-9a-f]{64}", args.commit):
            raise ValueError("Missing OSTree commit")
    elif args.commit or "usr/bin/python3.12" not in elf or not any(
            "libtorrent" in p for p in elf):
        raise ValueError("Missing AppImage Python or torrent binding")
    package_hash = sha(args.package)
    ref = f"{args.format}:gameunfold@{versions['gameunfold']}"
    report = {
        "schema": 1, "format": args.format, "source_revision": args.revision,
        "source_archive_sha256": sha(args.source), "package": args.package.name,
        "package_sha256": package_hash, "ostree_commit": args.commit or None,
        "payload_files": files, "python_versions": versions,
        "notice_file_candidates": notices, "elf_paths": sorted(elf),
        "qt_payload_paths": sorted(qt), "umu_zipapp": zipapp,
        "limits": ["unsigned inventory-only build", "notice candidates not legal clearance",
                   "native ELF identity and transitive closure incomplete",
                   "AppImage runtime outside extracted filesystem; separate tool hash evidence",
                   "Flatpak runtime/SDK/extensions external; recorded separately",
                   "no reproducibility or security clearance"],
    }
    bom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"component": {
            "type": "application", "name": "GameUnfold", "version": versions["gameunfold"],
            "bom-ref": ref, "hashes": [{"alg": "SHA-256", "content": package_hash}],
            "properties": [{"name": "gameunfold:source-revision", "value": args.revision},
                           {"name": "gameunfold:scope", "value": "bundled Python metadata only"}],
        }},
        "components": components,
        "dependencies": [{"ref": ref, "dependsOn": sorted(c["bom-ref"] for c in components)}],
        "compositions": [{"aggregate": "incomplete", "assemblies": [ref]}],
    }
    return {"portable-provenance.json": report, "portable-python.cdx.json": bom}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("appimage", "flatpak"))
    for name in ("package", "source", "root", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("revision")
    parser.add_argument("--commit", default="")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    reports = inventory(args)
    for name, data in reports.items():
        path = args.output / name
        content = json.dumps(data, indent=2, sort_keys=True) + "\n"
        if args.verify:
            if path.read_text() != content:
                raise ValueError(f"Evidence mismatch: {name}")
        else:
            with path.open("x") as handle:
                handle.write(content)
    p = reports["portable-provenance.json"]
    print(f"PASS: {args.format} {len(p['payload_files'])} entries, "
          f"{len(p['python_versions'])} Python distributions, "
          f"{len(p['elf_paths'])} ELF files, {len(p['notice_file_candidates'])} notices")


if __name__ == "__main__":
    main()

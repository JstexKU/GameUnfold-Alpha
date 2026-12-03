"""Inventory an extracted, locally built development package without importing its code."""
import argparse
import email
import hashlib
import json
import os
import re
import stat
from pathlib import Path


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def payload(root):
    result = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in sorted(dirs + files):
            path = Path(directory) / name
            key = path.relative_to(root).as_posix()
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                target = os.readlink(path)
                result[key] = {"type": "symlink", "target": target}
            elif stat.S_ISREG(mode):
                result[key] = {"type": "file", "size": path.stat().st_size, "sha256": sha(path)}
            elif not stat.S_ISDIR(mode):
                raise ValueError(f"Unexpected payload member: {key}")
    return dict(sorted(result.items()))


def distributions(site, root, files):
    components, names, notices = [], set(), {}
    for info in sorted(site.glob("*.dist-info")):
        if info.is_symlink() or not info.is_dir():
            raise ValueError(f"Invalid distribution metadata: {info.name}")
        path = info / "METADATA"
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing distribution metadata: {info.name}")
        meta = email.message_from_bytes(path.read_bytes())
        name, version = meta["Name"], meta["Version"]
        if not name or not version or canonical(name) in names:
            raise ValueError(f"Invalid or duplicate distribution: {info.name}")
        key = canonical(name)
        names.add(key)
        prefix = info.relative_to(root).as_posix() + "/"
        license_files = [
            relative for relative in files
            if relative.startswith(prefix) and files[relative]["type"] == "file"
            and (
                relative[len(prefix):].lower().startswith("licenses/")
                or re.match(r"(?i)^(license|copying|notice|copyright)",
                            relative[len(prefix):])
            )
        ]
        notices[key] = [{"path": p, "sha256": files[p]["sha256"]} for p in license_files]
        components.append({
            "type": "application" if key == "gameunfold" else "library",
            "name": name, "version": version, "bom-ref": f"python:{key}@{version}",
            "properties": [
                {"name": "gameunfold:distribution", "value": "bundled-python"},
                {"name": "gameunfold:metadata-path", "value": prefix + "METADATA"},
                {"name": "gameunfold:declared-license-expression",
                 "value": str(meta["License-Expression"] or "UNKNOWN")},
                {"name": "gameunfold:declared-license-classifiers",
                 "value": "; ".join(c for c in meta.get_all("Classifier", [])
                                    if c.startswith("License ::")) or "UNKNOWN"},
                {"name": "gameunfold:license-file-count", "value": str(len(license_files))},
            ],
        })
    required = {"gameunfold", "pyside6-essentials", "shiboken6"}
    if names != required:
        raise ValueError(f"Unexpected native bundled distributions: {names}")
    return components, notices


def inventory(args):
    root = args.root.resolve(strict=True)
    files = payload(root)
    marker = ("usr/share/doc/gameunfold/source-revision" if args.format == "deb"
              else "opt/gameunfold/source-revision")
    if files.get(marker, {}).get("type") != "file":
        raise ValueError("Missing source marker")
    if (root / marker).read_text().strip() != args.revision:
        raise ValueError("Package revision mismatch")
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        raise ValueError("Invalid source revision")
    site = root / "opt/gameunfold/python"
    if not site.is_dir() or site.is_symlink():
        raise ValueError("Missing private Python payload")
    components, notices = distributions(site, root, files)
    own = next(c for c in components if canonical(c["name"]) == "gameunfold")
    package_ref = f"{args.format}:gameunfold@{own['version']}"
    embedded = [
        p for p in files if p.startswith("opt/gameunfold/python/PySide6/Qt/")
        and re.search(r"(?:\.so(?:\.[0-9]+)*$|/plugins/)", p)
    ]
    native = [p for p in files if re.search(r"\.so(?:\.[0-9]+)*$", p)]
    if not embedded or not native:
        raise ValueError("Bundled native Qt files missing")
    report = {
        "schema": 1, "format": args.format, "source_revision": args.revision,
        "package": args.package.name, "package_sha256": sha(args.package),
        "source_archive_sha256": sha(args.source),
        "package_metadata_sha256": sha(args.metadata),
        "external_requirements": args.metadata.read_text().splitlines(),
        "files": files, "python_license_files": notices,
        "qt_payload_paths": sorted(embedded), "native_library_paths": sorted(native),
        "limits": ["unsigned inventory-only build", "license labels are not approval",
                   "not a complete native or transitive SBOM",
                   "external requirements are declarations, not installed versions",
                   "no Qt patch or native security clearance", "no reproducibility claim"],
    }
    bom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"component": {
            "type": "application", "name": "GameUnfold", "version": own["version"],
            "bom-ref": package_ref,
            "hashes": [{"alg": "SHA-256", "content": report["package_sha256"]}],
            "properties": [
                {"name": "gameunfold:source-revision", "value": args.revision},
                {"name": "gameunfold:license-status", "value": "owner-decision-pending"},
                {"name": "gameunfold:scope", "value": "bundled Python metadata only"},
            ],
        }},
        "components": components,
        "dependencies": [{"ref": package_ref,
                          "dependsOn": sorted(c["bom-ref"] for c in components)}],
        "compositions": [{"aggregate": "incomplete", "assemblies": [package_ref]}],
    }
    return {"package-provenance.json": report, "package-python.cdx.json": bom}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("deb", "rpm"))
    for name in ("package", "source", "root", "metadata", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("revision")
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
    p = reports["package-provenance.json"]
    print(f"PASS: {args.format} {len(p['files'])} payload entries, "
          f"{len(p['python_license_files'])} bundled distributions, "
          f"{len(p['native_library_paths'])} native library paths")


if __name__ == "__main__":
    main()

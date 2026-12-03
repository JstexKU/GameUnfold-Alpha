"""Read an exact native Arch package and record a partial CycloneDX inventory."""
import argparse
import hashlib
import json
import re
import subprocess
import tarfile
from pathlib import Path, PurePosixPath


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fields(text):
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if " = " in line and not line.startswith("#"):
            key, value = line.split(" = ", 1)
            result.setdefault(key, []).append(value)
    return result


def unique(data, key):
    value, = data[key]
    return value


def read_package(package):
    files, metadata = {}, {}
    with tarfile.open(package, "r|zst") as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts:
                raise ValueError(f"Unsafe member: {member.name}")
            if member.isdir():
                continue
            name = str(name)
            if not member.isfile() or name in files:
                raise ValueError(f"Unexpected link, special file or duplicate: {name}")
            handle = archive.extractfile(member)
            if handle is None:
                raise ValueError(f"Unreadable member: {name}")
            with handle:
                if name in {".PKGINFO", ".BUILDINFO"}:
                    data = handle.read()
                    metadata[name] = fields(data.decode("utf-8"))
                    sha = hashlib.sha256(data).hexdigest()
                else:
                    sha = hashlib.file_digest(handle, "sha256").hexdigest()
            files[name] = {"sha256": sha, "size": member.size}
    if set(metadata) != {".PKGINFO", ".BUILDINFO"} or ".MTREE" not in files:
        raise ValueError("Package metadata missing")
    return files, metadata[".PKGINFO"], metadata[".BUILDINFO"]


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def inventory(package, source, recipe, srcinfo, revision):
    files, pkg, build = read_package(package)
    name = unique(pkg, "pkgname")
    version = unique(pkg, "pkgver")
    if name != "gameunfold" or unique(pkg, "arch") != "x86_64":
        raise ValueError("Unexpected package identity")
    if unique(build, "pkgname") != name or unique(build, "pkgver") != version:
        raise ValueError("Build metadata identity mismatch")
    if unique(build, "pkgbuild_sha256sum") != digest(recipe):
        raise ValueError("PKGBUILD digest mismatch")
    declared = fields(srcinfo.read_text())
    if unique(declared, "sha256sums") != digest(source):
        raise ValueError("Source archive digest mismatch")
    if set(pkg.get("depend", [])) != set(declared.get("depends", [])):
        raise ValueError("Runtime dependencies differ from generated recipe")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Invalid revision")
    components, missing, runtime_refs = [], [], []
    used = set()
    package_db = set(build.get("installed", []))
    for role, entries, scope in (
        ("runtime", pkg.get("depend", []), "required"),
        ("optional-runtime", pkg.get("optdepend", []), "optional"),
        ("build", declared.get("makedepends", []), "excluded"),
    ):
        for entry in entries:
            requirement = entry.split(": ", 1)[0]
            dependency = re.split(r"[<>=]", requirement, maxsplit=1)[0]
            if not re.fullmatch(r"[a-zA-Z0-9@._+:-]+", dependency):
                raise ValueError(f"Invalid dependency name: {dependency}")
            if dependency in used:
                raise ValueError(f"Duplicate dependency role: {dependency}")
            used.add(dependency)
            try:
                installed = command("pacman", "-Q", "--", dependency)
            except subprocess.CalledProcessError:
                if role != "optional-runtime":
                    raise
                missing.append({"name": dependency, "requirement": entry})
                continue
            actual_name, actual_version = installed.split(maxsplit=1)
            if actual_name != dependency:
                raise ValueError(f"Unexpected installed package: {installed}")
            detail = command("pacman", "-Qi", "--", dependency)
            architecture, = re.findall(r"^Architecture\s*:\s*(\S+)\s*$", detail, re.MULTILINE)
            if not re.fullmatch(r"[A-Za-z0-9_]+", architecture):
                raise ValueError(f"Invalid package architecture: {architecture}")
            # makepkg records the actual package architecture (including CachyOS
            # optimized x86_64_v3/v4), not the architecture of our output package.
            versions = {actual_version}
            if ":" not in actual_version:
                versions.add("0:" + actual_version)
            elif actual_version.startswith("0:"):
                versions.add(actual_version[2:])
            expected = {f"{dependency}-{v}-{architecture}" for v in versions}
            matching = package_db & expected
            if len(matching) != 1:
                candidates = sorted(item for item in package_db
                                    if item.startswith(dependency + "-"))
                raise ValueError(f"BUILDINFO mismatch: {installed} {architecture}; "
                                 f"expected {sorted(expected)}; recorded {candidates[:12]}")
            if role != "optional-runtime":
                subprocess.run(["pacman", "-T", requirement], check=True)
            license_label = next((line.split(":", 1)[1].strip()
                                  for line in detail.splitlines()
                                  if re.match(r"^Licenses\s*:", line)), "UNKNOWN")
            ref = f"arch:{dependency}@{actual_version}"
            components.append({
                "type": "library", "bom-ref": ref, "name": dependency,
                "version": actual_version, "scope": scope,
                "properties": [
                    {"name": "gameunfold:distribution", "value": "external-system-package"},
                    {"name": "gameunfold:dependency-role", "value": role},
                    {"name": "gameunfold:architecture", "value": architecture},
                    {"name": "gameunfold:buildinfo-entry", "value": next(iter(matching))},
                    {"name": "gameunfold:distro-license-label", "value": license_label},
                ],
            })
            if scope != "excluded":
                runtime_refs.append(ref)
    package_hash = digest(package)
    ref = f"arch:gameunfold@{version}"
    bom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"component": {
            "type": "application", "bom-ref": ref, "name": name, "version": version,
            "hashes": [{"alg": "SHA-256", "content": package_hash}],
            "externalReferences": [{"type": "vcs",
                                    "url": f"https://github.com/JstexKU/GameUnfold/tree/{revision}"}],
            "properties": [
                {"name": "gameunfold:license-status", "value": "owner-decision-pending"},
                {"name": "gameunfold:scope", "value": "direct dependencies only"},
            ],
        }},
        "components": sorted(components, key=lambda item: item["bom-ref"]),
        "dependencies": [{"ref": ref, "dependsOn": sorted(runtime_refs)}],
        "compositions": [{"aggregate": "incomplete", "assemblies": [ref]}],
    }
    provenance = {
        "schema": 1, "distribution": "private-inventory-only",
        "source_revision": revision, "package": package.name, "package_sha256": package_hash,
        "source_archive": source.name, "source_archive_sha256": digest(source),
        "pkgbuild_sha256": digest(recipe), "srcinfo_sha256": digest(srcinfo),
        "package_declared_licenses": pkg.get("license", []),
        "missing_optional_dependencies": sorted(missing, key=lambda item: item["name"]),
        "files": dict(sorted(files.items())),
        "limits": ["unsigned", "no reproducible-build claim", "no transitive dependency closure",
                   "no license clearance", "no native vulnerability clearance",
                   "no downloaded runtimes or user data inventoried"],
    }
    return {"arch-direct.cdx.json": bom, "arch-provenance.json": provenance}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "source", "recipe", "srcinfo", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("revision")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    reports = inventory(args.package, args.source, args.recipe, args.srcinfo, args.revision)
    for name, data in reports.items():
        path = args.output / name
        encoded = json.dumps(data, indent=2, sort_keys=True) + "\n"
        if args.verify:
            if path.read_text() != encoded:
                raise ValueError(f"Evidence mismatch: {name}")
        else:
            with path.open("x") as handle:
                handle.write(encoded)
    print(f"PASS: {len(reports['arch-provenance.json']['files'])} package file hashes; "
          f"{len(reports['arch-direct.cdx.json']['components'])} direct external/build components")


if __name__ == "__main__":
    main()

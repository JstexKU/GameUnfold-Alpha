"""Validate a local source-delivery manifest; never authorize publication."""
import argparse
import hashlib
import json
import re
import stat
from pathlib import Path

FORMATS = {"arch", "deb", "rpm", "appimage", "flatpak", "offline"}
KINDS = {"notice", "source", "patch", "build_recipe", "review"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,199}")
SHA = re.compile(r"[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate field: {key}")
        result[key] = value
    return result


def verify(root, expected_revision, *, signed=False):
    require(root.is_dir() and not root.is_symlink(), "Invalid staging directory")
    manifest = root / "source-delivery.json"
    require(stat.S_ISREG(manifest.lstat().st_mode), "Invalid manifest file")
    require(manifest.stat().st_size <= 16 * 1024 * 1024, "Manifest too large")
    data = json.loads(manifest.read_text(), object_pairs_hook=unique_object)
    require(set(data) == {"schema", "revision", "format", "binary", "components", "files"},
            "Unexpected manifest fields")
    require(type(data["schema"]) is int and data["schema"] == 1, "Invalid schema")
    require(re.fullmatch(r"[0-9a-f]{40}", expected_revision) and data["revision"] == expected_revision,
            "Revision mismatch")
    require(data["format"] in FORMATS, "Invalid format")
    files = {}
    for entry in data["files"]:
        require(set(entry) == {"name", "kind", "size", "sha256"}, "Invalid file fields")
        name = entry["name"]
        require(isinstance(name, str) and NAME.fullmatch(name) and name not in files
                and name != manifest.name, "Unsafe or duplicate filename")
        require(entry["kind"] in KINDS | {"binary"}, "Invalid file kind")
        require(type(entry["size"]) is int and entry["size"] > 0, "Invalid size")
        require(isinstance(entry["sha256"], str) and SHA.fullmatch(entry["sha256"]), "Invalid hash")
        path = root / name
        require(stat.S_ISREG(path.lstat().st_mode), f"Not regular: {name}")
        require(path.stat().st_size == entry["size"], f"Size mismatch: {name}")
        with path.open("rb") as handle:
            require(hashlib.file_digest(handle, "sha256").hexdigest() == entry["sha256"],
                    f"Digest mismatch: {name}")
        files[name] = entry
    extras = {"release-manifest.json", "release-manifest.json.sig"} if signed else set()
    require(not (set(files) & extras), "Reserved signature filename")
    require({p.name for p in root.iterdir()} == set(files) | {manifest.name} | extras, "Unlisted file")
    binary = data["binary"]
    require(binary in files and files[binary]["kind"] == "binary", "Missing binary")
    require(sum(f["kind"] == "binary" for f in files.values()) == 1, "Multiple binaries")
    seen, used = set(), {binary}
    require(isinstance(data["components"], list) and data["components"], "No components")
    for row in data["components"]:
        require(set(row) == {"id", "version", "scope", "license", "source_identity",
                             "materials", "review_status"}, "Invalid component fields")
        identity = row["id"]
        require(isinstance(identity, str) and identity.strip() and identity not in seen,
                "Invalid or duplicate component")
        seen.add(identity)
        require(all(isinstance(row[k], str) and row[k].strip()
                    for k in ("version", "license", "source_identity")), "Missing component identity")
        require(row["scope"] in {"bundled", "external", "build_only"}, "Invalid scope")
        require(row["review_status"] == "REVIEWED_FOR_STAGING", "Unresolved component review")
        materials = row["materials"]
        require(isinstance(materials, list) and len(set(materials)) == len(materials), "Duplicate materials")
        require(all(name in files and files[name]["kind"] != "binary" for name in materials),
                "Unknown material")
        kinds = {files[name]["kind"] for name in materials}
        required = {"review", "notice", "source", "build_recipe"} if row["scope"] == "bundled" else {"review"}
        require(required <= kinds, f"Missing required material: {identity}")
        used.update(materials)
    require("gameunfold" in seen, "Missing own-code component")
    own = next(r for r in data["components"] if r["id"] == "gameunfold")
    require(own["scope"] == "bundled" and own["license"] == "GPL-3.0-only"
            and own["source_identity"] == expected_revision, "Own-code identity mismatch")
    require(used == set(files), "Unreferenced material")
    return len(seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        count = verify(args.directory, args.revision)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"REJECTED: {error}\n")
    print(f"PASS: source delivery staging contract for {count} components")
    print("NO-GO: structural verification is not license or release approval")


if __name__ == "__main__":
    main()

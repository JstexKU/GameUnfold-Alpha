"""Inspect exact cached package and signature bytes without modifying the cache."""
import hashlib
import json
import runpy
import sys
from pathlib import Path

HELPERS = runpy.run_path(str(Path(__file__).resolve().parents[1] / "offline/upstream-lock.py"))


def inspect_cache(rows, directory):
    result = {"verified": [], "missing": [], "invalid": [], "missing_package_bytes": 0}
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("Invalid cache directory")
    for row in rows:
        filename = row["url"].rsplit("/", 1)[-1]
        for suffix, key in (("", "sha256"), (".sig", "signature_sha256")):
            path = directory / (filename + suffix)
            if path.is_symlink() or (path.exists() and not path.is_file()):
                result["invalid"].append(path.name)
            elif not path.exists():
                result["missing"].append(path.name)
                if not suffix:
                    result["missing_package_bytes"] += row["size"]
            else:
                with path.open("rb") as handle:
                    digest = hashlib.file_digest(handle, "sha256").hexdigest()
                if digest != row[key] or (not suffix and path.stat().st_size != row["size"]):
                    result["invalid"].append(path.name)
                else:
                    result["verified"].append(path.name)
    return result


def main():
    lock, pin, directory = sys.argv[1:]
    data = HELPERS["read_lock"](Path(lock), pin)
    result = inspect_cache(data["packages"], Path(directory))
    print(json.dumps(result, indent=2, sort_keys=True))
    print("Cache:", len(result["verified"]), "verified files;",
          len(result["missing"]), "missing;", len(result["invalid"]), "invalid",
          file=sys.stderr)
    print("Missing package bytes (excluding signatures):", result["missing_package_bytes"], file=sys.stderr)
    if result["invalid"]:
        raise SystemExit(4)
    if result["missing"]:
        raise SystemExit(3)


if __name__ == "__main__":
    main()

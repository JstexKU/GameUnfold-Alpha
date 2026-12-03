"""Check official Qt patch applicability on disposable cached source trees."""
import hashlib
import json
import subprocess
import sys
import tarfile
from pathlib import Path


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    cache, work = map(Path, sys.argv[1:])
    reports = work / "reports"
    records = []
    blocked = False
    for module, patches in (
        ("qtbase", ["CVE-2026-116337-qtbase-6.12-0001.diff",
                    "CVE-2026-116337-qtbase-6.12-0002.diff"]),
        ("qtdeclarative", ["CVE-2026-123706-qtdeclarative-6.12.diff"]),
    ):
        name = f"{module}-everywhere-src-6.12.0.tar.xz"
        checksum = subprocess.check_output(
            ["curl", "--fail", "--silent", "--show-error", "--location",
             "--proto", "=https", "--proto-redir", "=https", "--retry", "2",
             "--connect-timeout", "10", "--max-time", "30",
             f"https://download.qt.io/archive/qt/6.12/6.12.0/submodules/{name}.sha256"],
            text=True, timeout=100).split()[0]
        archive = cache / f"{checksum}-{name}"
        if not archive.is_file() or digest(archive) != checksum:
            raise ValueError(f"Exact verified source missing from cache: {name}")
        destination = work / module
        destination.mkdir()
        with tarfile.open(archive, "r:xz") as source:
            source.extractall(destination, filter="data")
        tree = destination / name.removesuffix(".tar.xz")
        for patch in patches:
            url = f"https://download.qt.io/official_releases/qt/6.12/{patch}"
            target = reports / patch
            subprocess.run(
                ["curl", "--fail", "--silent", "--show-error", "--location",
                 "--proto", "=https", "--proto-redir", "=https", "--retry", "2",
                 "--connect-timeout", "10", "--max-time", "30", "--output", str(target), url],
                check=True, timeout=100)
            check = subprocess.run(
                ["git", "apply", "--check", "--verbose", str(target)],
                cwd=tree, capture_output=True, text=True, check=False)
            (reports / (patch + ".check.txt")).write_text(check.stdout + check.stderr)
            if check.returncode:
                paths = subprocess.check_output(
                    ["git", "apply", "--numstat", str(target)], cwd=tree, text=True)
                for line in paths.splitlines():
                    relative = Path(line.split("\t", 2)[2])
                    if relative.is_absolute() or ".." in relative.parts:
                        raise ValueError("Unsafe patch path")
                    source_file = tree / relative
                    if source_file.is_file() and not source_file.is_symlink():
                        dest = reports / "conflict-context" / patch / relative
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(source_file.read_bytes())
                records.append({"module": module, "archive_sha256": checksum,
                                "patch": patch, "patch_sha256": digest(target),
                                "url": url, "status": "BLOCKED_CONTEXT_MISMATCH"})
                blocked = True
                print("BLOCKED: patch context mismatch:", patch, flush=True)
                # A separate diagnostic checks production hunks without claiming a full backport.
                subprocess.run(["git", "apply", "--check", "--include=src/**", str(target)], cwd=tree, check=True)
                subprocess.run(["git", "apply", "--include=src/**", str(target)], cwd=tree, check=True)
                records[-1]["production_hunks"] = "APPLIED_FOR_DIAGNOSTIC_ONLY"
                print("PASS: production hunks only:", patch, flush=True)
                continue
            subprocess.run(["git", "apply", str(target)], cwd=tree, check=True)
            records.append({"module": module, "archive_sha256": checksum,
                            "patch": patch, "patch_sha256": digest(target),
                            "url": url, "status": "APPLIES_TO_UPSTREAM_SOURCE"})
            print("PASS:", patch, flush=True)
    (reports / "qt-patch-review.json").write_text(json.dumps({
        "records": records, "release_status": "NO-GO",
        "status": "BLOCKED_CONTEXT_MISMATCH" if blocked else "PATCHES_APPLY",
        "limits": ["Official HTTPS sources, no independent signature verification",
                   "Patch applicability is not binary remediation or source correspondence",
                   "No build, install or security gate change"],
    }, indent=2, sort_keys=True) + "\n")
    if blocked:
        print("BLOCKED: full upstream patch series requires prerequisite test changes; no binary approval")
    print("PASS: source applicability diagnostic completed")


if __name__ == "__main__":
    main()

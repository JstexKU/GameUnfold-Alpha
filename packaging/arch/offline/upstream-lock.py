"""Create and validate a historical upstream-only Arch dependency acquisition lock."""
import argparse
import hashlib
import json
import re
from pathlib import Path

SNAPSHOT = "2026/11/26"
REVISION = "4b6577546d276412ee40b289afdb74bb699c6b7e"
COUNT = 322
TOTAL = 397300691
PROVIDERS = {"vulkan-driver", "lib32-vulkan-driver"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(lock):
    require(lock["schema"] == 1 and lock["snapshot"] == SNAPSHOT, "Invalid lock scope")
    require(lock["inventory_source_revision"] == REVISION, "Invalid inventory revision")
    require(set(lock["external_host_providers"]) == PROVIDERS, "Invalid host provider contract")
    rows = lock["packages"]
    require(len(rows) == COUNT and len({p["name"] for p in rows}) == COUNT, "Invalid package count")
    require(sum(p["size"] for p in rows) == TOTAL, "Invalid total size")
    for p in rows:
        name, version, repo = p["name"], p["version"], p["repo"]
        require(bool(re.fullmatch(r"[a-z0-9@._+:-]+", name)), "Invalid package name")
        require(bool(re.fullmatch(r"[A-Za-z0-9@._+~:-]+", version)), "Invalid version")
        require(repo in {"core", "extra", "multilib"}, "Invalid repository")
        require(name not in {"mesa", "lib32-mesa"} and not re.fullmatch(
            r"(?:lib32-)?(?:nvidia-utils|vulkan-(?:radeon|intel|nouveau|swrast|virtio))", name
        ), "Host graphics package in acquisition lock")
        file = p["url"].rsplit("/", 1)[-1]
        require(bool(re.fullmatch(r"[A-Za-z0-9@._+:-]+[.]pkg[.]tar[.](?:zst|xz)", file)), "Invalid filename")
        require(file.startswith(name + "-"), "Filename identity mismatch")
        require(p["url"] == f"https://archive.archlinux.org/repos/{SNAPSHOT}/{repo}/os/x86_64/{file}",
                "Noncanonical upstream URL")
        require(p["arch"] in {"any", "x86_64"} and type(p["size"]) is int and p["size"] > 0,
                "Invalid architecture or size")
        require(all(re.fullmatch(r"[a-f0-9]{64}", p[key]) for key in ("sha256", "signature_sha256")),
                "Invalid hash")
    require("umu-launcher" in {p["name"] for p in rows}, "Missing mandatory UMU")
    require(len({p["url"].rsplit("/", 1)[-1] for p in rows}) == COUNT, "Duplicate filename")


def create(provenance, output):
    data = json.loads(provenance.read_text())
    require(data["package_count"] == COUNT and data["total_bytes"] == TOTAL, "Unexpected historical inventory")
    fields = ("repo", "name", "version", "arch", "url", "size", "sha256", "signature_sha256")
    lock = {
        "schema": 1, "snapshot": data["snapshot"],
        "inventory_source_revision": data["inventory_source_revision"],
        "external_host_providers": data["external_host_providers"],
        "external_host_graphics": data["external_host_graphics"],
        "packages": sorted(({key: row[key] for key in fields} for row in data["packages"]),
                           key=lambda row: row["name"]),
        "scope": "Historical development lock; no release authorization",
    }
    validate(lock)
    output.write_text(json.dumps(lock, sort_keys=True, indent=2) + "\n")
    print("PASS: upstream-only lock", COUNT, "packages", TOTAL, "bytes")


def read_lock(path, expected):
    require(bool(re.fullmatch(r"[a-f0-9]{64}", expected)), "Trusted lock SHA256 required")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "Lock digest mismatch")
    lock = json.loads(raw)
    validate(lock)
    return lock


def match(lock, root, verified):
    rows = lock["packages"]
    expected = {(p["repo"], p["name"], p["version"]): p for p in rows}
    for filename, field in (("bundle-dependencies.txt", "url"), ("bundle-sizes.txt", "size")):
        actual = {}
        for line in (root / filename).read_text().splitlines():
            repo, name, version, value = line.split("|")
            key = (repo, name, version)
            require(key not in actual, "Duplicate resolved package")
            actual[key] = value
        require(actual == {key: str(p[field]) for key, p in expected.items()}, f"Mismatch: {filename}")
    require((root / "snapshot.txt").read_text().strip() == SNAPSHOT, "Snapshot mismatch")
    require(set((root / "required-host-providers.txt").read_text().splitlines()) == PROVIDERS,
            "Host providers mismatch")
    graphics = [line.split("|") for line in (root / "host-graphics-packages.txt").read_text().splitlines()]
    require(sorted(graphics) == sorted(lock["external_host_graphics"]), "Host graphics mismatch")
    if verified:
        actual = {}
        for line in (root / "verified-packages.txt").read_text().splitlines():
            repo, name, version, package_hash, signature_hash = line.split("|")
            key = (repo, name, version)
            require(key not in actual, "Duplicate verified package")
            actual[key] = (package_hash, signature_hash)
        require(actual == {key: (p["sha256"], p["signature_sha256"]) for key, p in expected.items()},
                "Verified package or signature digest mismatch")
    print("PASS: historical lock matches", "signature-verified closure" if verified else "resolved plan")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    make = sub.add_parser("create")
    make.add_argument("provenance", type=Path)
    make.add_argument("output", type=Path)
    check = sub.add_parser("check")
    check.add_argument("lock", type=Path)
    check.add_argument("sha256")
    check.add_argument("work", type=Path)
    check.add_argument("--verified", action="store_true")
    args = parser.parse_args()
    if args.mode == "create":
        create(args.provenance, args.output)
    else:
        match(read_lock(args.lock, args.sha256), args.work, args.verified)


if __name__ == "__main__":
    main()

"""Reconcile signed Arch snapshot package metadata with the verified closure."""
import argparse
import json
import re
from pathlib import Path


def lines(path, count):
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split("|")
        if len(parts) != count or any(not p for p in parts):
            raise ValueError(f"Invalid row: {path.name}")
        result.append(parts)
    if not result:
        raise ValueError(f"Empty {path.name}")
    return result


def indexed(rows, key):
    output = {}
    for row in rows:
        identity = tuple(row[i] for i in key)
        if identity in output:
            raise ValueError(f"Duplicate row: {identity}")
        output[identity] = row
    return output


def metadata(path):
    data = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if " = " in line and not line.startswith("#"):
            key, value = line.split(" = ", 1)
            data.setdefault(key, []).append(value)
    return data


def single(data, key):
    value, = data[key]
    return value


def inventory(root, revision):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Invalid inventory source revision")
    snapshot = (root / "snapshot.txt").read_text().strip()
    if not re.fullmatch(r"\d{4}/\d{2}/\d{2}", snapshot):
        raise ValueError("Invalid snapshot")
    plan = indexed(lines(root / "bundle-dependencies.txt", 4), (0, 1, 2))
    sizes = indexed(lines(root / "bundle-sizes.txt", 4), (0, 1, 2))
    verified = indexed(lines(root / "verified-packages.txt", 5), (0, 1, 2))
    if plan.keys() != sizes.keys() or plan.keys() != verified.keys():
        raise ValueError("Resolved, sized and signature-verified packages differ")
    host = lines(root / "host-graphics-packages.txt", 4)
    host_names = {r[1] for r in host}
    if host_names != {"mesa", "lib32-mesa"}:
        raise ValueError(f"Unexpected host graphics exclusions: {host_names}")
    providers = (root / "required-host-providers.txt").read_text().splitlines()
    if set(providers) != {"vulkan-driver", "lib32-vulkan-driver"}:
        raise ValueError("Unexpected host providers")
    records = []
    components = []
    seen = set()
    missing_license = []
    missing_notices = []
    for identity, (_, name, version, url) in sorted(plan.items()):
        repo = identity[0]
        if name in seen or not re.fullmatch(r"[a-z0-9@._+:-]+", name):
            raise ValueError(f"Invalid or duplicate package: {name}")
        seen.add(name)
        if name in host_names or re.fullmatch(
            r"(?:lib32-)?(?:nvidia-utils|vulkan-(?:radeon|intel|nouveau|swrast|virtio))", name
        ):
            raise ValueError(f"Host graphics package included: {name}")
        filename = url.rsplit("/", 1)[-1]
        if url != f"https://archive.archlinux.org/repos/{snapshot}/{repo}/os/x86_64/{filename}":
            raise ValueError(f"Unexpected archive URL: {url}")
        data = metadata(root / "package-metadata" / f"{name}.info")
        if single(data, "pkgname") != name or single(data, "pkgver") != version:
            raise ValueError(f"Signed package metadata mismatch: {name}")
        arch = single(data, "arch")
        if arch not in {"any", "x86_64"}:
            raise ValueError(f"Unexpected snapshot package architecture: {arch}")
        package_hash, signature_hash = verified[identity][3:]
        if not all(re.fullmatch(r"[0-9a-f]{64}", x) for x in (package_hash, signature_hash)):
            raise ValueError("Invalid verified digest")
        size = int(sizes[identity][3])
        if size <= 0:
            raise ValueError("Invalid package size")
        labels = data.get("license", [])
        notices = sorted(set((root / "package-metadata" / f"{name}.notices").read_text().splitlines()))
        if not labels:
            missing_license.append(name)
        if not notices:
            missing_notices.append(name)
        ref = f"arch:{name}@{version}"
        records.append({
            "repo": repo, "name": name, "version": version, "arch": arch,
            "url": url, "size": size, "sha256": package_hash,
            "signature_sha256": signature_hash, "declared_licenses": labels,
            "notice_path_candidates": notices, "depends": data.get("depend", []),
            "optional_dependencies": data.get("optdepend", []),
            "provides": data.get("provides", []),
            "upstream_url": data.get("url", []),
        })
        components.append({
            "type": "library", "name": name, "version": version, "bom-ref": ref,
            "hashes": [{"alg": "SHA-256", "content": package_hash}],
            "externalReferences": [{"type": "distribution", "url": url}],
            "properties": [
                {"name": "gameunfold:arch-repository", "value": repo},
                {"name": "gameunfold:arch-architecture", "value": arch},
                {"name": "gameunfold:signature-sha256", "value": signature_hash},
                {"name": "gameunfold:declared-license-labels",
                 "value": "; ".join(labels) or "UNKNOWN"},
            ],
        })
    expected_metadata = {f"{name}.{suffix}" for name in seen for suffix in ("info", "notices")}
    if {p.name for p in (root / "package-metadata").iterdir()} != expected_metadata:
        raise ValueError("Package metadata set differs from verified closure")
    ref = "offline-base:snapshot:" + snapshot.replace("/", "-")
    report = {
        "schema": 1, "scope": "signed snapshot dependencies only",
        "inventory_source_revision": revision, "snapshot": snapshot,
        "package_count": len(records), "total_bytes": sum(r["size"] for r in records),
        "packages": records, "missing_license_labels": sorted(missing_license),
        "without_package_local_notice_candidates": sorted(missing_notices),
        "external_host_graphics": host, "external_host_providers": providers,
        "limits": ["not a full Offline Base artifact or source offer",
                   "application package inventoried separately",
                   "license labels and notice paths are not redistribution clearance",
                   "common licenses may reside in other packages",
                   "native embedded components and dependency graph incomplete",
                   "no fresh installation or redistribution"],
    }
    bom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"component": {"type": "application", "name": "GameUnfold Offline Base dependencies",
                                   "version": snapshot.replace("/", "-"), "bom-ref": ref}},
        "components": components,
        "dependencies": [{"ref": ref, "dependsOn": sorted(c["bom-ref"] for c in components)}],
        "compositions": [{"aggregate": "incomplete", "assemblies": [ref]}],
    }
    return {"offline-provenance.json": report, "offline-snapshot.cdx.json": bom}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    reports = inventory(args.root, args.revision)
    for name, data in reports.items():
        content = json.dumps(data, sort_keys=True, indent=2) + "\n"
        path = args.output / name
        if args.verify:
            if path.read_text() != content:
                raise ValueError(f"Evidence mismatch: {name}")
        else:
            with path.open("x") as handle:
                handle.write(content)
    p = reports["offline-provenance.json"]
    print(f"PASS: {p['package_count']} signed snapshot dependencies, {p['total_bytes']} bytes; "
          f"{len(p['missing_license_labels'])} missing license labels; "
          f"{len(p['without_package_local_notice_candidates'])} without local notice candidates")


if __name__ == "__main__":
    main()

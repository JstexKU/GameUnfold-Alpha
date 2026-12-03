"""Read-only historical package advisory queries, not candidate security clearance."""
import datetime
import json
import subprocess
import sys
from pathlib import Path

OSV = "https://api.osv.dev/v1/querybatch"
ARCH = "https://security.archlinux.org/all.json"


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def fetch(url, dest, payload=None):
    command = ["curl", "--fail", "--location", "--proto", "=https", "--proto-redir", "=https",
               "--connect-timeout", "15", "--max-time", "120", "--retry", "2",
               "--max-filesize", str(32 * 1024 * 1024), "--silent", "--show-error",
               "--output", str(dest)]
    if payload is not None:
        command += ["--header", "Content-Type: application/json", "--data-binary", "@" + str(payload)]
    result = subprocess.run([*command, url], check=False)
    if result.returncode:
        raise ValueError(f"Advisory request failed: {result.returncode} {url}")
    return read(dest)


def identities(root, scope):
    if scope == "ubuntu":
        data = read(root / "input/ubuntu/appimage-source-pins.json")
        pins = {(p["source"], p["version"]) for p in data["source_pins"]}
        assert len(pins) == 71
        return sorted(("Ubuntu:24.04:LTS", name, version) for name, version in pins)
    umu = read(root / "input/umu/umu-vendored-license-register.json")
    wheel = read(root / "input/wheels/flatpak-wheel-review.json")
    assert len(umu["distributions"]) == len(wheel["wheel_lock"]) == 5
    pins = {(n, p["version"]) for n, p in umu["distributions"].items()}
    pins.update((n, p["filename"].split("-")[1]) for n, p in wheel["wheel_lock"].items())
    assert len(pins) == 10
    return sorted(("PyPI", name, version) for name, version in pins)


def osv_review(root, scope, rows):
    output = root / "reports"
    for start in range(0, len(rows), 20):
        batch = rows[start:start + 20]
        queries = [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in batch]
        request = output / f"osv-request-{start}.json"
        write(request, {"queries": queries})
        try:
            reply = fetch(OSV, output / f"osv-response-{start}.json", request)
            results = reply["results"]
            if len(results) != len(batch):
                raise ValueError("OSV response cardinality mismatch")
            for row, result in zip(batch, results, strict=True):
                if not isinstance(result, dict) or set(result) - {"vulns", "next_page_token"}:
                    raise ValueError("Unexpected OSV result")
                vulns = result.get("vulns", [])
                if not isinstance(vulns, list) or not all(isinstance(v, dict) and v.get("id") for v in vulns):
                    raise ValueError("Invalid OSV vulnerability list")
                yield {"ecosystem": row[0], "name": row[1], "version": row[2],
                       "status": "OPEN_PAGINATION" if result.get("next_page_token") else
                       ("ADVISORIES_FOUND" if vulns else "NO_MATCH_RETURNED"),
                       "advisories": vulns}
        except (ValueError, KeyError, TypeError, OSError) as exc:
            print("OPEN OSV batch", scope, start, str(exc), flush=True)
            # If validation fails partway through a batch, the caller rejects duplicate rows.
            for e, n, v in batch:
                yield {"ecosystem": e, "name": n, "version": v,
                       "status": "OPEN_QUERY_FAILED", "error": str(exc)}


def arch_review(root):
    output = root / "reports"
    lock = read(root / "input/arch/arch-upstream-lock.json")
    rows = lock["packages"]
    assert len(rows) == len({p["name"] for p in rows}) == 322
    try:
        feed = fetch(ARCH, output / "arch-security-feed.json")
        if not isinstance(feed, list) or not feed:
            raise ValueError("Invalid Arch tracker feed")
        groups = {}
        for group in feed:
            packages = group["packages"]
            if not isinstance(packages, list) or not all(isinstance(p, str) for p in packages):
                raise ValueError("Unexpected Arch packages")
            for package in packages:
                groups.setdefault(package, []).append(group)
        for p in rows:
            matches = groups.get(p["name"], [])
            # Do not infer the affected range of a historical version from a rolling-release group.
            yield {"name": p["name"], "version": p["version"],
                   "status": "OPEN_VERSION_RANGE_REVIEW" if matches else "NO_NAME_MATCH_RETURNED",
                   "tracker_groups": matches}
    except (ValueError, KeyError, TypeError, OSError) as exc:
        for p in rows:
            yield {"name": p["name"], "version": p["version"],
                   "status": "OPEN_QUERY_FAILED", "error": str(exc)}


def main():
    location, scope = sys.argv[1:]
    root = Path(location)
    if scope == "arch":
        rows = list(arch_review(root))
        expected = 322
    else:
        assert scope in {"ubuntu", "python"}
        pins = identities(root, scope)
        rows = list(osv_review(root, scope, pins))
        expected = len(pins)
    # A failed batch may have yielded preceding rows; retain only the last diagnostic per identity.
    by_identity = {(r["name"], r["version"]): r for r in rows}
    assert len(by_identity) == expected
    rows = list(by_identity.values())
    counts = {}
    for row in rows:
        status = row["status"]
        counts[status] = counts.get(status, 0) + 1
        if status not in {"NO_MATCH_RETURNED", "NO_NAME_MATCH_RETURNED"}:
            print(status, row["name"], row["version"], flush=True)
    write(root / "reports/security-review.json", {
        "scope": scope, "queried_at_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "source": ARCH if scope == "arch" else OSV, "rows": rows, "counts": counts,
        "release_status": "NO-GO",
        "explicit_open_gates": ["Qt native CVE-2026-116337 and CVE-2026-123706 patch evidence",
                                "Static AppImage runtime, Kerberos, embedded native wheel code",
                                "External Flatpak runtime, distro/host dependencies, candidate inventory"],
        "limits": ["Historical versions, not a single candidate or proof of exploitability",
                   "No match is not security clearance; data coverage may be incomplete",
                   "Arch name matches require version and backport review",
                   "OSV batch returns advisory IDs/modified timestamps, not remediation decisions"],
    })
    print("REVIEW", scope, expected, json.dumps(counts, sort_keys=True))
    assert not counts.get("OPEN_QUERY_FAILED") and not counts.get("OPEN_PAGINATION"), "Incomplete advisory queries"


if __name__ == "__main__":
    main()

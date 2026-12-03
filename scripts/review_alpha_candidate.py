"""Inspect the pinned existing Alpha package; never publish or execute its payload."""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from finalize_arch_artifact import verify
from verify_alpha_baseline import ROOT, api, require


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def command(*args):
    return subprocess.check_output(args, timeout=180)


def git(*args):
    return command("git", "-C", str(ROOT), *args)


def fetch(work, name, pin, run_id):
    artifact = api(f"actions/artifacts/{pin['id']}")
    require(not artifact["expired"] and artifact["workflow_run"]["id"] == run_id,
            "Unexpected artifact identity")
    require(artifact["digest"] == "sha256:" + pin["sha256"], "Unexpected API digest")
    require(0 < artifact["size_in_bytes"] <= 20 * 1024**2, "Unexpected artifact size")
    archive = work / f"{name}.zip"
    with archive.open("xb") as handle:
        subprocess.run(["gh", "api",
                        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts/{pin['id']}/zip"],
                       stdout=handle, timeout=180, check=True)
    require(digest(archive) == pin["sha256"], "Artifact bytes mismatch")
    output = work / name
    output.mkdir()
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        require(len(entries) <= 40 and sum(i.file_size for i in entries) <= 30 * 1024**2,
                "Unexpected ZIP size")
        for item in entries:
            require(item.filename == Path(item.filename).name and not item.is_dir()
                    and item.filename not in {"", ".", ".."}, "Unexpected ZIP member")
            with (output / item.filename).open("xb") as handle:
                handle.write(source.read(item))
    return output


def fields(raw):
    result = {}
    for line in raw.decode().splitlines():
        if " = " in line and not line.startswith("#"):
            key, value = line.strip().split(" = ", 1)
            result.setdefault(key, []).append(value)
    return result


def inspect(package, revision, version, srcinfo):
    tracked = git("ls-tree", "-r", "--name-only", revision, "src/gameunfold").decode().splitlines()
    source = {p.removeprefix("src/"): p for p in tracked}
    require(all(p.endswith((".py", ".svg")) for p in tracked), "Unknown source resource")
    abi = "usr/lib/python3.14/site-packages/"
    expected = {abi + p: git("show", f"{revision}:{original}") for p, original in source.items()}
    license_bytes = git("show", f"{revision}:LICENSE")
    dist = abi + f"gameunfold-{version}.dist-info/"
    expected.update({
        "usr/share/licenses/gameunfold/LICENSE": license_bytes,
        dist + "licenses/LICENSE": license_bytes,
        "usr/share/applications/gameunfold.desktop":
            git("show", f"{revision}:packaging/linux/gameunfold.desktop"),
        "usr/share/icons/hicolor/scalable/apps/gameunfold.svg":
            git("show", f"{revision}:src/gameunfold/assets/gameunfold.svg"),
    })
    if git("ls-tree", "--name-only", revision, "NOTICE").strip() == b"NOTICE":
        expected[dist + "licenses/NOTICE"] = git("show", f"{revision}:NOTICE")
    generated = {dist + p for p in ("METADATA", "RECORD", "WHEEL", "entry_points.txt", "top_level.txt")}
    generated.add("usr/bin/gameunfold")
    generated.update({".PKGINFO", ".BUILDINFO", ".MTREE"})
    files, metadata = {}, {}
    total = 0
    with tarfile.open(package, "r|zst") as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            require(not path.is_absolute() and ".." not in path.parts, "Unsafe package path")
            if member.isdir():
                continue
            name = str(path)
            require(member.isfile() and name not in files, f"Unexpected member {name}")
            total += member.size
            require(total <= 20 * 1024**2 and len(files) < 2000, "Package limit exceeded")
            with archive.extractfile(member) as handle:
                data = handle.read()
            if name in expected:
                require(data == expected[name], f"Source mismatch: {name}")
                role = "exact-source"
            elif name in generated:
                role = "generated-metadata-or-entrypoint"
            else:
                match = re.fullmatch(r"(.+)/__pycache__/([^/]+)\.cpython-314(?:\.opt-1)?\.pyc", name)
                require(match is not None and f"{match[1]}/{match[2]}.py" in expected,
                        f"Unknown payload: {name}")
                role = "generated-bytecode-not-reproduced"
            require(not data.startswith(b"\x7fELF") and not data.startswith(b"MZ"),
                    f"Unexpected native executable: {name}")
            if name in {".PKGINFO", ".BUILDINFO"}:
                metadata[name] = fields(data)
            files[name] = {"sha256": hashlib.sha256(data).hexdigest(),
                           "size": len(data), "role": role}
    require(set(expected) | generated <= files.keys(), "Required payload missing")
    pkg, build = metadata[".PKGINFO"], metadata[".BUILDINFO"]
    for info in (pkg, build):
        require(info["pkgname"] == ["gameunfold"] and info["pkgver"] == [version + "-1"],
                "Package metadata mismatch")
    require(pkg["license"] == ["GPL-3.0-only"] and pkg["arch"] == ["x86_64"],
            "Unexpected license or architecture")
    declared = fields(srcinfo.read_bytes())
    require(set(pkg["depend"]) == set(declared["depends"]), "Dependency declaration mismatch")
    # Recreate source archive and recipe, not a binary rebuild. Git/gzip differences
    # are explicit blockers rather than silently accepting a different source hash.
    stem = "gameunfold-" + version
    archive_bytes = git("archive", "--format=tar.gz", f"--prefix={stem}/", revision)
    source_hash = hashlib.sha256(archive_bytes).hexdigest()
    template = git("show", f"{revision}:packaging/arch/PKGBUILD.in").decode()
    recipe = template.replace("@VERSION@", version).replace("@SHA256@", source_hash).encode()
    recipe_hash = hashlib.sha256(recipe).hexdigest()
    require(declared["sha256sums"] == [source_hash], "Source archive digest differs")
    require(build["pkgbuild_sha256sum"] == [recipe_hash], "Recipe digest differs")
    return files, pkg, build, archive_bytes, recipe


def tracker(output, pkg, build, *, feed=None):
    if feed is None:
        feed = output / "arch-security-feed.json"
        subprocess.run(["curl", "--fail", "--location", "--proto", "=https",
                    "--proto-redir", "=https", "--connect-timeout", "15",
                    "--retry", "2", "--retry-delay", "3", "--retry-max-time", "240",
                        "--max-time", "90", "--max-filesize", str(30 * 1024**2),
                    "--silent", "--show-error", "--output", str(feed),
                    "https://security.archlinux.org/all.json"], check=True, timeout=360)
    groups = json.loads(feed.read_text())
    require(isinstance(groups, list) and groups, "Invalid Arch tracker feed")
    rows = []
    for role, requirements in (("required", pkg["depend"]), ("optional", pkg.get("optdepend", []))):
        for requirement in requirements:
            name = re.split(r"[<>=]", requirement.split(": ", 1)[0], maxsplit=1)[0]
            # Pacman versions and releases cannot contain hyphens; names can.
            candidates = [v for v in build["installed"] if v.rsplit("-", 3)[0] == name]
            version = None
            if len(candidates) == 1:
                _, pkgver, pkgrel, _ = candidates[0].rsplit("-", 3)
                version = f"{pkgver}-{pkgrel}"
            matches = []
            for group in groups:
                if name not in group["packages"]:
                    continue
                fixed = group.get("fixed")
                status = "OPEN_VERSION_OR_BACKPORT_REVIEW"
                if version and isinstance(fixed, str) and re.fullmatch(r"[0-9A-Za-z:._+~\-]+", fixed):
                    cmp = int(command("vercmp", version, fixed).strip())
                    status = "AT_OR_ABOVE_TRACKER_FIXED" if cmp >= 0 else "OPEN_BELOW_FIXED"
                matches.append({"group": group.get("name"), "fixed": fixed,
                                "issues": group.get("issues", []), "status": status})
            rows.append({"name": name, "role": role, "build_version": version,
                         "buildinfo_candidates": candidates, "advisories": matches,
                         "status": "NAME_MATCH_REVIEW" if matches else "NO_NAME_MATCH_RETURNED"})
    return rows


def main(work):
    pin = json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())
    revision, version = pin["revision"], pin["version"]
    require(pin["publication"] == "BLOCKED", "Publication must remain blocked")
    for run_id in pin["runs"].values():
        run = api(f"actions/runs/{run_id}")
        require(run["head_sha"] == revision and run["conclusion"] == "success"
                and run["status"] == "completed", "Unaccepted candidate CI")
    arch = fetch(work, "arch", pin["artifacts"]["arch"], pin["runs"]["arch"])
    audit = fetch(work, "python", pin["artifacts"]["python"], pin["runs"]["python"])
    verify(arch, version, revision)
    require((audit / "source-revision.txt").read_text().strip() == revision, "Audit revision differs")
    qt = json.loads((audit / "qt-advisory.json").read_text())
    require(qt["status"] == "PASS_VERSION_GATE" and qt["embedded_qt"] == "6.12.1",
            "Qt evidence mismatch")
    for scope in ("ci-installed", "flatpak-declared"):
        require((audit / f"{scope}.exit").read_text().strip() == "0", "Audit failure")
        rows = json.loads((audit / f"{scope}.json").read_text())["dependencies"]
        require(rows and all(not row["vulns"] and "skip_reason" not in row for row in rows),
                "Unexpected audit findings")
    package = arch / f"gameunfold-{version}-1-x86_64.pkg.tar.zst"
    files, pkg, build, source, recipe = inspect(package, revision, version, arch / "SRCINFO")
    output = work / "reports"
    output.mkdir()
    (output / f"gameunfold-{version}.tar.gz").write_bytes(source)
    (output / "PKGBUILD").write_bytes(recipe)
    rights = json.loads(git("show", f"{revision}:docs/release-evidence/owner-rights-confirmations.json"))
    require(rights["statements"]["logo_distribution_rights"]["status"] == "OWNER_CONFIRMED",
            "Logo distribution statement missing")
    rows = tracker(output, pkg, build)
    report = {
        "revision": revision, "version": version, "package_sha256": digest(package),
        "files": files, "source_sha256": hashlib.sha256(source).hexdigest(),
        "recipe_sha256": hashlib.sha256(recipe).hexdigest(),
        "native_direct_dependencies": rows, "python_audit": qt,
        "queried_at_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "publication": "BLOCKED",
        "open": ["native advisory applicability and transitive closure",
                 "downloaded UMU/Proton runtime security", "logo license terms and fixture notices",
                 "generated bytecode reproducibility not established",
                 "production signing", "physical acceptance", "owner publication approval"],
    }
    (output / "candidate-review.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("PASS: existing candidate source, recipe and payload inventory verified", flush=True)
    print("FILES", len(files), "EXACT SOURCE", sum(r["role"] == "exact-source" for r in files.values()))
    print("DIRECT DEPENDENCIES", len(rows), "NAME MATCHES", sum(bool(r["advisories"]) for r in rows))
    print("PUBLICATION BLOCKED: review remaining gates")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

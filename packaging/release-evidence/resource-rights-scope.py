"""Check tracked resource scope and report unresolved rights without inferring grants."""
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCOPES = ("src/gameunfold/assets/", "tests/fixtures/")
POLICY = {
    "src/gameunfold/assets/compact.svg": ("project-logo", "OWNER_CONFIRMED_GPL_3_0_ONLY"),
    "src/gameunfold/assets/gameunfold.svg": ("project-logo", "OWNER_CONFIRMED_GPL_3_0_ONLY"),
    "tests/fixtures/launch_failure.log": ("synthetic-test", "OPEN_CONTRIBUTION_RIGHTS"),
    "tests/fixtures/libarchive/NOTICE.txt": ("upstream-notice", "RETAIN_UNCHANGED"),
    "tests/fixtures/libarchive/rar-fixtures.json": ("upstream-fixtures", "OPEN_PER_FIXTURE_TERMS"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()


def validate_scope(paths):
    scoped = {path for path in paths if path.startswith(SCOPES)}
    require(scoped == POLICY.keys(), f"Resource scope differs: {sorted(scoped ^ POLICY.keys())}")


def validate_svg(raw):
    require(b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper(),
            "SVG external declaration")
    root = ET.fromstring(raw)
    allowed = {"svg", "defs", "linearGradient", "stop", "path", "rect", "g"}
    ids = {element.get("id") for element in root.iter() if element.get("id")}
    for element in root.iter():
        require(element.tag.startswith("{http://www.w3.org/2000/svg}"), "Unexpected namespace")
        require(element.tag.rsplit("}", 1)[-1] in allowed, "Unreviewed SVG element")
        for key, value in element.attrib.items():
            require(not key.lower().startswith("on") and "href" not in key.lower()
                    and key != "style", "Unreviewed SVG attribute")
            if "url(" in value.lower():
                reference = re.fullmatch(r"url\(#([A-Za-z0-9_-]+)\)", value)
                require(reference is not None and reference.group(1) in ids, "External SVG URL")


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True)


def rejects(callback):
    try:
        callback()
    except ValueError:
        return
    raise AssertionError("Unexpected acceptance")


def main():
    output = Path(sys.argv[1])
    tracked = git("ls-files", "-z").split("\0")
    validate_scope(tracked)
    evidence = json.loads((ROOT / "docs/release-evidence/resource-rights.json").read_text())
    require(evidence["resources"].keys() == POLICY.keys(), "Historical evidence scope differs")
    rows = []
    for path, (kind, status) in sorted(POLICY.items()):
        source = ROOT / path
        require(source.is_file() and not source.is_symlink(), f"Unsafe resource: {path}")
        raw = source.read_bytes()
        require(blob(raw) == evidence["resources"][path], f"Unreviewed resource bytes: {path}")
        if kind == "project-logo":
            validate_svg(raw)
        rows.append({"path": path, "kind": kind, "status": status,
                     "sha256": hashlib.sha256(raw).hexdigest()})
    fixtures = json.loads((ROOT / "tests/fixtures/libarchive/rar-fixtures.json").read_text())
    pins = evidence["fixture_git_blob_sha1"]
    require(fixtures.keys() == pins.keys(), "Fixture set differs")
    require(all(blob(raw.encode()) == pins[name] for name, raw in fixtures.items()),
            "Fixture content differs from historical upstream evidence")
    notice = (ROOT / "tests/fixtures/libarchive/NOTICE.txt").read_text()
    require("libarchive/tree/v3.8.2/libarchive/test" in notice, "Missing upstream reference")
    require("Redistributions of source code must retain" in notice, "Missing source notice")
    require("Redistributions in binary form must reproduce" in notice, "Missing binary notice")
    authors = git("log", "--format=%an").splitlines()
    require(bool(authors), "Missing Git history")
    rejects(lambda: validate_scope([*tracked, "src/gameunfold/assets/unknown.svg"]))
    rejects(lambda: validate_scope([p for p in tracked if p != "tests/fixtures/libarchive/NOTICE.txt"]))
    rejects(lambda: validate_svg(b'<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.invalid/x"/></svg>'))
    rejects(lambda: validate_svg(b'<svg xmlns="http://www.w3.org/2000/svg"><path fill="url(https://example.invalid/x)"/></svg>'))
    confirmations = json.loads((ROOT / "docs/release-evidence/owner-rights-confirmations.json").read_text())
    require(confirmations["schema"] == 1, "Invalid owner record schema")
    statements = confirmations["statements"]
    require(statements["logo_distribution_rights"]["status"] == "OWNER_CONFIRMED", "Missing logo statement")
    require(set(statements["logo_distribution_rights"]["scope"]) == {p for p, (k, _) in POLICY.items() if k == "project-logo"}, "Logo scope mismatch")
    require(statements["contribution_distribution_rights"]["status"] == "OWNER_CONFIRMED", "Missing code statement")
    require(statements["contribution_distribution_rights"]["license"] == "GPL-3.0-only", "License scope mismatch")
    require(statements["logo_distribution_rights"]["license_terms"] == "GPL-3.0-only", "Unconfirmed logo terms")
    require(statements["third_party_material_declaration"]["status"] == "OWNER_DECLARED_NONE_KNOWN_ADDITIONAL", "Missing qualified declaration")
    require(confirmations["publication_policy"]["signing_key_custody"] == "owner-local",
            "Unexpected key custody policy")
    require(confirmations["publication_policy"]["production_fingerprint"] == "OPEN",
            "Production fingerprint not yet approved")
    require(confirmations["release_authorization"] == "OPEN", "No release authorization")
    report = {
        "revision": git("rev-parse", "HEAD").strip(), "resources": rows,
        "fixture_upstream_git_blobs": pins, "git_author_name_count": len(set(authors)),
        "git_commit_count": len(authors), "own_code_license": "GPL-3.0-only",
        "owner_confirmations": confirmations,
        "release_status": "NO-GO",
        "limits": [
            "Scope is tracked asset and fixture directories, not a scan of all possible embedded content",
            "Git identity and checksums are not proof of authorship, assignment or permission",
            "Owner statements recorded, not independently verified; per-fixture terms remain open",
        ],
    }
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("PASS: five tracked resources, five upstream fixture identities, four negative tests")
    print("Recorded distinct Git author names:", len(set(authors)))
    print("OWNER_CONFIRMED: logo distribution and own code; qualified third-party declaration recorded; NO-GO")


if __name__ == "__main__":
    main()

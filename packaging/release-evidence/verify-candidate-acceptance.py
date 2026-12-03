"""Bind final acceptance evidence to exact signed staging; never publish or authorize."""
import argparse
import hashlib
import json
import re
import runpy
import stat
from pathlib import Path

HERE = Path(__file__).parent
SIGNED = runpy.run_path(str(HERE / "verify-signed-source-delivery.py"))
HELPERS = runpy.run_path(str(HERE / "verify-source-delivery.py"))
FORMATS = {"arch", "deb", "rpm", "appimage", "flatpak", "offline"}
COMMON = {"security", "source_notice_review", "native_signature", "physical_acceptance"}
SHA = re.compile(r"[a-f0-9]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    require(stat.S_ISREG(path.lstat().st_mode), f"Not a regular file: {path.name}")
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_pinned(path, pin):
    require(bool(SHA.fullmatch(pin)), "Invalid independent acceptance digest")
    require(stat.S_ISREG(path.lstat().st_mode), "Acceptance record must be regular")
    require(0 < path.stat().st_size <= 1024 * 1024, "Invalid acceptance record size")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == pin, "Acceptance record digest mismatch")
    return json.loads(raw, object_pairs_hook=HELPERS["unique_object"])


def validate(record, revision, version, format_name, channel, binary_hash, manifest_hash,
             inventory_hash, evidence):
    require(format_name in FORMATS and channel in {"ci-test", "private-preview", "release"},
            "Invalid expected scope")
    require(bool(re.fullmatch(r"[a-f0-9]{40}", revision)), "Invalid expected revision")
    require(bool(re.fullmatch(r"[0-9]+(?:[.][0-9]+)+(?:a[1-9][0-9]*)?", version)), "Invalid expected version")
    require(all(SHA.fullmatch(value) for value in (binary_hash, manifest_hash, inventory_hash)),
            "Invalid expected digest")
    fields = {"schema", "revision", "version", "format", "channel", "binary_sha256",
              "signed_manifest_sha256", "inventory_sha256", "reviews"}
    require(set(record) == fields and type(record["schema"]) is int and record["schema"] == 1,
            "Invalid acceptance schema")
    require((record["revision"], record["version"], record["format"], record["channel"])
            == (revision, version, format_name, channel), "Acceptance identity mismatch")
    require((record["binary_sha256"], record["signed_manifest_sha256"], record["inventory_sha256"])
            == (binary_hash, manifest_hash, inventory_hash), "Acceptance artifact mismatch")
    expected = COMMON | ({"offline_install"} if format_name == "offline" else set())
    require(isinstance(record["reviews"], list), "Invalid review list")
    seen = set()
    for review in record["reviews"]:
        require(set(review) == {"id", "status", "evidence", "sha256"}, "Invalid review fields")
        key = review["id"]
        require(key in expected and key not in seen, "Unexpected or duplicate review")
        seen.add(key)
        require(review["status"] == "PASS", f"Unresolved review: {key}")
        filename = review["evidence"]
        require(bool(HELPERS["NAME"].fullmatch(filename)) and filename in evidence,
                "Unlisted review evidence")
        require(bool(SHA.fullmatch(review["sha256"])) and evidence[filename] == review["sha256"],
                "Review evidence digest mismatch")
    require(seen == expected, "Missing mandatory review")
    require(len({r["evidence"] for r in record["reviews"]}) == len(expected),
            "Distinct review evidence required")
    return len(seen)


def verify(root, acceptance, acceptance_pin, keyring, fingerprint, revision,
           version, format_name, channel, inventory_pin, evidence_root):
    SIGNED["verify"](root, keyring, fingerprint, revision, version, channel, inventory_pin)
    source = json.loads((root / "source-delivery.json").read_text(),
                        object_pairs_hook=HELPERS["unique_object"])
    require(source["format"] == format_name, "Signed staging format mismatch")
    record = read_pinned(acceptance, acceptance_pin)
    require(evidence_root.is_dir() and not evidence_root.is_symlink(), "Invalid evidence directory")
    evidence = {}
    for review in record["reviews"]:
        name = review["evidence"]
        require(isinstance(name, str) and HELPERS["NAME"].fullmatch(name), "Unsafe evidence name")
        evidence[name] = digest(evidence_root / name)
    return validate(record, revision, version, format_name, channel, digest(root / source["binary"]),
                    digest(root / "release-manifest.json"), inventory_pin, evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path)
    parser.add_argument("acceptance", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--keyring", type=Path, required=True)
    for name in ("fingerprint", "revision", "version", "inventory-digest", "acceptance-digest"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--format", choices=sorted(FORMATS), required=True)
    parser.add_argument("--channel", choices=("ci-test", "private-preview", "release"), required=True)
    args = parser.parse_args()
    count = verify(args.staging, args.acceptance, args.acceptance_digest, args.keyring,
                   args.fingerprint, args.revision, args.version, args.format, args.channel,
                   args.inventory_digest, args.evidence)
    print(f"PASS: {count} acceptance evidence references bound to signed staging")
    print("NO PUBLICATION AUTHORIZATION: independent substantive review and owner decision required")


if __name__ == "__main__":
    main()

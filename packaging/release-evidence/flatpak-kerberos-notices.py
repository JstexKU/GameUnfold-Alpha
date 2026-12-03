"""Verify the shipped MIT Kerberos notices against the pinned source archive."""
import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath

PIN = "fe90af8441ad9fa9b064b8e53077cefb782a96f8a68276b031dc54af1789ff0b"


def main():
    source, inventory, output = map(Path, sys.argv[1:])
    report = json.loads(inventory.read_text())
    assert report["format"] == "flatpak" and len(report["elf"]) == 253
    with source.open("rb") as handle:
        assert hashlib.file_digest(handle, "sha256").hexdigest() == PIN
    output.mkdir(parents=True, exist_ok=True)
    records = {}
    shipped = {}
    with tarfile.open(source, "r:*") as archive:
        for member in archive:
            rel = PurePosixPath(member.name)
            assert not rel.is_absolute() and ".." not in rel.parts
            if not member.isfile():
                continue
            if not (re.match(r"(?i)^(license|copying|copyright|notice|authors)(?:[._-]|$)", rel.name)
                    or (len(rel.parts) == 2 and rel.name == "README")):
                continue
            assert member.size < 8 * 1024 * 1024
            handle = archive.extractfile(member)
            assert handle is not None
            with handle:
                raw = handle.read()
            digest = hashlib.sha256(raw).hexdigest()
            dest = output / "original-notices" / str(rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as target:
                target.write(raw)
            records[str(rel)] = digest
            if len(rel.parts) == 2 and rel.name in ("README", "NOTICE"):
                key = "share/licenses/mit-kerberos/" + rel.name
                # README is not selected by the historical generic notice regex.
                # Only assert a payload hash when the prior inventory recorded it.
                expected = report["notice_candidates"].get(key)
                if expected is not None:
                    assert digest == expected
                shipped[key] = {"source_sha256": digest, "payload_sha256": expected,
                                "status": "EXACT_BYTES" if expected else "OPEN_PAYLOAD_HASH"}
    assert len(shipped) == 2
    assert shipped["share/licenses/mit-kerberos/NOTICE"]["status"] == "EXACT_BYTES"
    candidates = []
    for path, info in report["elf"].items():
        if re.match(r"^(lib(?:krb5(?:support)?|k5crypto|gssapi_krb5|gssrpc|kadm5[^.]*|kdb5|com_err|verto)[.]|(?:krb5|gssapi)/)", Path(path).name) or re.search(r"/(?:krb5|gssapi)/", path):
            candidates.append({"path": path, "sha256": info["sha256"],
                               "status": "OPEN_SOURCE_FAMILY_CANDIDATE"})
    assert candidates
    (output / "kerberos-notice-review.json").write_text(json.dumps({
        "version": "1.22.3", "archive_sha256": PIN, "source_notice_candidates": records,
        "shipped_notice_comparison": shipped, "native_candidates": candidates,
        "limits": ["Pinned source archive verified; upstream signature not independently checked",
                   "README presence established by historical inventory; hash absent unless recorded",
                   "ELF filename candidates are not reproducible source-build proof",
                   "Per-file licenses, bundled helper components and distribution obligations remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: pinned MIT Kerberos source archive and shipped NOTICE hash")
    print("Source notice candidates:", len(records), "ELF family candidates:", len(candidates))
    print("Shipped notice comparison:", json.dumps(shipped, sort_keys=True))


if __name__ == "__main__":
    main()

"""Test acceptance record structure with synthetic evidence; no real approvals or keys."""
import copy
import hashlib
import json
import runpy
import tempfile
from pathlib import Path

HELPERS = runpy.run_path(str(Path(__file__).with_name("verify-candidate-acceptance.py")))
REV = "a" * 40
VERSION = "0.0.30"
BINARY = "b" * 64
MANIFEST = "c" * 64
INVENTORY = "d" * 64


def rejects(callback):
    try:
        callback()
    except ValueError:
        return
    raise AssertionError("Unexpected acceptance")


def fixture(format_name):
    keys = sorted(HELPERS["COMMON"] | ({"offline_install"} if format_name == "offline" else set()))
    evidence = {key + ".json": hashlib.sha256(key.encode()).hexdigest() for key in keys}
    record = {"schema": 1, "revision": REV, "version": VERSION, "format": format_name,
              "channel": "ci-test", "binary_sha256": BINARY, "signed_manifest_sha256": MANIFEST,
              "inventory_sha256": INVENTORY,
              "reviews": [{"id": key, "status": "PASS", "evidence": key + ".json",
                           "sha256": evidence[key + ".json"]} for key in keys]}
    return record, evidence


def check(record, evidence, format_name):
    return HELPERS["validate"](record, REV, VERSION, format_name, "ci-test",
                               BINARY, MANIFEST, INVENTORY, evidence)


def main():
    for format_name in sorted(HELPERS["FORMATS"]):
        record, evidence = fixture(format_name)
        assert check(record, evidence, format_name) == len(record["reviews"])
    record, evidence = fixture("offline")
    for key, value in (("revision", "0" * 40), ("version", "0.0.29"), ("format", "arch"),
                       ("channel", "release"), ("binary_sha256", "0" * 64),
                       ("signed_manifest_sha256", "0" * 64), ("inventory_sha256", "0" * 64)):
        rejects(lambda key=key, value=value: check({**record, key: value}, evidence, "offline"))
    for mutation in ("missing", "duplicate", "pending", "tampered", "traversal", "reused"):
        altered = copy.deepcopy(record)
        reviews = altered["reviews"]
        if mutation == "missing":
            reviews.pop()
        elif mutation == "duplicate":
            reviews.append(reviews[0])
        elif mutation == "pending":
            reviews[0]["status"] = "PENDING"
        elif mutation == "tampered":
            reviews[0]["sha256"] = "0" * 64
        elif mutation == "traversal":
            reviews[0]["evidence"] = "../review.json"
        else:
            reviews[1]["evidence"] = reviews[0]["evidence"]
            reviews[1]["sha256"] = reviews[0]["sha256"]
        rejects(lambda altered=altered: check(altered, evidence, "offline"))
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "acceptance.json"
        path.write_text(json.dumps(record))
        pin = hashlib.sha256(path.read_bytes()).hexdigest()
        assert HELPERS["read_pinned"](path, pin) == record
        rejects(lambda: HELPERS["read_pinned"](path, "0" * 64))
        path.write_text('{"schema":1,"schema":1}')
        rejects(lambda: HELPERS["read_pinned"](path, hashlib.sha256(path.read_bytes()).hexdigest()))
    print("PASS: six synthetic format contracts and 15 negative scenarios")


if __name__ == "__main__":
    main()

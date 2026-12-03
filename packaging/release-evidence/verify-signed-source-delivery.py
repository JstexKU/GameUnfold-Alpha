"""Bind source delivery to independently pinned inventory and signed payload bytes."""
import argparse
import hashlib
import json
import runpy
import subprocess
from pathlib import Path

HERE = Path(__file__).parent
SOURCE = runpy.run_path(str(HERE / "verify-source-delivery.py"))
SIGNED = runpy.run_path(str(HERE / "verify-release-manifest.py"))


def verify(root, keyring, fingerprint, revision, version, channel, inventory_digest):
    SIGNED["verify"](root, keyring, fingerprint, revision, version, channel)
    count = SOURCE["verify"](root, revision, signed=True)
    data = json.loads((root / "source-delivery.json").read_text(),
                      object_pairs_hook=SOURCE["unique_object"])
    inventory = next((f for f in data["files"] if f["name"] == "component-inventory.json"), None)
    if not inventory or inventory["kind"] != "review" or inventory["sha256"] != inventory_digest:
        raise ValueError("Independent inventory digest mismatch")
    raw = (root / inventory["name"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != inventory_digest:
        raise ValueError("Inventory digest mismatch")
    inventory = json.loads(raw, object_pairs_hook=SOURCE["unique_object"])
    if set(inventory) != {"schema", "revision", "format", "binary_sha256", "components"}:
        raise ValueError("Invalid inventory fields")
    binary = next(f for f in data["files"] if f["name"] == data["binary"])
    if (type(inventory["schema"]) is not int or inventory["schema"] != 1
            or inventory["revision"] != revision or inventory["format"] != data["format"]
            or inventory["binary_sha256"] != binary["sha256"]):
        raise ValueError("Inventory artifact identity mismatch")

    def identities(rows):
        result = {}
        for row in rows:
            identity = row["id"]
            if identity in result:
                raise ValueError("Duplicate inventory component")
            result[identity] = (row["version"], row["scope"], row["source_identity"])
        return result

    if any(set(row) != {"id", "version", "scope", "source_identity"}
           for row in inventory["components"]):
        raise ValueError("Invalid inventory component fields")
    if identities(inventory["components"]) != identities(data["components"]):
        raise ValueError("Component inventory mismatch")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--keyring", type=Path, required=True)
    for name in ("fingerprint", "revision", "version", "inventory-digest"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--channel", choices=sorted(SIGNED["CHANNELS"]), required=True)
    args = parser.parse_args()
    try:
        count = verify(args.directory, args.keyring, args.fingerprint, args.revision,
                       args.version, args.channel, args.inventory_digest)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"REJECTED: {error}\n")
    print(f"PASS: signed source delivery and independently pinned inventory: {count} components")
    print("NO-GO: inventory completeness and legal review are separate release gates")


if __name__ == "__main__":
    main()

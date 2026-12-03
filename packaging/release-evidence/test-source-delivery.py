"""Exercise source-delivery contract using synthetic files only."""
import copy
import hashlib
import json
import runpy
import tempfile
from pathlib import Path

verify = runpy.run_path(str(Path(__file__).with_name("verify-source-delivery.py")))["verify"]
REV = "a" * 40


def main():
    with tempfile.TemporaryDirectory(prefix="gu-source-delivery-") as directory:
        root = Path(directory)
        files = []
        for kind in ("binary", "notice", "source", "build_recipe", "review", "patch"):
            name = kind + ".fixture"
            raw = f"synthetic {kind}\n".encode()
            (root / name).write_bytes(raw)
            files.append({"name": name, "kind": kind, "size": len(raw),
                          "sha256": hashlib.sha256(raw).hexdigest()})
        data = {"schema": 1, "revision": REV, "format": "deb", "binary": "binary.fixture",
                "files": files, "components": [{"id": "gameunfold", "version": "0.0.30",
                    "scope": "bundled", "license": "GPL-3.0-only", "source_identity": REV,
                    "materials": [f["name"] for f in files if f["kind"] != "binary"],
                    "review_status": "REVIEWED_FOR_STAGING"}]}
        manifest = root / "source-delivery.json"

        def write(value):
            manifest.write_text(json.dumps(value))

        def reject(label, value, expected, revision=REV):
            write(value)
            try:
                verify(root, revision)
            except (OSError, ValueError, TypeError, KeyError) as error:
                assert expected in str(error), error
            else:
                raise AssertionError(f"Accepted {label}")
            print("PASS: rejected", label)

        write(data)
        assert verify(root, REV) == 1
        print("PASS: valid synthetic staging contract")
        reject("wrong revision", data, "Revision mismatch", "b" * 40)
        altered = copy.deepcopy(data)
        altered["components"][0]["review_status"] = "OPEN"
        reject("unresolved review", altered, "Unresolved component review")
        altered = copy.deepcopy(data)
        altered["components"][0]["materials"].remove("source.fixture")
        reject("missing source", altered, "Missing required material")
        altered = copy.deepcopy(data)
        altered["components"][0]["materials"].remove("notice.fixture")
        reject("missing notice", altered, "Missing required material")
        altered = copy.deepcopy(data)
        altered["files"][0]["name"] = "../outside"
        reject("traversal", altered, "Unsafe or duplicate")
        altered = copy.deepcopy(data)
        altered["files"].append(altered["files"][0])
        reject("duplicate file", altered, "Unsafe or duplicate")
        altered = copy.deepcopy(data)
        altered["components"][0]["license"] = "MIT"
        reject("wrong own license", altered, "Own-code identity mismatch")
        path = root / "source.fixture"
        original = path.read_bytes()
        path.write_bytes(b"X" + original[1:])
        reject("source tampering", data, "Digest mismatch")
        path.write_bytes(original)
        path.unlink()
        path.symlink_to(root / "notice.fixture")
        reject("symlink", data, "Not regular")
        path.unlink()
        path.write_bytes(original)
        extra = root / "extra"
        extra.write_text("unlisted")
        reject("unlisted file", data, "Unlisted file")
        extra.unlink()
        write(data)
        assert verify(root, REV) == 1
        print("PASS: source delivery structural contract and ten negative scenarios")


if __name__ == "__main__":
    main()

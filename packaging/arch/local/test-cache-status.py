"""Exercise cache inspection with synthetic data; no network or real cache mutation."""
import hashlib
import runpy
import tempfile
from pathlib import Path

inspect_cache = runpy.run_path(str(Path(__file__).with_name("cache-status.py")))["inspect_cache"]


def main():
    package, signature = b"fixture", b"fixture-signature"
    name = "fixture-1-1-any.pkg.tar.zst"
    row = {"url": "https://example.invalid/" + name, "size": len(package),
           "sha256": hashlib.sha256(package).hexdigest(),
           "signature_sha256": hashlib.sha256(signature).hexdigest()}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        result = inspect_cache([row], root)
        assert len(result["missing"]) == 2 and result["missing_package_bytes"] == len(package)
        (root / name).write_bytes(package)
        result = inspect_cache([row], root)
        assert len(result["verified"]) == 1 and result["missing_package_bytes"] == 0
        sig = root / (name + ".sig")
        sig.write_bytes(signature)
        assert len(inspect_cache([row], root)["verified"]) == 2
        (root / name).write_bytes(b"corrupt")
        assert inspect_cache([row], root)["invalid"] == [name]
        (root / name).write_bytes(package)
        sig.write_bytes(b"wrong-signature")
        assert inspect_cache([row], root)["invalid"] == [sig.name]
        sig.unlink()
        sig.symlink_to(root / name)
        assert inspect_cache([row], root)["invalid"] == [sig.name]
        assert sig.is_symlink()
        sig.unlink()
        sig.mkdir()
        assert inspect_cache([row], root)["invalid"] == [sig.name]
    print("PASS: missing, complete, same-size corruption, wrong signature, symlink and directory")


if __name__ == "__main__":
    main()

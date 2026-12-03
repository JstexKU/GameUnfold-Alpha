"""Check owner-license decision without clearing composite release gates."""
import hashlib
import tomllib
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[2]
    text = (root / "LICENSE").read_bytes()
    reference = (root / "docs/release-evidence/umu-1.4.4/LICENSE").read_bytes()
    assert text == reference
    assert b"Version 3, 29 June 2007" in text
    assert b"END OF TERMS AND CONDITIONS" in text
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    assert project["license"] == {"file": "LICENSE"}
    assert "License :: OSI Approved :: GNU General Public License v3 (GPLv3)" in project["classifiers"]
    assert "license=('GPL-3.0-only')" in (root / "packaging/arch/PKGBUILD.in").read_text()
    assert "GPL-3.0-only" in (root / "README.md").read_text()
    decision = (root / "docs/LICENSE_DECISION.md").read_text()
    assert "GPL-3.0-only" in decision and "NO-GO" in decision
    assert "LicenseRef-GameUnfold-Development-Only" in (root / "packaging/rpm/gameunfold.spec").read_text()
    print("PASS: owner GPL-3.0-only decision, root license, Python and Arch declarations")
    print("GPL text SHA256:", hashlib.sha256(text).hexdigest())
    print("NO-GO: composite package release remains blocked")


if __name__ == "__main__":
    main()

"""Report exact project license declarations and metadata migration limits."""
import json
import runpy
import tomllib
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[2]
    evidence = root / "packaging/release-evidence"
    runpy.run_path(str(evidence / "owner-license.py"))["main"]()
    runpy.run_path(str(evidence / "owner-license-packaging.py"))["main"]()
    config = tomllib.loads((root / "pyproject.toml").read_text())
    project = config["project"]
    assert project["license"] == {"file": "LICENSE"}
    assert config["build-system"]["requires"] == ["setuptools>=69"]
    lock = json.loads((root / "packaging/flatpak/build-tools-lock.json").read_text())
    assert lock["setuptools"]["filename"] == "setuptools-84.2.1-py3-none-any.whl"
    decision = (root / "docs/LICENSE_DECISION.md").read_text()
    assert "GPL-3.0-only" in decision
    assert "PEP 639" in decision
    assert "NO-GO" in decision
    print("PASS: GPL-3.0-only declaration and existing backend compatibility contract")
    print("DEFERRED: PEP 639 migration requires backend floor and offline build review")
    print("NO-GO: composite package licenses and rights obligations remain open")


if __name__ == "__main__":
    main()

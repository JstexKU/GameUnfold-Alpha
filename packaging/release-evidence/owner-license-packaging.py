"""Verify own-code license staging contracts without building composite packages."""
import json
import subprocess
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[2]
    contracts = {
        "packaging/arch/PKGBUILD.in": '$pkgdir/usr/share/licenses/gameunfold/LICENSE',
        "packaging/deb/build.sh": '$root/usr/share/doc/gameunfold/LICENSE',
        "packaging/rpm/build.sh": '$work/stage/usr/share/licenses/gameunfold/LICENSE',
        "packaging/appimage/build-appdir.sh": '$app/usr/share/licenses/gameunfold/LICENSE',
    }
    for name, target in contracts.items():
        path = root / name
        subprocess.run(["bash", "-n", str(path)], check=True)
        text = path.read_text()
        assert f'install -Dm644 LICENSE "{target}"' in text or f'install -Dm644 /tmp/gu-source/LICENSE "{target}"' in text
        assert f'cmp LICENSE "{target}"' in text or f'cmp /tmp/gu-source/LICENSE "{target}"' in text
        print("PASS:", name)
    manifest = json.loads((root / "packaging/flatpak/io.github.JstexKU.GameUnfold.json").read_text())
    module = next(m for m in manifest["modules"] if isinstance(m, dict) and m["name"] == "gameunfold")
    assert "install -Dm644 LICENSE /app/share/licenses/gameunfold/LICENSE" in module["build-commands"]
    assert "cmp LICENSE /app/share/licenses/gameunfold/LICENSE" in module["build-commands"]
    spec = (root / "packaging/rpm/gameunfold.spec").read_text()
    assert "%license /usr/share/licenses/gameunfold/LICENSE" in spec
    assert "LicenseRef-GameUnfold-Development-Only" in spec
    print("PASS: Flatpak and RPM staging contracts")
    print("NO-GO: third-party compliance and actual composite payload verification remain open")


if __name__ == "__main__":
    main()

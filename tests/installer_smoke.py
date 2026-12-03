"""Build benign installer fixtures and exercise current read-only scanner.

Used by native-installers CI. The Windows binaries are never executed.
"""
import shutil
import subprocess
import sys
from pathlib import Path

from gameunfold.downloads.analysis import scan

NSIS = """
Unicode true
Name "GameUnfold fixture"
OutFile "setup-nsis.exe"
InstallDir "$TEMP\\GameUnfoldFixture"
Section
  SetOutPath "$INSTDIR"
  File "payload.txt"
SectionEnd
"""

WIX = """<?xml version="1.0" encoding="utf-8"?>
<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi">
  <Product Id="D03680A8-748F-407C-963A-3E8E8DDF2034"
           Name="GameUnfold fixture" Language="1033" Version="1.0.0"
           Manufacturer="GameUnfold" UpgradeCode="EE2A580E-F7BC-4A9A-AD6B-F5CB17318EB9">
    <Package InstallerVersion="200" Compressed="yes" InstallScope="perUser"/>
    <Media Id="1" Cabinet="payload.cab" EmbedCab="yes"/>
    <Directory Id="TARGETDIR" Name="SourceDir">
      <Directory Id="LocalAppDataFolder">
        <Directory Id="INSTALLDIR" Name="GameUnfoldFixture">
          <Component Id="Payload" Guid="5B30F43B-882B-4E6F-A54B-1C43FC6AD56D">
            <File Id="Text" Source="payload.txt" KeyPath="yes"/>
          </Component>
        </Directory>
      </Directory>
    </Directory>
    <Feature Id="Complete" Level="1">
      <ComponentRef Id="Payload"/>
    </Feature>
  </Product>
</Wix>
"""


def build(root, inno):
    build_dir = root / "build"
    samples = root / "samples"
    build_dir.mkdir()
    samples.mkdir()
    (build_dir / "payload.txt").write_text("Harmless test payload\n", encoding="utf-8")
    (build_dir / "fixture.nsi").write_text(NSIS, encoding="utf-8")
    (build_dir / "fixture.wxs").write_text(WIX, encoding="utf-8")
    subprocess.run(["makensis", "fixture.nsi"], cwd=build_dir, check=True, timeout=60)
    subprocess.run(
        ["wixl", "-o", "fixture.msi", "fixture.wxs"],
        cwd=build_dir, check=True, timeout=60,
    )
    for name in ("setup-nsis.exe", "fixture.msi"):
        shutil.copyfile(build_dir / name, samples / name)
    shutil.copyfile(inno, samples / "setup-inno.exe")
    return samples


def main():
    root, inno = (Path(p).resolve() for p in sys.argv[1:])
    root.mkdir(parents=True, exist_ok=True)
    samples = build(root, inno)
    result = scan(samples)
    found = {item.path: item for item in result.findings}
    for name in ("setup-nsis.exe", "setup-inno.exe", "fixture.msi"):
        item = found[name]
        print(f"{name}: {item.kind} ({item.detail})")
        assert item.kind == "installer", f"Installer not recognized: {name}"
    expected = {
        "setup-nsis.exe": "NSIS", "setup-inno.exe": "Inno Setup", "fixture.msi": "MSI",
    }
    for name, technology in expected.items():
        evidence = found[name].evidence
        assert evidence is not None and evidence.technology == technology, (name, evidence)
        assert evidence.confidence == "signature"
        neutral = name.replace("setup-", "neutral-") if name.endswith(".exe") else "neutral.bin"
        renamed = samples / neutral
        shutil.copyfile(samples / name, renamed)
    result = scan(samples)
    plans = {plan.path: plan for plan in result.plans}
    for name, technology in expected.items():
        renamed = name.replace("setup-", "neutral-") if name.endswith(".exe") else "neutral.bin"
        plan = plans[renamed]
        print(f"Renamed sample: {renamed}: {plan.evidence.technology}")
        assert plan.evidence.technology == technology
    print("Installer technology: 6/6 including renamed samples. No Windows code executed.")


if __name__ == "__main__":
    main()

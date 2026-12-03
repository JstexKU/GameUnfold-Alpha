"""Read-only scoped callsite and system component evidence; never invoke vulnerable tools."""
import json
import re
import subprocess
import sys
from pathlib import Path

from verify_alpha_baseline import ROOT, require


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True, timeout=30)


def main(output):
    pin = json.loads((ROOT / "docs/release-evidence/alpha-candidate.json").read_text())
    rev = pin["revision"]
    paths = git("ls-tree", "-r", "--name-only", rev, "src/gameunfold").splitlines()
    patterns = {
        "coreutils": re.compile(r"\b(?:sort|coreutils)\b"),
        "cryptsetup": re.compile(r"\b(?:cryptsetup|cryptroot|mkinitcpio|initramfs|dracut)\b"),
        "xdg-utils": re.compile(r"xdg-email|mailto:|xdg-open|QDesktopServices|openUrl|webbrowser"),
    }
    hits = {key: [] for key in patterns}
    for path in paths:
        if not path.endswith(".py"):
            continue
        for line_no, line in enumerate(git("show", f"{rev}:{path}").splitlines(), 1):
            for key, pattern in patterns.items():
                if pattern.search(line):
                    hits[key].append({"path": path, "line": line_no, "text": line.strip()})
    packages = {}
    for name in patterns:
        result = subprocess.run(["pacman", "-Q", name], check=False, capture_output=True, text=True, timeout=15)
        require(result.returncode == 0, f"Missing observed package: {name}")
        packages[name] = result.stdout.strip()
    observed = {}
    for path in (Path("/usr/bin/xdg-email"), Path("/usr/lib/initcpio/hooks/encrypt"),
                 Path("/usr/lib/initcpio/install/sd-encrypt")):
        if path.is_file():
            observed[str(path)] = subprocess.run(
                ["pacman", "-Qo", str(path)], check=True, capture_output=True, text=True,
                timeout=15).stdout.strip()
    result = {"revision": rev, "packages": packages, "callsite_matches": hits,
              "observed_file_owners": observed, "publication": "BLOCKED",
              "limits": ["Lexical matches only; indirect Qt, shell, Proton and OS behavior not excluded",
                         "No vulnerable executable invoked or crafted input tested",
                         "System package patch ancestry and exact runtime exposure remain open"]}
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    for key, rows in hits.items():
        print("CALLSITES", key, len(rows), flush=True)
        for row in rows:
            print("MATCH", json.dumps(row, ensure_ascii=False), flush=True)
    print("OBSERVED", json.dumps(packages), json.dumps(observed), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

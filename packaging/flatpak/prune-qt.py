"""Apply reviewed Qt pruning only in isolated Flatpak SDK staging."""
import hashlib
import json
import runpy
from pathlib import Path


def main():
    site = Path("/app/lib/python3.13/site-packages")
    if not site.is_dir() or not Path("/.flatpak-info").is_file():
        raise ValueError("Expected isolated Flatpak SDK staging")
    source = Path(__file__).resolve().parent
    manifest = json.loads((source.parent / "appimage/qt-pruning-manifest.json").read_text())
    scope = runpy.run_path(str(source.parent / "qt-minimal/prune-trial.py"))
    files, native, groups = scope["graph"](site)
    removed = set().union(*groups.values())
    if removed != set(manifest):
        raise ValueError("Candidate paths differ from reviewed CI manifest")
    providers = {}
    for name, info in native.items():
        for soname in info["provides"]:
            providers.setdefault(soname, set()).add(name)
    for name, info in native.items():
        if name not in removed:
            for need in info["needed"]:
                owners = providers.get(need, set())
                if owners and owners <= removed:
                    raise ValueError(f"Surviving dependency: {name}: {need}")
    report = {}
    for name in sorted(removed):
        path = files[name]
        if path.is_symlink() or path.stat().st_size != manifest[name]:
            raise ValueError("Unexpected staged file: " + name)
        with path.open("rb") as handle:
            report[name] = {"bytes": manifest[name], "sha256": hashlib.file_digest(handle, "sha256").hexdigest()}
    report_path = Path("/app/share/gameunfold/qt-pruning-report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    for name in sorted(removed):
        files[name].unlink()
    print("PASS: reviewed staged Qt pruning", len(removed), sum(manifest.values()))


if __name__ == "__main__":
    main()

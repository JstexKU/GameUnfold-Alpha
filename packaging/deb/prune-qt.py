"""Apply reviewed Qt pruning only to disposable DEB staging."""
import hashlib
import json
import runpy
import sys
from pathlib import Path

EXPECTED = {
    "pyside6_essentials": "16f4b5e41daf49235ae048458243da9efe5f3d8040f9cc5aa454ce69893d3bd9",
    "shiboken6": "3bde565bb0890044b5c7f63808adddede5abc241e9395a2bfed61919884d6240",
}


def verify_wheels(wheelhouse):
    for name, digest in EXPECTED.items():
        wheel, = wheelhouse.glob(name + "-6.12.0-*.whl")
        with wheel.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                raise ValueError("Unexpected wheel hash: " + wheel.name)


def main():
    if sys.argv[1] == "verify-wheels":
        verify_wheels(Path(sys.argv[2]).resolve(strict=True))
        return
    if sys.argv[1] != "prune":
        raise ValueError("Unknown operation")
    site, wheelhouse, output = (Path(arg).resolve(strict=False) for arg in sys.argv[2:])
    if not site.is_dir() or site.parts[-4:] != ("package", "opt", "gameunfold", "python") or site.parent.parent.parent.parent.parent != Path("/tmp"):
        raise ValueError("Expected disposable DEB staging site")
    verify_wheels(wheelhouse)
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
    output.write_text(json.dumps(report, indent=2) + "\n")
    for name in sorted(removed):
        files[name].unlink()
    print("PASS: reviewed staged Qt pruning", len(removed), sum(manifest.values()))


if __name__ == "__main__":
    main()

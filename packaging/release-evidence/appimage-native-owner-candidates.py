"""Identify candidate Ubuntu package owners for historical AppImage native files."""
import json
import re
import sys
from pathlib import Path

# Explicit candidate rules, not a dpkg ownership database or a license grant.
RULES = {
    "libarchive": ["libarchive13t64"],
    "libSDL2": ["libsdl2-2.0-0"],
    "libtorrent-rasterbar": ["libtorrent-rasterbar2.0t64", "libtorrent-rasterbar2.0"],
    "libtorrent.cpython": ["python3-libtorrent"],
    "libssl": ["libssl3t64", "libssl3"],
    "libcrypto": ["libssl3t64", "libssl3"],
    "libz.so": ["zlib1g"],
    "libzstd": ["libzstd1"],
    "liblzma": ["liblzma5"],
    "libbz2": ["libbz2-1.0"],
    "liblz4": ["liblz4-1"],
    "libxml2": ["libxml2"],
    "libexpat": ["libexpat1"],
    "libffi": ["libffi8"],
    "libsqlite3": ["libsqlite3-0"],
    "libreadline": ["libreadline8t64", "libreadline8"],
    "libncursesw": ["libncursesw6"],
    "libtinfo": ["libtinfo6"],
    "libuuid": ["libuuid1"],
    "libstdc++": ["libstdc++6"],
    "libgcc_s": ["libgcc-s1"],
    "libglib-2.0": ["libglib2.0-0t64"],
    "libgobject-2.0": ["libglib2.0-0t64"],
    "libgio-2.0": ["libglib2.0-0t64"],
    "libgmodule-2.0": ["libglib2.0-0t64"],
    "libgthread-2.0": ["libglib2.0-0t64"],
    "libgssapi_krb5": ["libgssapi-krb5-2"],
    "libkrb5.so": ["libkrb5-3"],
    "libkrb5support": ["libkrb5support0"],
    "libk5crypto": ["libk5crypto3"],
    "libcom_err": ["libcom-err2"],
    "libkeyutils": ["libkeyutils1"],
    "libdbus-1": ["libdbus-1-3"],
    "libfontconfig": ["libfontconfig1"],
    "libfreetype": ["libfreetype6"],
    "libpng16": ["libpng16-16t64"],
    "libharfbuzz": ["libharfbuzz0b"],
    "libxkbcommon-x11": ["libxkbcommon-x11-0"],
    "libxkbcommon.so": ["libxkbcommon0"],
    "libxcb.so": ["libxcb1"],
    "libX11-xcb": ["libx11-xcb1"],
    "libX11.so": ["libx11-6"],
    "libXau": ["libxau6"],
    "libXdmcp": ["libxdmcp6"],
}


def main():
    root, output = map(Path, sys.argv[1:])
    native = json.loads((root / "native/native-register.json").read_text())
    app = native["formats"]["appimage"]
    assert len(app["elf"]) == 376
    assert app["source_revision"] == "d633177c6237a8c40a120f71f03da0481566cee9"
    package_lists = list((root / "build").rglob("distro-packages.tsv"))
    package_list, = package_lists
    packages = {}
    for line in package_list.read_text().splitlines():
        name, version = line.split("\t")
        assert name and version and name not in packages
        packages[name] = version
    assert "python3-libtorrent" in packages
    rows = []
    for path, info in sorted(app["elf"].items()):
        name = Path(path).name
        candidates = []
        if re.search(r"(?i)(PySide6|shiboken6|libQt6)", path):
            status = "QT_REVIEW_OPEN"
        elif path == "usr/bin/python3.12" or "/lib-dynload/" in path:
            status = "CPYTHON_REVIEW_OPEN"
        else:
            for prefix, owners in RULES.items():
                if name.startswith(prefix):
                    candidates.extend(owners)
            if name.startswith("libxcb-"):
                component = name.split(".so", 1)[0].lower()
                candidates.extend(p for p in packages if p.startswith(component))
            if name.startswith("libboost_"):
                component = name.split(".so", 1)[0].replace("_", "-")
                candidates.extend(p for p in packages if p.startswith(component))
            status = "OPEN_NAME_CANDIDATE" if any(p in packages for p in candidates) else "OPEN_UNMAPPED"
        rows.append({"path": path, "sha256": info["sha256"], "status": status,
                     "installed_package_candidates": [
                         {"name": p, "version": packages[p]} for p in sorted(set(candidates)) if p in packages
                     ], "license": "UNVERIFIED", "source": "UNVERIFIED"})
    counts = {}
    for row in rows:
        status = row["status"]
        counts[status] = counts.get(status, 0) + 1
    output.mkdir(parents=True, exist_ok=True)
    (output / "appimage-native-owner-candidates.json").write_text(json.dumps({
        "source_revision": app["source_revision"], "rows": rows, "counts": counts,
        "package_list": packages, "external_or_unresolved": app["external_or_unresolved"],
        "limits": ["Historical installed package list, not exact file ownership or binary hash matching",
                   "Qt and CPython are routed to separate reviews, not cleared",
                   "No license grants or release authorization"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: 376 historical AppImage ELF occurrences classified")
    print("Installed packages in build evidence:", len(packages))
    print("Review counts:", json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()

"""Read only cached Qt wheel archives; do not install or execute wheel code."""
import email
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

GPL_REVIEW = (
    "CanvasPainter", "Coap", "Graphs", "Grpc", "HttpServer", "Lottie",
    "Mqtt", "NetworkAuth", "QmlCompiler", "Quick3D", "QuickTimeline",
    "VirtualKeyboard", "WaylandCompositor",
)
ADVISORY_REVIEW = ("VectorImage", "Qt6Quick", "Qt6Qml", "Qt6Network", "Qt6Xml", "Qt6Core5Compat")
PINS = {"pyside6-essentials", "shiboken6"}


def main():
    wheelhouse, output, revision = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Invalid source revision")
    rows = {}
    for path in sorted(wheelhouse.glob("*.whl")):
        name = path.name.split("-")[0].lower().replace("_", "-")
        if name not in PINS:
            continue
        if name in rows:
            raise ValueError(f"Duplicate wheel: {name}")
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        with zipfile.ZipFile(path) as archive:
            members = [m.filename for m in archive.infolist() if not m.is_dir()]
            if len(members) != len(set(members)):
                raise ValueError(f"Duplicate ZIP members: {name}")
            metadata, = [p for p in members if p.endswith(".dist-info/METADATA")]
            meta = email.message_from_bytes(archive.read(metadata))
            if meta["Name"].lower().replace("_", "-") != name or meta["Version"] != "6.12.0":
                raise ValueError(f"Unexpected wheel identity: {name}")
            native = sorted(p for p in members if re.search(r"\.so(?:\.[0-9]+)*$", p))
            notices = sorted(p for p in members if re.search(
                r"(?i)(?:^|/)(?:licenses?/|license[^/]*$|copying[^/]*$|notice[^/]*$|copyright[^/]*$)",
                p,
            ))
            def matching(terms, members=members):
                return sorted(p for p in members if any(
                    term.lower() in p.lower() for term in terms
                ))
            rows[name] = {
                "filename": path.name, "sha256": digest, "version": meta["Version"],
                "license_expression": meta["License-Expression"] or "UNKNOWN",
                "license_classifiers": [v for v in meta.get_all("Classifier", [])
                                        if v.startswith("License ::")],
                "native_paths": native,
                "notice_candidates": [{"path": p, "sha256": hashlib.sha256(
                    archive.read(p)).hexdigest()} for p in notices],
                "gpl_review_paths": matching(GPL_REVIEW),
                "advisory_review_paths": matching(ADVISORY_REVIEW),
                "sbom_candidates": matching(("sbom", ".spdx")),
                "tool_paths": sorted(p for p in members if "/bin/" in p
                                     or "/scripts/" in p or "/libexec/" in p),
            }
    if rows.keys() != PINS:
        raise ValueError(f"Missing exact reduced Qt wheels: {PINS - rows.keys()}")
    report = {
        "revision": revision, "wheels": rows,
        "limits": [
            "Original cached wheels, not final package contents",
            "Name matching flags review candidates; not proof of licensing or CVE reachability",
            "Absence of a filename does not exclude statically linked code",
            "No security or redistribution clearance",
        ],
    }
    (output / "qt-remaining-scope.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, row in rows.items():
        print(name, row["version"], row["sha256"], row["license_expression"], flush=True)
        for key in ("gpl_review_paths", "advisory_review_paths", "notice_candidates",
                    "sbom_candidates", "tool_paths"):
            print(key, json.dumps(row[key], ensure_ascii=False), flush=True)
    print("PASS: read-only exact reduced-wheel inventory; release gates remain open")


if __name__ == "__main__":
    main()

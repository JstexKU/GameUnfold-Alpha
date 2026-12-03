"""Reconcile UMU vendored distribution metadata with original zipapp notices."""
import hashlib
import json
import re
import sys
from email.parser import Parser
from pathlib import Path, PurePosixPath

EXPECTED = {"umu-launcher": "1.4.4", "python-xlib": "0.33", "six": "1.17.0",
            "truststore": "0.10.4", "urllib3": "2.7.0"}


def main():
    root, output = map(Path, sys.argv[1:])
    report = json.loads((root / "umu-zipapp-review.json").read_text())
    assert len(report["members"]) == 155
    assert len(report["notices"]) == 5
    results = {}
    for path, digest in report["notices"].items():
        rel = PurePosixPath(path)
        assert not rel.is_absolute() and ".." not in rel.parts
        raw = (root / "original-notices" / str(rel)).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest
    for path, raw in sorted(report["metadata"].items()):
        msg = Parser().parsestr(raw)
        name = re.sub(r"[-_.]+", "-", msg["Name"]).lower()
        assert name in EXPECTED and msg["Version"] == EXPECTED[name]
        prefix = path.rsplit("/", 1)[0] + "/"
        notices = [p for p in report["notices"] if p.startswith(prefix)]
        results[name] = {"version": msg["Version"], "license": msg.get("License"),
                         "license_expression": msg.get("License-Expression"),
                         "license_classifiers": [c for c in msg.get_all("Classifier", [])
                                                 if c.startswith("License ::")],
                         "declared_license_files": msg.get_all("License-File", []),
                         "notice_paths": notices,
                         "requires_dist": msg.get_all("Requires-Dist", []),
                         "status": "OPEN_SOURCE_AND_NOTICE_SCOPE"}
        print("Distribution:", name, msg["Version"], "notices:", len(notices),
              "license:", msg.get("License-Expression") or msg.get("License") or "see classifiers")
    assert set(results) == set(EXPECTED)
    output.mkdir(parents=True, exist_ok=True)
    (output / "umu-vendored-license-register.json").write_text(json.dumps({
        "distributions": results, "zipapp_sha256": report["zipapp_sha256"],
        "limits": ["Embedded metadata and notices verified against historical zipapp evidence",
                   "Declared licenses are not a legal conclusion; source versions and modifications require verification",
                   "GPL corresponding source and final distribution obligations remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: five UMU distribution metadata records and five original notices reconciled")


if __name__ == "__main__":
    main()

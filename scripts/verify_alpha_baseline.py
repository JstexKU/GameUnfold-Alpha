"""Verify the frozen alpha baseline; never authorize publication."""
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

from finalize_arch_artifact import verify

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def api(endpoint):
    repo = os.environ["GITHUB_REPOSITORY"]
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{repo}/{endpoint}"], timeout=60,
    ))


def main(work):
    record = json.loads((ROOT / "docs/release-evidence/alpha-baseline.json").read_text())
    baseline = record["baseline"]
    require(record["publication"] == "BLOCKED" and record["feature_freeze"] is True,
            "Expected frozen, blocked alpha preparation")
    require(all(value == "OPEN" for value in record["gates"].values()), "Unexpected gate approval")
    for name in ("linux", "arch"):
        run = api(f"actions/runs/{baseline[name + '_run']}")
        require(run["head_sha"] == baseline["revision"] and run["conclusion"] == "success"
                and run["status"] == "completed", f"Unexpected {name} baseline")
        if name == "arch":
            require(run["run_attempt"] == baseline["arch_attempt"], "Arch attempt mismatch")
    artifact_id = baseline["artifact_id"]
    artifact = api(f"actions/artifacts/{artifact_id}")
    require(not artifact["expired"] and artifact["workflow_run"]["id"] == baseline["arch_run"],
            "Artifact does not belong to accepted Arch run")
    require(artifact["digest"] == "sha256:" + baseline["artifact_sha256"], "API digest mismatch")
    require(0 < artifact["size_in_bytes"] <= 100 * 1024**2, "Unexpected artifact size")
    archive = work / "baseline.zip"
    with archive.open("xb") as handle:
        subprocess.run(["gh", "api",
                        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts/{artifact_id}/zip"],
                       stdout=handle, timeout=180, check=True)
    with archive.open("rb") as handle:
        require(hashlib.file_digest(handle, "sha256").hexdigest() == baseline["artifact_sha256"],
                "Artifact bytes mismatch")
    destination = work / "artifact"
    destination.mkdir()
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        require(len(entries) <= 20 and sum(item.file_size for item in entries) <= 100 * 1024**2,
                "Unexpected archive inventory")
        for item in entries:
            require(item.filename == Path(item.filename).name and not item.is_dir()
                    and item.filename not in {"", ".", ".."}, "Unexpected archive path")
            with (destination / item.filename).open("xb") as handle:
                handle.write(source.read(item))
    verify(destination, baseline["version"], baseline["revision"])
    print("PASS: frozen baseline CI and private Arch artifact verified; publication BLOCKED")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

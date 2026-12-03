"""Generate a review queue from verified native evidence, not license grants."""
import csv
import json
import sys
from pathlib import Path


def main():
    source, output = map(Path, sys.argv[1:])
    data = json.loads(source.read_text())
    assert len(data["elf_sha256_index"]) == 399
    assert len(data["external_name_index"]) == 80
    assert sum(len(x["elf"]) for x in data["formats"].values()) == 1099
    assert len(data["arch_offline"]["snapshot_packages"]) == 322
    output.mkdir(parents=True, exist_ok=True)
    with (output / "native-license-review.tsv").open("w", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["sha256", "format", "path", "component_identity", "license", "source", "status"])
        for digest, occurrences in sorted(data["elf_sha256_index"].items()):
            for entry in occurrences:
                writer.writerow([digest, entry["format"], entry["path"], "UNVERIFIED", "UNVERIFIED", "UNVERIFIED", "OPEN"])
    with (output / "offline-license-review.tsv").open("w", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["name", "version", "sha256", "declared_license_labels", "notice_paths", "upstream_url", "status"])
        for item in data["arch_offline"]["snapshot_packages"]:
            writer.writerow([item["name"], item["version"], item["sha256"],
                             "; ".join(item["declared_licenses"]), "; ".join(item["notice_path_candidates"]),
                             "; ".join(item["upstream_url"]), "OPEN"])
    obligations = {
        "owner": {"status": "OWNER_DECISION", "required": ["project license", "asset and contributor rights"]},
        "qt": {"status": "OPEN", "required": ["exact wheel notice texts", "module and third-party license scope", "corresponding source and applicable replacement terms"]},
        "appimage": {"status": "OPEN", "required": ["embedded runtime provenance", "distro library owners and source versions", "CPython notices"]},
        "flatpak": {"status": "OPEN", "required": ["UMU 1.4.4 source and zipapp dependencies", "MIT Kerberos exact notices", "wheel notices"]},
        "offline": {"status": "OPEN", "required": ["common license text mapping", "exact package source and patches", "redistribution review"]},
        "external": {"status": "OPEN", "required": ["separate acquisition terms and version evidence"]},
    }
    result = {"release_status": "NO-GO", "obligations": obligations,
              "notice_candidates": {k: v["notice_candidates"] for k, v in data["formats"].items()},
              "offline_without_local_notice": data["arch_offline"]["without_local_notice"],
              "umu_zipapp": data["formats"]["flatpak"]["umu_zipapp"],
              "limits": ["Review queue only; not license texts, legal conclusions or source offers",
                         "Identical binary hashes do not establish component identity or licensing"]}
    (output / "license-obligations.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: license review queues: 1099 ELF occurrences, 399 distinct digests, 322 snapshot packages")


if __name__ == "__main__":
    main()

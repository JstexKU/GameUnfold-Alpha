"""Review pinned UMU zipapp without executing its contents."""
import hashlib
import json
import re
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath


def main():
    source, inventory, output = map(Path, sys.argv[1:])
    expected = json.loads(inventory.read_text())["umu_zipapp"]
    with source.open("rb") as handle:
        assert hashlib.file_digest(handle, "sha256").hexdigest() == "eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851"
    with tarfile.open(source) as archive:
        member = archive.getmember("umu/umu-run")
        assert member.isfile() and member.size < 10 * 1024 * 1024
        handle = archive.extractfile(member)
        assert handle is not None
        with handle:
            raw = handle.read()
    assert hashlib.sha256(raw).hexdigest() == expected["sha256"]
    output.mkdir(parents=True, exist_ok=True)
    target = output / "umu-run"
    target.write_bytes(raw)
    members = {}
    notices = {}
    metadata = {}
    with zipfile.ZipFile(target) as archive:
        assert sorted(archive.namelist()) == expected["members"]
        for entry in archive.infolist():
            rel = PurePosixPath(entry.filename)
            assert not rel.is_absolute() and ".." not in rel.parts
            if entry.is_dir():
                continue
            assert entry.file_size < 16 * 1024 * 1024
            data = archive.read(entry)
            digest = hashlib.sha256(data).hexdigest()
            members[entry.filename] = digest
            if re.match(r"(?i)^(license|copying|notice|copyright)", rel.name):
                dest = output / "original-notices" / str(rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                notices[entry.filename] = digest
            if rel.name == "METADATA" and ".dist-info/" in entry.filename:
                metadata[entry.filename] = data.decode("utf-8", errors="replace").split("\n\n", 1)[0]
    target.unlink()
    (output / "umu-zipapp-review.json").write_text(json.dumps({
        "version": "1.4.4", "source_commit": "cf3d1b107147480c447ffbfb3f789dc74335074c",
        "zipapp_sha256": expected["sha256"], "members": members, "notices": notices,
        "metadata": metadata, "top_level": sorted({p.split("/")[0] for p in members}),
        "limits": ["Exact zipapp match to historical Flatpak inventory; no reproducible source-build proof",
                   "Vendored dependencies and GPL corresponding source obligations remain OPEN"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: exact UMU zipapp match to historical Flatpak")
    print("Members:", len(members), "Notice candidates:", len(notices), "Metadata records:", len(metadata))
    print("Top-level entries:", sorted({p.split("/")[0] for p in members}))


if __name__ == "__main__":
    main()

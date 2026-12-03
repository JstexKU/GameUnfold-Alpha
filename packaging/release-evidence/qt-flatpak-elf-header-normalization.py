"""Compare historical ELF evidence without loading or modifying the binaries."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path, PurePosixPath


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def inspect(path):
    import struct

    data = path.read_bytes()
    assert data[:6] == b"\x7fELF\x02\x01", path
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    _, etype, machine, version, entry, phoff, shoff, flags, ehsize, phsize, phnum, shsize, shnum, shstr = header
    assert phsize == 56 and shsize == 64 and 0 < phnum < 65535
    assert 0 < shnum < 65535 and shstr < shnum
    assert phoff + phsize * phnum <= len(data)
    assert shoff + shsize * shnum <= len(data)
    segments = []
    for i in range(phnum):
        kind, perm, offset, vaddr, paddr, filesz, memsz, align = struct.unpack_from(
            "<IIQQQQQQ", data, phoff + i * phsize)
        assert offset + filesz <= len(data)
        segments.append({"type": kind, "flags": perm, "offset": offset,
                         "vaddr": vaddr, "paddr": paddr, "filesz": filesz,
                         "memsz": memsz, "align": align,
                         "sha256": hashlib.sha256(data[offset:offset + filesz]).hexdigest()})
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shsize)
                for i in range(shnum)]
    names_offset, names_size = sections[shstr][4:6]
    assert names_offset + names_size <= len(data)
    names = data[names_offset:names_offset + names_size]
    records = {}
    for section in sections[1:]:
        name_offset, kind, sflags, addr, offset, size, link, info, align, entsize = section
        end = names.find(b"\0", name_offset)
        assert 0 <= name_offset < end < len(names)
        name = names[name_offset:end].decode("ascii")
        assert name not in records
        if kind != 8:
            assert offset + size <= len(data)
        records[name] = {"type": kind, "flags": sflags, "addr": addr,
                         "offset": offset, "size": size, "link": link,
                         "info": info, "align": align, "entsize": entsize,
                         "sha256": None if kind == 8 else hashlib.sha256(data[offset:offset + size]).hexdigest()}
    return {"header": {"type": etype, "machine": machine, "version": version,
                       "entry": entry, "flags": flags, "ehsize": ehsize,
                       "phoff": phoff, "phnum": phnum, "shoff": shoff,
                       "shnum": shnum, "shstr": shstr},
            "segments": segments, "sections": records, "size": len(data)}


def differences(before, after):
    left, right = before["sections"], after["sections"]
    names = left.keys() | right.keys()
    changed = sorted(name for name in names if left.get(name) != right.get(name))
    allocated = sorted(name for name in changed
                       if (left.get(name, {}).get("flags", 0) | right.get(name, {}).get("flags", 0)) & 2)
    nobits = sorted(name for name in changed
                    if 8 in (left.get(name, {}).get("type"), right.get(name, {}).get("type")))
    return {"section_record_differences": changed,
            "allocated_record_differences": allocated,
            "nobits_record_differences": nobits,
            "same_program_headers": [{k: v for k, v in s.items() if k != "sha256"} for s in before["segments"]]
            == [{k: v for k, v in s.items() if k != "sha256"} for s in after["segments"]],
            "same_load_segment_bytes": [s for s in before["segments"] if s["type"] == 1]
            == [s for s in after["segments"] if s["type"] == 1],
            "header_differences": sorted(k for k in before["header"]
                                         if before["header"][k] != after["header"][k])}


def normalized_segments(original, target, before, after):
    # ELF64 little-endian e_shoff, e_shnum, e_shstrndx only.
    allowed = set(range(40, 48)) | set(range(60, 64))
    left, right = original.read_bytes(), target.read_bytes()
    assert left[:6] == right[:6] == b"\x7fELF\x02\x01"
    assert differences(before, after)["same_program_headers"]
    header_offsets = [i for i in range(64) if left[i] != right[i]]
    assert set(header_offsets) <= allowed, header_offsets
    records = []
    for index, segment in enumerate(before["segments"]):
        offset, size = segment["offset"], segment["filesz"]
        a = left[offset:offset + size]
        b = right[offset:offset + size]
        assert len(a) == len(b) == size
        normalized = bytearray(a)
        for absolute in allowed:
            if offset <= absolute < offset + size:
                normalized[absolute - offset] = b[absolute - offset]
        same = normalized == b
        records.append({"index": index, "type": segment["type"],
                        "raw_equal": a == b, "normalized_equal": same,
                        "unexpected_difference_count": sum(x != y for x, y in zip(normalized, b, strict=True))
                        if not same else 0})
    return {"changed_header_offsets": header_offsets, "segments": records,
            "all_load_segments_match_after_normalization":
            all(r["normalized_equal"] for r in records if r["type"] == 1),
            "all_program_segments_match_after_normalization":
            all(r["normalized_equal"] for r in records)}


def main():
    root, cache = map(Path, sys.argv[1:])
    index = json.loads((root / "index/qt-wheel-full-index.json").read_text())
    lock = json.loads((root / "lock/flatpak-wheel-review.json").read_text())["wheel_lock"]
    rows = [row for row in index["rows"] if row["binary_identity"] != "EXACT_WHEEL_BYTES"]
    expected = {"libicudata.so.73", "libicui18n.so.73", "libicuuc.so.73",
                "libPySidePlugin.so", "QtQmlFeatures.abi3.so"}
    assert len(rows) == 5
    assert {PurePosixPath(row["path"]).name for row in rows} == expected
    reports = []
    verified = set()
    for i, row in enumerate(rows):
        assert row["format"] == "flatpak" and len(row["basename_candidates"]) == 1
        candidate = row["basename_candidates"][0]
        entry = lock[candidate["wheel"]]
        filename = entry["filename"]
        assert Path(filename).name == filename
        sha = index["wheel_archive_sha256"][candidate["wheel"]]
        assert sha == entry["digests"]["sha256"]
        archive = cache / f"{sha}-{filename}"
        if archive not in verified:
            assert digest(archive) == sha
            verified.add(archive)
        original = root / f"original-{i}.elf"
        with zipfile.ZipFile(archive) as wheel:
            original.write_bytes(wheel.read(candidate["path"]))
        assert digest(original) == candidate["sha256"]
        checkout = (root / "checkout/files").resolve()
        target = (checkout / row["path"]).resolve()
        assert target.is_relative_to(checkout)
        assert digest(target) == row["sha256"]
        before, after = inspect(original), inspect(target)
        comparison = differences(before, after)
        normalization = normalized_segments(original, target, before, after)
        print("NORMALIZATION", row["path"], json.dumps(normalization, sort_keys=True))
        print(row["path"], json.dumps(comparison, sort_keys=True))
        reports.append({"path": row["path"], "original_sha256": candidate["sha256"],
                        "flatpak_sha256": row["sha256"], "original": before,
                        "flatpak": after, "comparison": comparison, "normalization": normalization, "status": "OPEN"})
    output = root / "reports"
    output.mkdir()
    (output / "qt-flatpak-elf-header-normalization.json").write_text(json.dumps({
        "rows": reports, "release_status": "NO-GO",
        "limits": ["ELF record and segment comparison does not establish semantic or source equivalence",
                   "No source correspondence or security clearance inferred",
                   "All five discrepancies remain open pending review"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: collected five ELF header normalization comparisons")


if __name__ == "__main__":
    main()

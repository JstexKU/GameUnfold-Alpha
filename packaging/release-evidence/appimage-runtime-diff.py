"""Compare exact upstream and embedded AppImage ELF bytes without execution."""
import hashlib
import json
import struct
import sys
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    upstream, package, output = map(Path, sys.argv[1:])
    original = upstream.read_bytes()
    data = package.read_bytes()
    assert digest(original) == "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
    assert data[:6] == b"\x7fELF\x02\x01" and data[8:11] == b"AI\x02"
    shoff = struct.unpack_from("<Q", data, 40)[0]
    shentsize, shnum = struct.unpack_from("<HH", data, 58)
    offset = shoff + shentsize * shnum
    assert offset == 944632 and data[offset:offset+4] == b"hsqs"
    embedded = data[:offset]
    spans = []
    for index, (a, b) in enumerate(zip(original, embedded, strict=False)):
        if a == b:
            continue
        if spans and spans[-1][1] == index:
            spans[-1][1] += 1
        else:
            spans.append([index, index + 1])
    def sections(raw):
        assert raw[:6] == b"\x7fELF\x02\x01"
        table = struct.unpack_from("<Q", raw, 40)[0]
        size, count, string_index = struct.unpack_from("<HHH", raw, 58)
        assert size == 64 and table + size * count <= len(raw) and string_index < count
        rows = [struct.unpack_from("<IIQQQQIIQQ", raw, table + i * size) for i in range(count)]
        strings = rows[string_index]
        names = raw[strings[4]:strings[4]+strings[5]]
        return [{"name": names[r[0]:].split(b"\0", 1)[0].decode("ascii", errors="replace"),
                 "offset": r[4], "size": r[5], "flags": r[2], "type": r[1]} for r in rows]
    original_sections = sections(original)
    embedded_sections = sections(embedded)
    differences = [{"start": a, "end_exclusive": b,
                    "sections": [s["name"] for s in embedded_sections
                                 if s["type"] != 8 and s["offset"] < b and a < s["offset"] + s["size"]]}
                   for a, b in spans]
    result = {"upstream_sha256": digest(original), "embedded_sha256": digest(embedded),
              "upstream_bytes": len(original), "embedded_bytes": len(embedded),
              "different_overlapping_bytes": sum(b-a for a,b in spans),
              "size_delta": len(embedded)-len(original),
              "difference_ranges": differences, "upstream_sections": original_sections,
              "embedded_sections": embedded_sections,
              "status": "OPEN_PROVENANCE_REVIEW",
              "limits": ["Byte comparison alone does not establish authorized build transformation",
                         "No runtime execution, source correspondence or license clearance"]}
    output.mkdir(parents=True, exist_ok=True)
    (output / "runtime-diff.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PASS: pinned runtime and verified AppImage compared")
    print("Runtime sizes:", len(original), len(embedded))
    print("Different overlapping bytes:", result["different_overlapping_bytes"])
    print("Difference ranges:", len(spans))
    print("OPEN: classify transformation against exact appimagetool source")


if __name__ == "__main__":
    main()

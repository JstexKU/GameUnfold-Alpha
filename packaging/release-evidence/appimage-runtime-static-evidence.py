"""Identify static dependency evidence in the exact upstream Runtime debug companion."""
import hashlib
import json
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path

PINS = {
    "runtime-x86_64": "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
    "runtime-x86_64.debug": "1f3c4a8439e344d74b61bfd0610b89e8499453791bbc3c5b4ae38c181fe54942",
}
FAMILIES = {
    "musl": r"(?i)(musl|/src/(?:malloc|stdio|thread|ldso|internal)/)",
    "zstd": r"(?i)(zstd|zstandard|huf_decompress|fse_decompress)",
    "zlib": r"(?i)(zlib|inflate|deflate|crc32|adler32)",
    "mimalloc": r"(?i)(mimalloc|\b_mi_|\bmi_(?:malloc|free|heap|page|segment|arena))",
}


def section(raw, name):
    assert raw[:6] == b"\x7fELF\x02\x01"
    table = struct.unpack_from("<Q", raw, 40)[0]
    size, count, string_index = struct.unpack_from("<HHH", raw, 58)
    assert size == 64 and table + size * count <= len(raw) and string_index < count
    rows = [struct.unpack_from("<IIQQQQIIQQ", raw, table + i * size) for i in range(count)]
    strings = rows[string_index]
    names = raw[strings[4]:strings[4]+strings[5]]
    matches = [r for r in rows if names[r[0]:].split(b"\0", 1)[0] == name]
    row, = matches
    assert row[4] + row[5] <= len(raw)
    return raw[row[4]:row[4]+row[5]]


def run(*args):
    return subprocess.check_output(args, text=True, errors="replace")


def main():
    inputs, output = map(Path, sys.argv[1:])
    for name, expected in PINS.items():
        assert hashlib.sha256((inputs / name).read_bytes()).hexdigest() == expected
    runtime = inputs / "runtime-x86_64"
    debug = inputs / "runtime-x86_64.debug"
    link = section(runtime.read_bytes(), b".gnu_debuglink")
    filename = link.split(b"\0", 1)[0]
    offset = (len(filename) + 1 + 3) & ~3
    assert filename == b"runtime-x86_64.debug"
    assert offset + 4 == len(link)
    expected_crc = struct.unpack_from("<I", link, offset)[0]
    assert zlib.crc32(debug.read_bytes()) == expected_crc
    output.mkdir(parents=True, exist_ok=True)
    evidence = {}
    info = run("readelf", "--debug-dump=info", "-W", str(debug))
    rawline = run("readelf", "--debug-dump=rawline", "-W", str(debug))
    symbols = run("nm", "--defined-only", str(debug))
    for family, pattern in FAMILIES.items():
        paths = sorted({line.strip() for line in (info + "\n" + rawline).splitlines()
                        if re.search(pattern, line) and ("DW_AT_name" in line or "DW_AT_comp_dir" in line
                                                        or "/" in line)})
        matches = sorted({line.strip() for line in symbols.splitlines() if re.search(pattern, line)})
        evidence[family] = {"debug_path_candidates": paths, "symbol_candidates": matches,
                            "exact_package_revision": "OPEN", "license_obligations": "OPEN"}
        print("Evidence:", family, "debug/path candidates", len(paths), "symbols", len(matches))
    (output / "runtime-static-dependencies.json").write_text(json.dumps({
        "pins": PINS, "debuglink_crc32": f"{expected_crc:08x}", "families": evidence,
        "upstream_build": "https://github.com/AppImage/type2-runtime/actions/runs/20037536435",
        "limits": ["Original build job log unavailable via API; Alpine 3.21 is not a package version lock",
                   "DWARF paths and symbols are evidence candidates, not an exact source/package identity",
                   "No runtime execution, no release authorization"],
    }, indent=2, sort_keys=True) + "\n")
    print("PASS: verified release assets and matching GNU debuglink CRC")


if __name__ == "__main__":
    main()

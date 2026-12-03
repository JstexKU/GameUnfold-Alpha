"""Offline regression tests for official PyPI wheel metadata parsing."""
import runpy
from pathlib import Path

module = runpy.run_path(str(Path(__file__).with_name("qt-wheel-availability.py")))
parse = module["parse"]


def main():
    name = "pyside6_essentials-6.12.1-cp39-abi3-manylinux_2_34_x86_64.whl"
    row = {"filename": name, "url": "https://files.pythonhosted.org/packages/" + name,
           "digests": {"sha256": "a" * 64}, "yanked": False}
    candidates, versions = parse("PySide6-Essentials", [row])
    assert candidates["6.12.1"][0]["sha256"] == "a" * 64
    assert versions == {"6.12.1"}
    simple = {**row, "hashes": row["digests"]}
    del simple["digests"]
    assert parse("PySide6-Essentials", [simple])[0] == candidates
    assert not parse("PySide6-Essentials", [{**row, "yanked": True}])[0]
    assert not parse("PySide6-Essentials", [{**row, "filename": name.replace("6.12.1", "6.12.0")}])[0]
    assert not parse("PySide6-Essentials", [{**row, "filename": name.replace("x86_64", "aarch64")}])[0]
    try:
        parse("PySide6-Essentials", [{**row, "digests": {"sha256": "invalid"}}])
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid hash accepted")
    print("PASS: six offline wheel parser regression scenarios")


if __name__ == "__main__":
    main()

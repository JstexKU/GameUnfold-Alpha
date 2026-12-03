"""Exercise installed application and distro-native torrent without external peers."""
import os
import socket
import sys
import tempfile
from pathlib import Path

site = Path("/opt/gameunfold/python")
sys.path.insert(0, str(site))

from gameunfold.downloads import engine

assert os.geteuid() != 0
assert {name for _, name in socket.if_nameindex()} == {"lo"}
assert Path(engine.__file__).resolve().is_relative_to(site)
lt = engine.binding()
origin = Path(lt.__file__).resolve()
assert origin.is_relative_to(Path("/usr"))
assert not origin.is_relative_to(site)
print(f"Installed application: {engine.__file__}; distro libtorrent: {origin}", flush=True)
print(f"Python: {sys.version}; libtorrent: {getattr(lt, '__version__', None) or lt.version}", flush=True)

# Invoke the exact existing native acceptance scenarios against the installed
# package rather than importing application code from a source checkout.
# Pytest is a distro-provided test tool, not an app dependency.
import pytest


class RequireAllNative:
    def __init__(self):
        self.passed = 0
        self.skipped = 0

    def pytest_runtest_logreport(self, report):
        if report.when == "call" and report.passed:
            self.passed += 1
        if report.skipped:
            self.skipped += 1


test = Path("/probes/test_torrent_downloads.py")
assert test.is_file()
with tempfile.TemporaryDirectory(prefix="gu-native-tests-") as folder:
    results = RequireAllNative()
    code = pytest.main(
        [str(test), "-k", "test_native_", "-v", "-rs", "--basetemp", folder + "/work"],
        plugins=[results],
    )
    assert code == 0 and results.passed == 8 and results.skipped == 0, (code, results.passed, results.skipped)
print("PASS: installed distro-native libtorrent, 8 real native scenarios", flush=True)

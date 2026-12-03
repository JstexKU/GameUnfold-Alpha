import json
import runpy
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "packaging/release-evidence/alpha-replacement-security.py"


def test_refresh_writes_raw_and_summary_evidence(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parents[2] / "scripts"))
    refresh = runpy.run_path(str(SCRIPT))["main"]
    context = refresh.__globals__
    pin = context["read"]("alpha-replacement-candidate.json")
    old = context["read"]("alpha-candidate.json")
    exact = pin["exact_review"]
    fixtures = {
        "review": {"replacement-review.json": json.dumps({**exact, "revision": pin["revision"]})},
        "python": {"source-revision.txt": old["revision"], "ci-installed.txt": "pyside6==6.12.1\n"},
        "scope": {"runtime-scope.json": json.dumps({
            "revision": old["revision"], "observed_packages": {},
        })},
    }

    def fetch_fixture(work, label, _pin, _run):
        folder = work / label
        folder.mkdir()
        for name, content in fixtures[label].items():
            (folder / name).write_text(content)
        return folder

    def fake_osv(url, destination, request):
        queries = json.loads(request.read_text())["queries"]
        result = {"results": [{} for _ in queries]}
        destination.write_text(json.dumps(result))
        return result

    monkeypatch.setitem(context, "fetch", fetch_fixture)
    monkeypatch.setitem(context, "digest", lambda _: exact["source_sha256"])
    monkeypatch.setitem(context, "api", lambda _: {
        "head_sha": exact["revision"], "conclusion": "success", "status": "completed",
    })
    current = context["read"]("alpha-codex-candidate.json")
    monkeypatch.setitem(context, "current_candidate", lambda *_: (current, {}, {}))
    monkeypatch.setitem(context, "tracker", lambda *_, **_kwargs: [])
    monkeypatch.setitem(context["SCOPE"], "database", lambda _: {})
    monkeypatch.setattr(sys.modules["importlib.metadata"], "version", lambda _: "2.8.0")
    monkeypatch.setitem(context["HELPERS"]["osv_review"].__globals__, "fetch", fake_osv)

    refresh(tmp_path)

    reports = tmp_path / "reports"
    assert (reports / "osv-request-0.json").is_file()
    assert (reports / "osv-response-0.json").is_file()
    summary = json.loads((reports / "security-refresh.json").read_text())
    assert summary["publication"] == "BLOCKED"
    assert summary["revision"] == current["revision"]
    assert summary["package_sha256"] == current["package_sha256"]
    assert summary["historical_native_scope_revision"] == old["revision"]
    assert {(row["name"], row["version"]) for row in summary["python_osv"]} == {
        ("pyside6", "6.12.1"), ("urllib3", "2.8.0"),
    }


def test_tracker_uses_exact_package_name_with_numeric_suffix(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parents[2] / "scripts"))
    from review_alpha_candidate import tracker

    def fake_curl(args, **kwargs):
        Path(args[args.index("--output") + 1]).write_text(json.dumps([
            {"name": "example", "packages": ["openssl"], "fixed": "3.1.4-1", "issues": []},
        ]))

    def compare(command, version, fixed):
        assert (command, version, fixed) == ("vercmp", "4.1.0-1", "3.1.4-1")
        return b"1"

    monkeypatch.setattr("review_alpha_candidate.subprocess.run", fake_curl)
    monkeypatch.setattr("review_alpha_candidate.command", compare)
    rows = tracker(tmp_path, {"depend": ["openssl"]}, {
        "installed": ["openssl-4.1.0-1-x86_64", "openssl-1.1-1.1.1.w-4-x86_64"],
    })

    assert rows[0]["build_version"] == "4.1.0-1"
    assert rows[0]["advisories"][0]["status"] == "AT_OR_ABOVE_TRACKER_FIXED"


def test_current_candidate_rejects_wrong_run(tmp_path, monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SCRIPT.parents[2] / "scripts"))
    check = runpy.run_path(str(SCRIPT))["current_candidate"]
    context = check.__globals__
    previous = context["read"]("alpha-replacement-candidate.json")
    monkeypatch.setitem(context, "api", lambda _: {
        "head_sha": previous["revision"], "status": "completed", "conclusion": "success",
    })
    with pytest.raises((RuntimeError, ValueError, SystemExit), match="Current candidate CI mismatch"):
        check(tmp_path, previous)


def test_tracker_reuses_existing_feed(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parents[2] / "scripts"))
    from review_alpha_candidate import tracker

    feed = tmp_path / "arch-security-feed.json"
    feed.write_text(json.dumps([{"name": "example", "packages": ["other"]}]))

    def unexpected_download(*args, **kwargs):
        raise AssertionError("existing feed must not be downloaded again")

    monkeypatch.setattr("review_alpha_candidate.subprocess.run", unexpected_download)
    rows = tracker(tmp_path, {"depend": ["openssl"]}, {"installed": []}, feed=feed)
    assert rows[0]["status"] == "NO_NAME_MATCH_RETURNED"


def test_final_candidate_must_follow_verified_codex_candidate(tmp_path, monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SCRIPT.parents[2] / "scripts"))
    check = runpy.run_path(str(SCRIPT))["current_candidate"]
    context = check.__globals__
    historical = context["read"]("alpha-replacement-candidate.json")
    codex = context["read"]("alpha-codex-candidate.json")
    final = {**codex, "previous_revision": historical["revision"], "revision": "1" * 40, "run": 5}
    pins = {"alpha-codex-candidate.json": codex, "alpha-final-candidate.json": final}
    monkeypatch.setitem(context, "read", pins.__getitem__)

    def record_run(endpoint):
        assert endpoint == f"actions/runs/{final['run']}"
        raise LookupError("selected final run")

    monkeypatch.setitem(context, "api", record_run)
    with pytest.raises(ValueError, match="Final candidate lineage mismatch"):
        check(tmp_path, historical)

    final["previous_revision"] = codex["revision"]
    with pytest.raises(LookupError, match="selected final run"):
        check(tmp_path, historical)


def test_exact_inspection_matches_notice_to_source(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from hashlib import sha256
    from io import BytesIO
    from tarfile import TarInfo
    from tarfile import open as tar_open

    import pytest

    monkeypatch.syspath_prepend(str(SCRIPT.parents[2] / "scripts"))
    import review_alpha_candidate as review

    abi = "usr/lib/python3.14/site-packages/"
    dist = abi + "gameunfold-0.1.0a1.dist-info/"
    icon = "src/gameunfold/assets/gameunfold.svg"
    metadata = b"pkgname = gameunfold\npkgver = 0.1.0a1-1\n"
    pkg = {
        abi + icon.removeprefix("src/"): b"svg",
        dist + "licenses/LICENSE": b"license",
        dist + "licenses/NOTICE": b"upstream notice",
        "usr/share/licenses/gameunfold/LICENSE": b"license",
        "usr/share/applications/gameunfold.desktop": b"desktop",
        "usr/share/icons/hicolor/scalable/apps/gameunfold.svg": b"svg",
        "usr/bin/gameunfold": b"entrypoint",
        ".MTREE": b"mtree",
        ".PKGINFO": metadata + b"arch = x86_64\nlicense = GPL-3.0-only\ndepend = python\n",
    }
    for generated in ("METADATA", "RECORD", "WHEEL", "entry_points.txt", "top_level.txt"):
        pkg[dist + generated] = b"generated"

    def git_stub(command, *args):
        if command == "ls-tree":
            return ({"src/gameunfold": icon, "NOTICE": "NOTICE"}[args[-1]] + "\n").encode()
        if command == "archive":
            return b"source"
        return {"LICENSE":b"license", "NOTICE":b"upstream notice", icon:b"svg",
                "packaging/linux/gameunfold.desktop":b"desktop",
                "packaging/arch/PKGBUILD.in":b"recipe"}[args[0].split(":")[1]]

    monkeypatch.setattr(review, "git", git_stub)
    srcinfo = tmp_path / "SRCINFO"
    srcinfo.write_text(f"depends = python\nsha256sums = {sha256(b'source').hexdigest()}\n")
    pkg[".BUILDINFO"] = metadata + f"pkgbuild_sha256sum = {sha256(b'recipe').hexdigest()}\n".encode()
    package = tmp_path / "package.tar"
    @contextmanager
    def open_package(path, _mode):
        with tar_open(path, "r|") as archive:
            yield archive

    monkeypatch.setattr(review.tarfile, "open", open_package)

    def write_package():
        with tar_open(package, "w") as archive:
            for name, data in pkg.items():
                info = TarInfo(name)
                info.size = len(data)
                archive.addfile(info, BytesIO(data))

    write_package()
    files, *_ = review.inspect(package, "revision", "0.1.0a1", srcinfo)
    assert files[dist + "licenses/NOTICE"]["role"] == "exact-source"
    pkg[dist + "licenses/NOTICE"] = b"replacement notice"
    write_package()
    with pytest.raises(ValueError, match="Source mismatch.*NOTICE"):
        review.inspect(package, "revision", "0.1.0a1", srcinfo)

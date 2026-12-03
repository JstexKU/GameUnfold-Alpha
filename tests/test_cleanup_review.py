import os
from types import SimpleNamespace

from gameunfold.runners.proton import Proton
from gameunfold.storage.cleanup_review import review
from gameunfold.storage.paths import Paths


def test_review_protects_default_referenced_and_external_runners(tmp_path):
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    root = paths.data / "runners/proton"
    runners = []
    for name in ("default", "referenced", "free"):
        path = root / name
        path.mkdir(parents=True)
        runners.append(Proton(name, path, "managed"))
    runners.append(Proton("external", tmp_path / "external", "system"))

    def references(path, *_args):
        return ["Game (snapshot)"] if path.name == "referenced" else []

    result = review(paths, root, runners, (), (), paths.state / "downloads",
                    str(root / "default"), references=references)
    assert {row.path.name: row.status for row in result.rows} == {
        "default": "protected", "referenced": "protected", "free": "candidate",
    }
    assert all(runner.path.is_dir() for runner in runners[:3])


def test_incomplete_library_blocks_runner_candidate(tmp_path):
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    root = paths.data / "runners/proton"
    path = root / "GE"
    path.mkdir(parents=True)
    result = review(paths, root, (Proton("GE", path, "managed"),), (), (),
                    paths.state / "downloads", "", library_complete=False)
    assert result.limited and result.rows[0].status == "unknown"


def test_old_orphan_cache_and_staging_are_advisory(tmp_path):
    paths = Paths(*(tmp_path / name for name in ("config", "data", "cache", "state")))
    root = paths.data / "runners/proton"
    stage = root / ".install-abc12345"
    stage.mkdir(parents=True)
    downloads = paths.state / "downloads"
    cache = downloads / "cache"
    cache.mkdir(parents=True)
    orphan = cache / ("a" * 32 + ".resume")
    known = cache / ("b" * 32 + ".json")
    foreign = cache / "settings.json"
    alias = cache / ("c" * 32 + ".json")
    recent = cache / ("d" * 32 + ".resume")
    for path in (orphan, known, foreign, recent):
        path.write_bytes(b"data")
    alias.symlink_to(orphan)
    for path in (orphan, known, foreign, stage):
        os.utime(path, (1, 1))
    now = 10 * 86400
    os.utime(recent, (now, now))
    records = (SimpleNamespace(key="b" * 32),)
    result = review(paths, root, (), (), records, downloads, "", now=now)
    assert {row.path: row.status for row in result.rows} == {
        orphan: "candidate", stage: "review_only",
    }
    blocked = review(paths, root, (), (), records, downloads, "", now=now, downloads_complete=False)
    assert blocked.limited
    assert [row.path for row in blocked.rows] == [stage]
    assert orphan.read_bytes() == b"data"
    assert stage.is_dir()

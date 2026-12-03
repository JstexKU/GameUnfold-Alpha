from gameunfold.runners.preflight import installation_checks


def test_installation_checks_missing_and_ready(tmp_path, monkeypatch):
    from gameunfold.graphics.simulation import NVIDIA

    monkeypatch.setattr("gameunfold.runners.preflight.shutil.which", lambda _: None)
    monkeypatch.setattr("gameunfold.runners.preflight.libraries_32", lambda _: ())
    checks = {item.key: item for item in installation_checks(
        tmp_path / "missing", tmp_path, (), "auto",
    )}
    assert all(checks[key].status == "blocked" for key in ("umu", "proton", "gpu"))
    assert checks["vulkan"].status == "warning"
    runner = tmp_path / "runner"
    (runner / "files/bin").mkdir(parents=True)
    (runner / "files/bin/wine").touch()
    (runner / "proton").touch()
    (runner / "proton").chmod(0o700)
    monkeypatch.setattr("gameunfold.runners.preflight.shutil.which", lambda name: "/fake/" + name)
    checks = {item.key: item for item in installation_checks(
        runner, tmp_path, (NVIDIA,), "auto", source_bytes=10**20,
    )}
    assert all(checks[key].status == "ok" for key in ("umu", "proton", "gpu"))
    assert checks["storage"].status == "warning"
    assert checks["dependencies"].status == "warning"


def test_game_readiness_preview(tmp_path, monkeypatch):
    from gameunfold.library.local import Game
    from gameunfold.runners.preflight import game_checks
    from gameunfold.runners.profiles import Profile

    monkeypatch.setattr("gameunfold.runners.preflight.shutil.which", lambda _: None)
    game = Game(1, "Demo", None, None, False, False, "a" * 32, None)
    result = {item.key: item for item in game_checks(
        game, "", tmp_path, (), "system", Profile(),
    )}
    assert result["exe"].status == "blocked"
    assert result["umu"].status == "blocked"
    assert result["proton"].status == "blocked"
    assert result["gpu"].status == "warning"
    assert result["prefix"].status == "warning"
    assert not (tmp_path / game.prefix_key).exists()

import pytest

from gameunfold.runners import runtime


@pytest.fixture
def configured(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(runtime, "is_flatpak", lambda: False)
    return tmp_path


def test_explicit_update_preference_and_rollback(configured):
    assert runtime.update_policy() == "auto"
    assert runtime.launch_options() == {}
    runtime.set_update_policy("disabled")
    assert runtime.policy_path().stat().st_mode & 0o777 == 0o600
    assert runtime.launch_options() == {"UMU_RUNTIME_UPDATE": "0"}
    runtime.set_update_policy("auto")
    assert runtime.launch_options() == {}
    with pytest.raises(ValueError):
        runtime.set_update_policy("offline")


def test_invalid_policy_fails_closed_and_can_be_repaired(configured):
    runtime.set_update_policy("auto")
    runtime.policy_path().write_text("corrupt")
    assert runtime.update_policy() == "invalid"
    with pytest.raises(ValueError, match="Invalid UMU runtime"):
        runtime.launch_options()
    runtime.set_update_policy("disabled")
    assert runtime.update_policy() == "disabled"


def test_inventory_does_not_touch_shared_data(configured):
    root = runtime.runtime_root()
    assert root == configured / "data/umu"
    assert runtime.observed_runtimes() == ()
    assert not root.exists()
    (root / "steamrt3").mkdir(parents=True)
    sentinel = root / "steamrt3" / "owned-by-umu"
    sentinel.write_bytes(b"untouched")
    outside = configured / "outside"
    outside.mkdir()
    (root / "steamrt4").symlink_to(outside, target_is_directory=True)
    (root / "other").mkdir()
    assert runtime.observed_runtimes() == ("steamrt3",)
    runtime.set_update_policy("disabled")
    assert sentinel.read_bytes() == b"untouched"
    assert (root / "steamrt4").is_symlink()
    assert not list(outside.iterdir())


def test_flatpak_keeps_bundled_policy(configured, monkeypatch):
    runtime.set_update_policy("disabled")
    monkeypatch.setattr(runtime, "is_flatpak", lambda: True)
    assert runtime.update_policy() == "bundled"
    assert runtime.launch_options() == {}
    assert runtime.runtime_root() is None
    assert runtime.observed_runtimes() == ()
    with pytest.raises(ValueError, match="Flatpak"):
        runtime.set_update_policy("auto")

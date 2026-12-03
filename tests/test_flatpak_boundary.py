import pytest

from gameunfold.hardware.readiness import FeatureCheck
from gameunfold.runners import steam
from gameunfold.ui import diagnostics


def test_sandbox_diagnostics_explain_scope(monkeypatch):
    monkeypatch.setattr(diagnostics, "is_flatpak", lambda: True)
    checks = (FeatureCheck("umu", "missing"),)
    for ru in (False, True):
        result = diagnostics.format_readiness(checks, ru)
        assert "Flatpak" in result
        assert "AppImage" in result
        assert "Arch/CachyOS" not in result
    assert "Flatpak" in diagnostics.format_readiness((), False)


def test_native_diagnostics_keep_package_hint(monkeypatch):
    monkeypatch.setattr(diagnostics, "is_flatpak", lambda: False)
    assert "Arch/CachyOS" in diagnostics.format_readiness(
        (FeatureCheck("umu", "missing"),), False,
    )


def test_flatpak_steam_dispatch_blocked_before_host_probe(monkeypatch):
    monkeypatch.setattr(steam, "is_flatpak", lambda: True)

    def unexpected(*_args, **_kwargs):
        pytest.fail("Host client must not be probed")

    monkeypatch.setattr(steam, "client_at", unexpected)
    assert steam.clients() == ()
    with pytest.raises(ValueError, match="unavailable inside Flatpak"):
        steam.dispatch(None, None, None, unexpected)

"""Read-only UMU runtime inventory and GameUnfold's update preference.

Runtime installation, repair, integrity checks and locks belong to upstream UMU.
Never modify or recursively traverse its shared data directory.
"""
import tempfile
from pathlib import Path

from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.runners.releases import managed_lock
from gameunfold.storage.paths import Paths, xdg

RUNTIMES = ("steamrt2", "steamrt3", "steamrt4", "steamrt4-arm64")


def policy_path():
    return Paths.discover().config / "umu-runtime-updates"


def update_policy():
    if is_flatpak():
        return "bundled"
    path = policy_path()
    try:
        if path.is_symlink():
            return "invalid"
        if not path.exists():
            return "auto"
        if not path.is_file() or path.stat().st_size > 32:
            return "invalid"
        with path.open(encoding="ascii") as handle:
            value = handle.read(33).strip()
    except (OSError, UnicodeError):
        return "invalid"
    return value if value in ("auto", "disabled") else "invalid"


def set_update_policy(value):
    if is_flatpak():
        raise ValueError("Flatpak uses its bundled runtime policy")
    if value not in ("auto", "disabled"):
        raise ValueError("Invalid UMU runtime update policy")
    path = policy_path()
    with (
        managed_lock(path.parent / "umu-runtime-policy-lock"),
        tempfile.TemporaryDirectory(prefix=".umu-runtime-policy-", dir=path.parent) as folder,
    ):
        staged = Path(folder) / "policy"
        staged.write_text(value + "\n", encoding="ascii")
        staged.chmod(0o600)
        staged.replace(path)


def launch_options():
    policy = update_policy()
    if policy == "invalid":
        raise ValueError("Invalid UMU runtime update policy; review Proton manager")
    # UMU 1.4.4 can still contact its server and install a missing runtime.
    # This is an update preference, not a guarantee of network isolation.
    return {"UMU_RUNTIME_UPDATE": "0"} if policy == "disabled" else {}


def runtime_root():
    if is_flatpak():
        return None
    return xdg("XDG_DATA_HOME", Path.home() / ".local/share") / "umu"


def observed_runtimes():
    """Names and presence of fixed directories only; not a readiness verdict."""
    root = runtime_root()
    if root is None:
        return ()
    result = []
    try:
        if root.is_symlink() or not root.is_dir():
            return ()
        for name in RUNTIMES:
            directory = root / name
            if not directory.is_symlink() and directory.is_dir():
                result.append(name)
    except OSError:
        return ()
    return tuple(result)

"""AppImage-only entrypoint: keep bundle loader paths out of host children."""
import os
import runpy
import sys
from pathlib import Path

KEYS = (
    "LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH", "PYTHONNOUSERSITE",
    "QT_PLUGIN_PATH",
)


# Bundled OpenSSL was compiled for Ubuntu; its default certificate file may
# not exist on Arch or Fedora. Prefer the current host's maintained CA bundle.
# Explicit caller trust configuration remains authoritative.
HOST_CA_FILES = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/cert.pem",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
)


def configure_host_trust():
    if "SSL_CERT_FILE" in os.environ or "SSL_CERT_DIR" in os.environ:
        return
    for name in HOST_CA_FILES:
        path = Path(name)
        try:
            if path.is_file() and path.stat().st_size > 0 and os.access(path, os.R_OK):
                os.environ["SSL_CERT_FILE"] = name
                return
        except OSError:
            continue
    # No unsafe fallback. OpenSSL retains its normal verification behavior.


def main():
    root = Path(sys.argv.pop(1)).resolve()
    # The ELF loader and CPython have already consumed their startup paths.
    # Restore the caller's environment before any application imports or
    # subprocesses. Qt gets an explicit in-process plugin search path.
    for key in KEYS:
        present = os.environ.pop("GU_BOOT_HAS_" + key)
        value = os.environ.pop("GU_BOOT_VALUE_" + key)
        if present == "x":
            os.environ[key] = value
        else:
            os.environ.pop(key, None)

    configure_host_trust()

    from PySide6.QtCore import QCoreApplication

    plugins = root / "usr/lib/python3.12/site-packages/PySide6/Qt/plugins"
    QCoreApplication.setLibraryPaths([str(plugins)])
    if sys.argv[1:] == ["--portable-smoke"]:
        smoke = root / "usr/share/gameunfold/smoke.py"
        sys.argv = [str(smoke), str(root)]
        runpy.run_path(str(smoke), run_name="__main__")
        return 0
    # Development acceptance modes run only fixed, bundled test modules.
    if sys.argv[1:2] in (["--portable-umu-gui"], ["--portable-umu-runtime"]):
        from gameunfold.runners import umu

        assert Path(sys.executable).resolve().is_relative_to(root)
        assert Path(umu.__file__).resolve().is_relative_to(root)
        import shutil

        host_python = shutil.which("python3")
        assert host_python and not Path(host_python).resolve().is_relative_to(root)
        print("AppImage UMU backend:", umu.__file__, flush=True)
        print("Host UMU Python:", host_python, flush=True)
        mode, *args = sys.argv[1:]
        probes = root / "usr/share/gameunfold/acceptance"
        sys.path.insert(0, str(probes))
        if mode == "--portable-umu-gui":
            assert len(args) == 1
            script = probes / "managed_umu_smoke.py"
        else:
            assert len(args) == 3
            script = probes / "managed_umu_runtime.py"
            args.append("--launch-only")
        sys.argv = [str(script), *args]
        runpy.run_path(str(script), run_name="__main__")
        return 0
    sys.argv[0] = "gameunfold"
    from gameunfold.ui.app import main as app_main

    return app_main()


if __name__ == "__main__":
    raise SystemExit(main())

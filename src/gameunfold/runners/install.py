"""Explicit supervised installation, with persistent receipts and fresh prefixes."""
import json
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from gameunfold.downloads.analysis import scan
from gameunfold.runners.diagnose import analyze, analyze_log, combine, save_report
from gameunfold.runners.launch import build_launch, execute
from gameunfold.runners.prefix import Prefix, safe_directory, sync_directory

EXCLUDED_DRIVE_DIRS = {
    "windows", "users", "programdata", "documents and settings", "recovery",
    "$recycle.bin", "system volume information",
}


@dataclass(frozen=True)
class Request:
    root: Path
    relative: str
    runner: Path
    destination: Path
    action: str
    technology: str
    identity: tuple[int, int, int, int]
    companions: tuple[str, ...]


@dataclass(frozen=True)
class Result:
    key: str
    prefix: Path
    receipt: Path
    log: Path
    report: Path
    status: str
    exit_code: int | None
    error: str
    roots: tuple[Path, ...]


def source_path(root, relative):
    root = Path(root).resolve(strict=True)
    path = Path(relative)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError("Invalid installer path")
    current = root
    for part in path.parts:
        current /= part
        if current.is_symlink():
            raise ValueError("Installer path contains a symbolic link")
    info = current.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Installer is not a regular file")
    return current, (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def make_request(root, plan, runner, destination):
    root = Path(root).resolve(strict=True)
    source, identity = source_path(root, plan.path)
    destination = Path(destination).resolve(strict=True)
    if not destination.is_dir():
        raise ValueError("Select an existing storage directory")
    if destination == root or destination.is_relative_to(root):
        raise ValueError("Select storage outside the analyzed source directory")
    if plan.action not in {"proton_exe", "msiexec"}:
        raise ValueError("SFX requires separate review; automatic launch is disabled")
    suffix = ".msi" if plan.action == "msiexec" else ".exe"
    if plan.action == "msiexec" and plan.evidence.confidence != "signature":
        raise ValueError("MSI package signature is not confirmed")
    if source.suffix.casefold() != suffix:
        raise ValueError(f"Restore the original {suffix} extension before installation")
    if plan.missing or plan.empty:
        raise ValueError("Possible missing or empty installer components; review first")
    return Request(root, plan.path, Path(runner).resolve(strict=True), destination,
                   plan.action, plan.evidence.technology, identity, plan.companions)


def verify(request, cancelled):
    source, identity = source_path(request.root, request.relative)
    if identity != request.identity:
        raise ValueError("Installer changed after selection; analyze again")
    report = scan(request.root, cancelled=cancelled)
    if cancelled():
        raise InterruptedError("Installation cancelled")
    if report.limited:
        raise ValueError("Source analysis incomplete; select a smaller folder")
    current = next((p for p in report.plans if p.path == request.relative), None)
    if (
        current is None or current.action != request.action
        or current.evidence.technology != request.technology
        or current.missing or current.empty or current.companions != request.companions
        or (request.action == "msiexec" and current.evidence.confidence != "signature")
    ):
        raise ValueError("Installation plan changed or components are missing; analyze again")
    _, latest = source_path(request.root, request.relative)
    if latest != identity:
        raise ValueError("Installer changed during verification")
    return source


def write_receipt(path, data):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".receipt-", delete=False,
    ) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
        sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


INSTALL_DIRECTORIES = {"program files", "program files (x86)"}


def installed_roots(prefix):
    """Suggest bounded scan roots in the new prefix, excluding Wine OS directories."""
    prefix = Path(prefix)
    candidates = []
    for base in (prefix, prefix / "pfx"):
        if base.is_symlink() or not base.is_dir():
            continue
        drive = base / "drive_c"
        if drive.is_symlink() or not drive.is_dir():
            continue
        for entry in sorted(drive.iterdir(), key=lambda p: (
            p.name.casefold() not in INSTALL_DIRECTORIES, p.name.casefold(), p.name,
        )):
            if entry.name.casefold() in EXCLUDED_DRIVE_DIRS or entry.is_symlink():
                continue
            if entry.is_dir() and entry not in candidates:
                candidates.append(entry)
                if len(candidates) >= 16:
                    return tuple(candidates)
    return tuple(candidates)


def install(request, state, managed, gpus, preference, cancelled, started,
            on_receipt=lambda _: None):
    source = verify(request, cancelled)
    key = uuid4().hex
    manager = Prefix(request.destination, key)
    launch = build_launch(
        source, request.runner, request.destination, gpus, preference,
        persistent_prefix=manager.path, installer_msi=request.action == "msiexec",
    )
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    safe_directory(state)
    job = state / key
    job.mkdir(mode=0o700)
    receipt, log, report = (
        job / name for name in ("receipt.json", "install.log", "diagnosis.json")
    )
    data = {
        "schema": 1, "key": key, "source": str(source), "technology": request.technology,
        "runner": str(request.runner), "prefix_root": str(request.destination),
        "prefix": str(manager.path), "log": str(log), "report": str(report),
        "status": "preparing", "exit_code": None, "error": "", "scan_roots": [],
    }
    write_receipt(receipt, data)
    code = None
    error = ""
    status = "error"
    roots = ()

    def prepare():
        # Run under the same manager lock as ordinary game launches.
        verify(request, cancelled)
        manager.check()
        manager.directory.mkdir(mode=0o700)  # Never reuse an existing prefix.
        manager.live.mkdir(mode=0o700)
        manager.path.mkdir(mode=0o700)
        manager.mark(str(request.runner))
        data["status"] = "running"
        write_receipt(receipt, data)

    try:
        on_receipt(receipt)
        if cancelled():
            raise InterruptedError("Installation cancelled")
        code = execute(launch, managed, log, cancelled, started, prepare=prepare)
        if cancelled():
            status = "cancelled"
        elif code == 0:
            status = "exit_zero"
            roots = installed_roots(manager.path)
        else:
            status = "failed"
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        error = str(exc)
        status = "cancelled" if cancelled() or isinstance(exc, InterruptedError) else "error"
    diagnosis = analyze(
        error, exit_code=code, cancelled=status == "cancelled", failed=status == "error",
    )
    if log.is_file():
        try:
            diagnosis = combine(diagnosis, analyze_log(log))
        except (OSError, ValueError):
            diagnosis = combine(diagnosis, analyze("", truncated=True))
    try:
        save_report(diagnosis, report)
    except (OSError, ValueError) as exc:
        data["report_error"] = str(exc)
    data.update(status=status, exit_code=code, error=error, scan_roots=[str(p) for p in roots])
    write_receipt(receipt, data)
    return Result(key, manager.path, receipt, log, report, status, code, error, roots)

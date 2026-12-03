import json
import os

import pytest

from gameunfold.runners import diagnose
from gameunfold.runners.diagnose import Finding, analyze, analyze_log, combine, save_report
from gameunfold.ui.launch_guidance import render


@pytest.mark.parametrize(("line", "expected"), [
    ("err:module:import_dll Library VCRUNTIME140.dll (needed by game.exe) not found",
     {"missing_dll", "vc2022"}),
    ("err:module:load_dll Library d3dx9_43.dll not found", {"missing_dll", "d3dx9"}),
    ("wine: Wine Mono is not installed", {"dotnet"}),
    ("err: VK_ERROR_INCOMPATIBLE_DRIVER", {"vulkan"}),
    ("DXVK: Failed to create device", {"dxvk"}),
    ("vkd3d: Failed to initialize", {"vkd3d"}),
    ("wine: prefix not owned by you", {"prefix"}),
    ("OSError: No space left on device", {"disk"}),
    ("umu-run not found; install UMU Launcher and refresh", {"runtime"}),
    ("GPU selection blocked: no_driver", {"gpu"}),
    ("wine: Unhandled page fault", {"crash"}),
    ("err:module:LdrInitializeThunk Importing dlls failed, status c0000135", {"dll_import"}),
])
def test_signatures(line, expected):
    result = analyze(line, exit_code=1)
    assert {item.code for item in result.findings} == expected
    assert result.outcome == "failure"


def test_no_false_success_or_failure():
    text = (
        "Command: ('game with permission denied in its name.exe',)\n"
        "0024:fixme:module:unhandled exception stub\n"
        "ProtonFixes WARN: FSR4 files missing\n"
    )
    assert analyze(text, exit_code=0).findings == ()
    assert analyze(text, exit_code=0).outcome == "exit_zero"
    assert analyze("", exit_code=7).outcome == "failure"
    assert analyze("", exit_code=-15, cancelled=True).outcome == "cancelled"
    assert analyze("").outcome == "unknown"
    assert analyze("", failed=True).outcome == "failure"
    assert analyze("UMU exit code: 0", exit_code=7).exit_code == 7
    assert analyze("UMU exit code: 7", infer_exit=True).exit_code == 7


def test_dll_deduplication_and_report_privacy(tmp_path):
    line = (
        'err:module:import_dll Library L"MSVCP140.dll" '
        "needed by /home/private/game.exe not found"
    )
    result = analyze(line + "\n" + line, exit_code=1)
    assert result.findings == (Finding("missing_dll", "msvcp140.dll"), Finding("vc2022"))
    path = tmp_path / "report.json"
    save_report(result, path)
    report = json.loads(path.read_text())
    assert report["schema"] == 1 and report["outcome"] == "failure"
    assert "/home/private" not in path.read_text()
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        save_report(result, path)


def test_bounded_log_head_and_tail(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnose, "MAX_BYTES", 128)
    path = tmp_path / "game.log"
    path.write_text(
        "VK_ERROR_DEVICE_LOST\n" + "x\n" * 100 + "no space left on device\nUMU exit code: 2\n"
    )
    result = analyze_log(path, infer_exit=True)
    assert result.truncated and result.exit_code == 2
    assert {item.code for item in result.findings} == {"disk", "vulkan"}


def test_reject_symlink_fifo_and_directory(tmp_path):
    target = tmp_path / "log"
    target.write_text("hello")
    link = tmp_path / "link"
    link.symlink_to(target)
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    for path in (link, fifo, tmp_path):
        with pytest.raises((OSError, ValueError)):
            analyze_log(path)


def test_combine_preserves_authoritative_outcome():
    main = analyze("permission denied", exit_code=3)
    extra = analyze("VK_ERROR_DEVICE_LOST\nUMU exit code: 0", infer_exit=True, truncated=True)
    merged = combine(main, extra)
    assert merged.exit_code == 3 and merged.outcome == "failure" and merged.truncated
    assert {item.code for item in merged.findings} == {"permission", "vulkan"}
    assert "Vulkan" in render(merged, True)
    assert "Автоматических изменений нет" in render(merged, True)


def test_unknown_dll_does_not_recommend_arbitrary_install():
    result = analyze("err:module:import_dll Library example.dll not found")
    assert result.findings == (Finding("missing_dll", "example.dll"),)
    assert "vcrun2022" not in render(result, False)


def test_optional_upscaler_warning_is_not_missing_game_file():
    log = (
        "ProtonFixes[123] WARN: [Errno 2] No such file or directory: '/prefix/upscaler_files'\n"
        "ProtonFixes[123] INFO: Failed to validate 'FSR4' files.\n"
        "ProtonFixes[123] INFO: All checks successful\n"
    )
    result = analyze(log, exit_code=1)
    assert result.outcome == "failure"
    assert not result.findings


def test_missing_file_and_other_upscaler_errors_remain_visible():
    assert Finding("missing_file") in analyze(
        "ProtonFixes[123] WARN: No such file or directory: '/game/data.bin'"
    ).findings
    assert Finding("permission") in analyze(
        "ProtonFixes[123] WARN: Permission denied: '/prefix/upscaler_files'"
    ).findings


def test_report_rejects_symlink_parent(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(outside, target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        save_report(analyze(""), alias / "report.json")
    assert not list(outside.iterdir())


def test_report_rejects_writable_parent(tmp_path):
    tmp_path.chmod(0o777)
    with pytest.raises(ValueError, match="Invalid managed directory"):
        save_report(analyze(""), tmp_path / "report.json")
    assert not (tmp_path / "report.json").exists()

"""First explicit Windows launch, with real hardware and a dedicated prefix."""
import json
import logging
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gameunfold.graphics.monitor import Monitor
from gameunfold.graphics.selection import plan_gpu
from gameunfold.hardware.probe import discover as discover_hardware
from gameunfold.library.environment import launch_environment
from gameunfold.library.local import parse_arguments, same_launch_record
from gameunfold.runners.dependencies import prepare_dependencies
from gameunfold.runners.diagnose import analyze, analyze_log, combine, save_report
from gameunfold.runners.fingerprint import capture, driver_identity
from gameunfold.runners.launch import build_launch, execute, file_identity, verify_launch_files
from gameunfold.runners.overlay import Overlay
from gameunfold.runners.prefix import Prefix, legacy_path
from gameunfold.runners.profiles import Profile
from gameunfold.runners.profiles import resolve as resolve_profile
from gameunfold.runners.proton import discover, managed_root
from gameunfold.runners.trust import environment_trust_signature, trust_signature
from gameunfold.runners.umu import resolve_umu, selected_version
from gameunfold.storage.paths import Paths
from gameunfold.storage.save_automatic import backup_changed
from gameunfold.ui.launch_guidance import render
from gameunfold.ui.page_layout import scrollable_layout
from gameunfold.ui.theme import set_theme_role

logger = logging.getLogger(__name__)


class LaunchThread(QThread):
    result = Signal(object)
    failed = Signal(str)
    started_process = Signal(int)

    def __init__(self, task, parent):
        super().__init__(parent)
        self.task = task

    def run(self):
        try:
            self.result.emit(self.task(self.isInterruptionRequested, self.started_process.emit))
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            logger.exception("Launch operation failed")
            self.failed.emit(str(error))


class LaunchPage(QWidget):
    session_changed = Signal()
    launch_completed = Signal(bool)
    monitor_changed = Signal(object)
    monitor_snapshot_changed = Signal(object, bool)
    diagnosis_changed = Signal(object)
    save_notice = Signal(str)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.runner_removal_busy = lambda: False
        self.ru = False
        self.thread = None
        self.close_when_done = False
        self.operation = ""
        self.process_observed = False
        self.clean_exit = False
        self.runners = []
        self.log = None
        self.library_game = None
        self.library_exe = None
        self.resolve_game = None
        self.record_session = None
        self.record_compatibility = None
        self.record_telemetry = None
        self.profile_for = lambda _key: Profile()
        self.overlay_for = lambda _key: Overlay()
        self.environment_for = lambda _key: ()
        self.save_locations = None
        self.save_backups = None
        self.save_messages = []
        self.save_notice.connect(self.append_save_notice)
        self.active_game_key = None
        self.monitor_data = None
        self.monitor_report = None
        self.diagnosis = None
        self.diagnosis_report = None
        self.diagnosis_note = None
        self.paths = Paths.discover()
        self.root = managed_root()
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.umu = QLabel()
        self.umu.setWordWrap(True)
        self.umu.setOpenExternalLinks(True)
        self.exe_label = QLabel()
        self.exe = QLineEdit()
        self.test_arguments_label = QLabel()
        self.test_arguments = QLineEdit()
        self.test_arguments.setMaxLength(8193)
        self.test_arguments_label.setBuddy(self.test_arguments)
        self.browse = QPushButton()
        self.runner_label = QLabel()
        self.runner = QComboBox()
        self.refresh_button = QPushButton()
        self.gamemode = QCheckBox("GameMode")
        self.mangohud = QCheckBox("MangoHud (Vulkan)")
        self.proton_debug = QCheckBox()
        self.process_isolation = QCheckBox()
        self.network_isolation = QCheckBox()
        self.readonly_host = QCheckBox()
        self.readonly_host.toggled.connect(self.network_isolation_changed)
        self.network_isolation.toggled.connect(self.network_isolation_changed)
        self.process_isolation.toggled.connect(self.process_isolation_changed)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.start_button = QPushButton()
        self.start_button.setProperty("primaryAction", True)
        self.stop_button = QPushButton()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.readiness = QLabel()
        self.readiness.setWordWrap(True)
        self.readiness.setTextFormat(Qt.TextFormat.PlainText)
        self.options_summary = QLabel()
        self.options_summary.setWordWrap(True)
        self.options_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.options_toggle = QPushButton()
        self.options_toggle.setCheckable(True)
        self.options_panel = QWidget()
        self.log_toggle = QPushButton()
        self.log_toggle.setCheckable(True)
        self.log_panel = QWidget()
        self.diagnosis_summary = QLabel()
        self.diagnosis_summary.setWordWrap(True)
        self.diagnosis_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.log_label = QLabel()
        self.log_label.setWordWrap(True)
        self.log_label.setTextFormat(Qt.TextFormat.PlainText)
        self.monitor_label = QLabel()
        self.monitor_label.setObjectName("sectionHeading")
        self.monitor_summary = QLabel()
        self.monitor_summary.setWordWrap(True)
        self.monitor_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.monitor_view = QPlainTextEdit()
        self.monitor_view.setReadOnly(True)
        self.monitor_view.setMaximumHeight(190)
        self.report_button = QPushButton()
        self.report_button.clicked.connect(self.open_monitor_report)
        self.monitor_changed.connect(self.update_monitor)
        self.diagnosis_button = QPushButton()
        self.analyze_button = QPushButton()
        self.diagnosis_button.clicked.connect(self.show_diagnosis)
        self.analyze_button.clicked.connect(self.choose_log)
        self.diagnosis_changed.connect(self.update_diagnosis)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setProperty("themeRole", "terminal")
        for widget in (self.heading, self.umu, self.exe_label):
            layout.addWidget(widget)
        row = QHBoxLayout()
        row.addWidget(self.exe, 1)
        row.addWidget(self.browse)
        layout.addLayout(row)
        layout.addWidget(self.test_arguments_label)
        layout.addWidget(self.test_arguments)
        layout.addWidget(self.runner_label)
        row = QHBoxLayout()
        row.addWidget(self.runner, 1)
        row.addWidget(self.refresh_button)
        layout.addLayout(row)
        layout.addWidget(self.readiness)
        layout.addWidget(self.options_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.options_summary)
        options = QVBoxLayout(self.options_panel)
        options.setContentsMargins(0, 0, 0, 0)
        for option in (self.gamemode, self.mangohud, self.proton_debug,
                       self.process_isolation, self.network_isolation, self.readonly_host):
            options.addWidget(option)
            option.toggled.connect(self.render_options_summary)
        layout.addWidget(self.options_panel)
        layout.addWidget(self.note)
        row = QHBoxLayout()
        row.addWidget(self.start_button)
        row.addWidget(self.stop_button)
        layout.addLayout(row)
        layout.addWidget(self.status)
        self.reset_trust = QPushButton()
        self.reset_trust.clicked.connect(lambda: self.settings.remove("launch/trusted"))
        layout.addWidget(self.reset_trust)
        layout.addWidget(self.monitor_label)
        layout.addWidget(self.monitor_summary)
        layout.addWidget(self.report_button)
        layout.addWidget(self.diagnosis_summary)
        diagnostic_row = QHBoxLayout()
        diagnostic_row.addWidget(self.diagnosis_button)
        diagnostic_row.addWidget(self.analyze_button)
        layout.addLayout(diagnostic_row)
        layout.addWidget(self.log_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        logs = QVBoxLayout(self.log_panel)
        logs.setContentsMargins(0, 0, 0, 0)
        logs.addWidget(self.log_label)
        logs.addWidget(self.monitor_view)
        logs.addWidget(self.output, 1)
        layout.addWidget(self.log_panel, 1)
        layout.addStretch()
        self.options_toggle.toggled.connect(self.set_options_expanded)
        self.log_toggle.toggled.connect(self.set_logs_expanded)
        self.browse.clicked.connect(self.choose_exe)
        self.exe.textChanged.connect(self.controls)
        self.runner.currentIndexChanged.connect(self.controls)
        self.refresh_button.clicked.connect(self.refresh)
        self.start_button.clicked.connect(self.start_game)
        self.stop_button.clicked.connect(self.cancel)
        self.timer = QTimer(self)
        self.timer.setInterval(700)
        self.timer.timeout.connect(self.read_log)
        self.set_language(False)

    def set_options_expanded(self, expanded):
        self.options_panel.setVisible(expanded)
        self.options_toggle.setText(self.tr_text(
            "Hide launch options" if expanded else "Launch options",
            "Скрыть параметры запуска" if expanded else "Параметры запуска",
        ))

    def set_logs_expanded(self, expanded):
        self.log_panel.setVisible(expanded)
        self.log_toggle.setText(self.tr_text(
            "Hide logs and GPU details" if expanded else "Logs and GPU details",
            "Скрыть журналы и сведения GPU" if expanded else "Журналы и сведения GPU",
        ))

    def render_options_summary(self):
        enabled = [option.text() for option in (
            self.gamemode, self.mangohud, self.proton_debug, self.process_isolation,
            self.network_isolation, self.readonly_host,
        ) if option.isChecked()]
        self.options_summary.setText(self.tr_text(
            "Selected options: ", "Выбранные параметры: ",
        ) + (" · ".join(enabled) if enabled else self.tr_text("None", "Нет")))

    def network_isolation_changed(self, checked):
        if checked:
            self.process_isolation.setChecked(True)

    def process_isolation_changed(self, checked):
        if not checked:
            self.network_isolation.setChecked(False)
            self.readonly_host.setChecked(False)

    @property
    def busy(self):
        return self.thread is not None

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_language(self, ru):
        self.ru = ru
        self.reset_trust.setText(self.tr_text("Reset all launch trust", "Сбросить доверие ко всем играм"))
        for widget, en, russian in (
            (self.heading, "Test launch", "Тестовый запуск"),
            (self.exe_label, "Windows executable (.exe)", "Windows-приложение (.exe)"),
            (self.browse, "Browse", "Выбрать"),
            (self.test_arguments_label, "Arguments for a test launch", "Аргументы тестового запуска"),
            (self.runner_label, "Proton version", "Версия Proton"),
            (self.refresh_button, "Refresh", "Обновить"),
            (self.start_button, "Launch", "Запустить"),
            (self.stop_button, "Stop", "Остановить"),
            (self.monitor_label, "GPU monitoring", "Мониторинг GPU"),
            (self.report_button, "Open GPU report", "Открыть отчёт GPU"),
            (self.diagnosis_button, "Launch diagnosis", "Диагностика запуска"),
            (self.analyze_button, "Analyze log file", "Анализ журнала"),
        ):
            widget.setText(self.tr_text(en, russian))
        self.test_arguments.setToolTip(self.tr_text(
            "Only for a standalone test launch. Text is kept until the app closes.",
            "Только для отдельного тестового запуска. Текст сохраняется до закрытия приложения.",
        ))
        self.proton_debug.setText(self.tr_text(
            "Detailed Proton log (next launch)", "Подробный журнал Proton (следующий запуск)",
        ))
        self.proton_debug.setToolTip(self.tr_text(
            "Raw logs may contain private data and become large. Review before sharing.",
            "Журналы могут содержать личные данные и занимать много места. "
            "Проверь перед отправкой.",
        ))
        self.process_isolation.setText(self.tr_text(
            "Experimental process isolation (next launch)",
            "Экспериментальная изоляция процессов (следующий запуск)",
        ))
        self.process_isolation.setToolTip(self.tr_text(
            "Requires Bubblewrap. Separates process IDs, not files or network. May break UMU.",
            "Требуется Bubblewrap. Изолирует PID, но не файлы и сеть. Может нарушить работу UMU.",
        ))
        self.network_isolation.setText(self.tr_text(
            "Experimental network namespace (next launch)",
            "Экспериментальная изоляция сети (следующий запуск)",
        ))
        self.network_isolation.setToolTip(self.tr_text(
            "Blocks direct host IP networking; host files and Unix sockets remain accessible. "
            "Runtime downloads and online games may fail.",
            "Ограничивает прямой доступ к IP-сети хоста; файлы и Unix-сокеты остаются доступны. "
            "Загрузка runtime и сетевые игры могут не работать.",
        ))
        self.readonly_host.setText(self.tr_text(
            "Experimental read-only host files (next launch)",
            "Экспериментальный режим файлов только для чтения (следующий запуск)",
        ))
        self.readonly_host.setToolTip(self.tr_text(
            "Host files remain readable; the prefix is writable. Device access and host services remain. "
            "Runtime updates and games writing outside the prefix may fail.",
            "Файлы хоста доступны для чтения; префикс доступен для записи. "
            "Устройства и службы хоста доступны. Обновления runtime и игры могут не работать.",
        ))
        self.note.setText(self.tr_text(
            "Library games use a persistent prefix; standalone EXEs use test prefixes. "
            "UMU may download a runtime on first launch. Wine is not a security sandbox. "
            "Closing GameUnfold requests that the test process stop.",
            "Игры библиотеки используют постоянный префикс, отдельные EXE — тестовый. "
            "При первом запуске UMU может скачать runtime. Wine не является песочницей. "
            "Закрытие GameUnfold останавливает тестовый процесс.",
        ))
        self.set_options_expanded(self.options_toggle.isChecked())
        self.set_logs_expanded(self.log_toggle.isChecked())
        self.render_options_summary()
        self.render_monitor()
        self.controls()

    def controls(self):
        umu = resolve_umu()
        if umu:
            self.umu.setText(f"UMU: {umu}")
        else:
            self.umu.setText(self.tr_text(
                'UMU missing. <a href="https://github.com/Open-Wine-Components/umu-launcher">'
                "Installation instructions</a>. Arch: sudo pacman -S umu-launcher",
                'UMU не найден. <a href="https://github.com/Open-Wine-Components/umu-launcher">'
                "Инструкция установки</a>. Arch: sudo pacman -S umu-launcher",
            ))
        idle = not self.busy and not self.close_when_done
        for widget in (self.exe, self.browse, self.runner, self.refresh_button,
                       self.gamemode, self.mangohud):
            widget.setEnabled(idle)
        self.test_arguments.setEnabled(idle and (
            self.library_game is None or self.exe.text().strip() != self.library_exe
        ))
        self.gamemode.setEnabled(idle and bool(shutil.which("gamemoderun")))
        self.mangohud.setEnabled(idle and bool(shutil.which("mangohud")))
        self.proton_debug.setEnabled(idle)
        self.process_isolation.setEnabled(idle)
        self.network_isolation.setEnabled(idle)
        self.readonly_host.setEnabled(idle)
        self.start_button.setEnabled(bool(
            idle and umu and self.exe.text().strip() and self.runner.currentData()
        ))
        self.stop_button.setEnabled(self.busy and self.operation == "launch")
        self.stop_button.setVisible(self.busy and self.operation == "launch")
        if self.busy:
            hint = self.tr_text("Operation in progress.", "Выполняется операция.")
        elif not umu:
            hint = self.tr_text("Install UMU before launching.", "Установи UMU перед запуском.")
        elif not self.exe.text().strip():
            hint = self.tr_text("Choose an EXE to test.", "Выбери EXE для проверки.")
        elif not self.runner.currentData():
            hint = self.tr_text("Select an installed Proton version.", "Выбери установленную версию Proton.")
        else:
            hint = self.tr_text("Ready for launch confirmation.", "Готово к подтверждению запуска.")
        self.readiness.setText(hint)
        label = self.tr_text("Launch diagnosis", "Диагностика запуска")
        if self.diagnosis is not None:
            label += f" ({len(self.diagnosis.findings)})"
        self.diagnosis_button.setText(label)
        self.diagnosis_button.setEnabled(idle and self.diagnosis is not None)
        self.diagnosis_button.setVisible(self.diagnosis is not None)
        self.diagnosis_summary.setVisible(self.diagnosis is not None)
        if self.diagnosis is not None:
            self.diagnosis_summary.setText(render(self.diagnosis, self.ru).splitlines()[0])
        else:
            self.diagnosis_summary.clear()
        self.analyze_button.setEnabled(idle)

    def choose_exe(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr_text("Select EXE", "Выбрать EXE"), "", "Windows (*.exe *.EXE)"
        )
        if path:
            self.exe.setText(path)

    def run_task(self, operation, task):
        if self.busy or self.close_when_done:
            return
        self.operation = operation
        if operation == "launch":
            self.process_observed = False
            self.clean_exit = False
        self.thread = LaunchThread(task, self)
        self.thread.result.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.started_process.connect(self.process_started)
        self.thread.finished.connect(self.finished)
        self.controls()
        self.thread.start()

    def refresh(self):
        if self.busy:
            return
        try:
            raw = json.loads(str(self.settings.value("proton/custom", "[]")))
            custom = tuple(Path(p) for p in raw if isinstance(p, str) and Path(p).is_absolute())
        except (TypeError, ValueError):
            custom = ()
        root = self.root
        self.run_task("scan", lambda _cancel, _started: discover(root, custom))
        self.session_changed.emit()

    def start_game(self):
        path = self.exe.text().strip()
        runner = self.runner.currentData()
        game = self.library_game
        if game is not None and path != self.library_exe:
            game = None
        try:
            arguments = parse_arguments(self.test_arguments.text()) if game is None else ()
        except ValueError:
            set_theme_role(self.status, "error")
            self.status.setText(self.tr_text("Invalid launch arguments", "Некорректные аргументы запуска"))
            return
        self.launch_exe(
            path, runner, self.gamemode.isChecked(), self.mangohud.isChecked(),
            game=game, test_arguments=arguments,
        )

    def launch_exe(
        self, path, runner, gamemode=False, mangohud=False, *, game=None, winetricks=(), test_arguments=(),
    ):
        if self.runner_removal_busy():
            set_theme_role(self.status, "secondary")
            self.status.setText(self.tr_text("Proton removal in progress", "Выполняется удаление Proton"))
            return False
        if not path or not runner or self.busy or self.close_when_done:
            return False
        prompt = self.tr_text(
                "Run this executable? Only launch software you trust. "
                "The first run may download the UMU runtime.",
                "Запустить этот файл? Используй только доверенные программы. "
                "При первом запуске UMU может скачать runtime.",
        )
        primary_request = bool(game and not winetricks and path == game.executable)
        try:
            profile = self.profile_for(game.prefix_key) if primary_request else Profile()
            overlay = self.overlay_for(game.prefix_key) if primary_request else Overlay()
            environment_entries = self.environment_for(game.prefix_key) if primary_request else ()
            custom_environment = launch_environment(environment_entries)
        except (OSError, ValueError, sqlite3.Error) as error:
            set_theme_role(self.status, "error")
            self.status.setText(str(error))
            return False
        try:
            policy = self.save_locations.policy(game.prefix_key) if primary_request and self.save_locations else None
            save_paths = self.save_locations.get(game.prefix_key) if policy and (policy.before or policy.after) else ()
        except (OSError, ValueError, sqlite3.Error) as error:
            set_theme_role(self.status, "error")
            self.status.setText(str(error))
            return False
        if policy and (policy.before or policy.after):
            prompt += "\n" + self.tr_text(
                "Automatic save backup enabled. Close other programs writing saves.",
                "Включено автоматическое резервирование. Закрой другие программы записи сохранений.",
            )
        if primary_request:
            modes = {
                "custom": "Пользовательский", "auto": "Автоматический",
                "performance": "Производительность", "balanced": "Сбалансированный",
                "powersave": "Энергосбережение", "compatibility": "Совместимость",
            }
            mode = modes.get(profile.mode, profile.mode) if self.ru else profile.mode
            prompt += "\n" + self.tr_text("Profile: ", "Профиль: ") + mode
            if profile.fps is not None:
                prompt += f" | FPS: {profile.fps}"
        if test_arguments:
            prompt += "\n" + self.tr_text("Arguments: ", "Аргументы: ") + ", ".join(map(repr, test_arguments))
        if custom_environment:
            prompt += "\n" + self.tr_text("Custom environment: ", "Переменные окружения: ")
            prompt += ", ".join(sorted(custom_environment))
        if primary_request and overlay.enabled:
            prompt += "\n" + self.tr_text("Custom MangoHud settings", "Настройки MangoHud")
            if overlay.record:
                prompt += "\n" + self.tr_text("Local recording requested", "Запрошена локальная запись")
        if winetricks and game is None:
            return False
        if winetricks:
            prompt = self.tr_text(
                "Install these components into the game prefix? A backup will be made first. "
                "Downloads and installer dialogs may be required. No automatic retry.",
                "Установить компоненты в префикс игры? Сначала будет создана копия. "
                "Возможны загрузки и окна установщиков. Автоматического перезапуска нет.",
            ) + "\n" + ", ".join(winetricks)
        preference = str(self.settings.value("graphics/preferred", "auto"))
        root = self.root
        prefixes = self.paths.data / "prefixes" / "test"
        persistent_root = self.paths.data / "prefixes" / "games"
        detailed = self.proton_debug.isChecked() and not winetricks
        isolated = self.process_isolation.isChecked() and not winetricks
        isolated_network = self.network_isolation.isChecked() and not winetricks
        readonly = self.readonly_host.isChecked() and not winetricks
        if detailed and custom_environment:
            set_theme_role(self.status, "error")
            self.status.setText(self.tr_text(
                "Disable detailed Proton logging when using custom environment variables.",
                "Отключи подробный журнал Proton при использовании переменных окружения.",
            ))
            return False
        if readonly and (detailed or overlay.record):
            set_theme_role(self.status, "error")
            self.status.setText(self.tr_text(
                "Disable detailed Proton logging and overlay recording for read-only host mode.",
                "Отключи подробный журнал Proton и запись MangoHud для режима только для чтения.",
            ))
            return False
        if isolated and not shutil.which("bwrap"):
            set_theme_role(self.status, "error")
            self.status.setText(self.tr_text("Process isolation requires Bubblewrap (bwrap).",
                                            "Для изоляции требуется Bubblewrap (bwrap)."))
            return False
        try:
            executable = Path(path).resolve(strict=True)
            selected_runner = Path(runner).resolve(strict=True)
            umu_version = selected_version()
            selected_umu = resolve_umu()
            managed_files = ()
            if umu_version not in ("system", "bundled"):
                if not selected_umu:
                    raise ValueError("Selected managed UMU is unavailable; review the Proton manager")
                managed_files = (Path(selected_umu),)
            approved_files = tuple(
                (item, file_identity(item)) for item in
                (executable, selected_runner / "proton", selected_runner / "files/bin/wine", *managed_files)
            )
            location = Path(game.prefix_root) if game and game.prefix_root else persistent_root
            prefix = (Prefix(location, game.prefix_key).path if game else
                      legacy_path(prefixes.resolve(), executable, selected_runner))
        except (OSError, ValueError, RuntimeError) as error:
            set_theme_role(self.status, "error")
            self.status.setText(str(error))
            return False
        prompt += "\n\n" + self.tr_text(
            "Wine is not a sandbox. Programs may access files and network resources "
            "available to your Linux account.",
            "Wine не является песочницей. Программы могут обращаться к файлам и сети "
            "с правами твоей учётной записи Linux.",
        )
        prompt += "\n\n" + self.tr_text("Executable: ", "Файл: ") + str(executable)
        prompt += "\nProton: " + str(selected_runner)
        if managed_files:
            prompt += "\nUMU: " + str(managed_files[0])
        prompt += "\n" + self.tr_text("Prefix: ", "Префикс: ") + str(prefix)
        if isolated:
            prompt += "\n" + self.tr_text(
                "Experimental PID isolation via Bubblewrap. Host files remain accessible. "
                "Launch may fail; no automatic fallback.",
                "Экспериментальная изоляция PID через Bubblewrap. Файлы хоста доступны. "
                "Запуск может не сработать; автоматического перехода в обычный режим нет.",
            )
        if isolated_network:
            prompt += "\n" + self.tr_text(
                "Separate network namespace: direct IP networking is unavailable. "
                "Host Unix sockets remain accessible; this is not a complete offline sandbox. "
                "Install the runtime first in ordinary mode.",
                "Отдельное пространство сети: прямой доступ к IP-сети недоступен. "
                "Unix-сокеты хоста доступны; это не полная офлайн-песочница. "
                "Сначала установи runtime в обычном режиме.",
            )
        if readonly:
            prompt += "\n" + self.tr_text(
                "Host files are mounted read-only, with a writable game prefix and device access. "
                "Files are not hidden; host services remain accessible. "
                "UMU updates and writes outside the prefix may fail.",
                "Файлы хоста монтируются только для чтения, префикс доступен для записи. "
                "Устройства и службы хоста доступны, содержимое файлов не скрыто. "
                "Обновление UMU и запись вне префикса могут не работать.",
            )
        if detailed:
            prompt += "\n" + self.tr_text("Detailed Proton logging enabled.", "Включён подробный журнал Proton.")
        trust_key = None
        signature = None
        remember = False
        if primary_request and not any((detailed, isolated, isolated_network, readonly,
                                        overlay.record, policy and (policy.before or policy.after))):
            trust_key = "launch/trusted/" + game.prefix_key
            signature = trust_signature(approved_files, prefix, game.arguments)
            if custom_environment:
                signature = environment_trust_signature(signature, custom_environment)
        if not trust_key or self.settings.value(trust_key, "") != signature:
            dialog = QMessageBox(self)
            dialog.setWindowTitle("GameUnfold")
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            dialog.setText(prompt)
            dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            dialog.setDefaultButton(QMessageBox.StandardButton.No)
            dialog.button(QMessageBox.StandardButton.Yes).setText(self.tr_text("Run", "Запустить"))
            dialog.button(QMessageBox.StandardButton.No).setText(self.tr_text("Cancel", "Отмена"))
            checkbox = None
            if trust_key:
                checkbox = QCheckBox(self.tr_text(
                    "Remember trust for these launch files", "Запомнить доверие к этим файлам запуска",
                ), dialog)
                dialog.setCheckBox(checkbox)
            if dialog.exec() != QMessageBox.StandardButton.Yes:
                return False
            remember = checkbox is not None and checkbox.isChecked()
        if self.busy or self.close_when_done or self.runner_removal_busy():
            return False
        if remember:
            self.settings.setValue(trust_key, signature)
        self.save_messages.clear()
        self.library_game = game
        self.library_exe = path if game else None
        self.exe.setText(path)
        if self.runner.findData(runner) < 0:
            self.runner.addItem(Path(runner).name, runner)
        self.runner.setCurrentIndex(self.runner.findData(runner))
        self.gamemode.setChecked(gamemode)
        self.mangohud.setChecked(mangohud)
        try:
            raw = json.loads(str(self.settings.value("proton/custom", "[]")))
            custom = tuple(Path(p) for p in raw if isinstance(p, str) and Path(p).is_absolute())
        except (TypeError, ValueError):
            custom = ()
        self.log = self.paths.state / "logs" / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex}.log"
        log = self.log
        self.proton_debug.setChecked(False)
        if isolated:
            self.process_isolation.setChecked(False)
        debug_dir = log.with_suffix(".proton") if detailed else None
        self.output.clear()
        self.diagnosis = None
        self.diagnosis_report = None
        self.diagnosis_note = None
        self.monitor_data = None
        self.monitor_report = log.with_suffix(".gpu.json") if not winetricks else None
        report_path = self.monitor_report
        self.render_monitor()
        self.log_label.setText(str(log))
        set_theme_role(self.status, "tertiary")
        self.status.setText(self.tr_text("Preparing…", "Подготовка…"))

        def launch(cancel, started):
            if selected_version() != umu_version or (managed_files and resolve_umu() != selected_umu):
                raise ValueError("UMU selection changed; review and start again")
            if (Path(path).resolve(strict=True) != executable
                    or Path(runner).resolve(strict=True) != selected_runner
                    or any(file_identity(item) != expected for item, expected in approved_files)):
                raise ValueError("Confirmed launch files changed; review and start again")
            snapshot = discover_hardware()
            manager = None
            current = game
            if game is not None:
                current = self.resolve_game(game.prefix_key) if self.resolve_game else game
                if current is None:
                    raise ValueError("Game record no longer exists")
                if not same_launch_record(game, current):
                    raise ValueError("Game record changed; start again from the library")
                location = Path(current.prefix_root) if current.prefix_root else persistent_root
                if current.prefix_root and not location.is_dir():
                    raise ValueError("Selected prefix storage is unavailable")
                manager = Prefix(location, current.prefix_key)
            primary = bool(current and not winetricks and path == current.executable)
            gpu_choice = current.gpu if current and current.gpu else preference
            arguments = parse_arguments(current.arguments) if primary else test_arguments
            effective = None
            if primary:
                if not same_launch_record(game, current) or self.profile_for(current.prefix_key) != profile:
                    raise ValueError("Game or profile changed; start again from the library")
                gpu = plan_gpu(snapshot.gpus, gpu_choice)
                if gpu.method == "blocked":
                    raise ValueError(f"GPU selection blocked: {gpu.reason}")
                effective = resolve_profile(profile, current, gpu.gpu)
            active_overlay = overlay if effective and effective.mangohud and overlay.enabled else None
            if overlay.record and (active_overlay is None or not effective.show_hud):
                raise ValueError("Recording requires visible MangoHud in the selected profile")
            overlay_output = log.with_suffix(".mangohud") if active_overlay and overlay.record else None
            plan = build_launch(
                Path(path), Path(runner), prefixes, snapshot.gpus, gpu_choice,
                gamemode=effective.gamemode if effective else gamemode,
                mangohud=effective.mangohud if effective else mangohud,
                fps_limit=effective.fps if effective else None,
                show_hud=effective.show_hud if effective else True,
                overlay=active_overlay, overlay_output=overlay_output,
                persistent_prefix=manager.path if manager else None, winetricks=winetricks,
                arguments=arguments, proton_log_dir=debug_dir, isolate_processes=isolated,
                environment_entries=environment_entries,
                isolate_network=isolated_network, readonly_host=readonly,
            )

            if plan.prefix != prefix or any(file_identity(item) != expected for item, expected in approved_files):
                raise ValueError("Confirmed launch files or prefix changed; review and start again")
            evidence = {}
            driver = gpu.gpu.driver if primary and gpu.gpu else None

            def prepare():
                if manager:
                    if self.resolve_game and not same_launch_record(current, self.resolve_game(game.prefix_key)):
                        raise ValueError("Game record changed; start again from the library")
                    if primary and (self.profile_for(current.prefix_key) != profile
                                    or self.overlay_for(current.prefix_key) != overlay):
                        raise ValueError("Performance profile or overlay changed; start again")
                    if primary and self.environment_for(current.prefix_key) != environment_entries:
                        raise ValueError("Game environment changed; review and start again")
                    if primary and policy is not None:
                        if self.save_locations.policy(current.prefix_key) != policy:
                            raise ValueError("Automatic backup settings changed; start again")
                        if (policy.before or policy.after) and (
                            not save_paths or self.save_locations.get(current.prefix_key) != save_paths
                        ):
                            raise ValueError("Save locations changed or missing; start again")
                        if policy.before:
                            result = backup_changed(self.save_backups, current.prefix_key, save_paths, cancel)
                            self.save_notice.emit(
                                f"Before launch: {result.created} new, {result.unchanged} unchanged."
                            )
                    if winetricks:
                        prepare_dependencies(manager, runner, winetricks)
                    else:
                        known = tuple(item.path for item in discover(root, custom))
                        manager.prepare(Path(current.executable), Path(runner), prefixes, known)
                if overlay_output is not None:
                    overlay_output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    overlay_output.mkdir(mode=0o700)
                if debug_dir is not None:
                    debug_dir.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    debug_dir.mkdir(mode=0o700)
                if primary and overlay_output:
                    evidence.update(capture(Path(path), plan.runner, driver, cancel))

            start_time = None
            end_time = None
            wall_time = None
            monitor = None

            def on_started(pid):
                nonlocal start_time, wall_time, monitor
                start_time = time.monotonic()
                wall_time = int(time.time())
                started(pid)
                if report_path is not None:
                    try:
                        candidate = Monitor(
                            pid, snapshot.gpus, plan.gpu_pci, report_path,
                            self.monitor_changed.emit,
                        )
                        candidate.start()
                        monitor = candidate
                    except (OSError, ValueError, RuntimeError):
                        logger.exception("GPU monitor could not start")

            def after(quiet):
                nonlocal end_time
                end_time = time.monotonic()
                if not quiet:
                    self.save_notice.emit("After-exit backup skipped: process exit not confirmed quiet.")
                    return
                try:
                    if (self.save_locations.policy(current.prefix_key) != policy
                            or self.save_locations.get(current.prefix_key) != save_paths):
                        raise ValueError("Automatic backup configuration changed")
                    result = backup_changed(self.save_backups, current.prefix_key, save_paths, cancel)
                    self.save_notice.emit(
                        f"After exit: {result.created} new, {result.unchanged} unchanged."
                    )
                except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
                    logger.exception("After-exit save backup failed")
                    self.save_notice.emit("After-exit save backup failed: " + str(error))

            code = None
            failed = False
            try:
                callback = after if primary and policy and policy.after else None
                options = {"after": callback} if callback is not None else {}
                code = execute(plan, root, log, cancel, on_started, prepare=prepare, **options)
                return code
            except (OSError, ValueError, RuntimeError, sqlite3.Error):
                failed = True
                raise
            finally:
                if primary and start_time is not None and self.record_compatibility:
                    try:
                        outcome = ("cancelled" if cancel() else "failure" if failed or code != 0
                                   else "exit_zero")
                        self.record_compatibility(
                            current.prefix_key, plan.runner, path, plan.gpu_pci or plan.gpu_name,
                            arguments, effective.gamemode, effective.mangohud, outcome, code,
                            wall_time, max(0, int((end_time if end_time is not None else time.monotonic()) - start_time)),
                            overlay.signature(effective),
                        )
                    except (OSError, ValueError, RuntimeError, sqlite3.Error):
                        logger.exception("Unable to save compatibility observation")
                if primary and start_time is not None and self.record_session:
                    try:
                        self.record_session(
                            current.prefix_key, max(0, int((end_time if end_time is not None else time.monotonic()) - start_time)),
                            wall_time, log,
                        )
                    except (OSError, ValueError, RuntimeError, sqlite3.Error):
                        logger.exception("Unable to save session statistics")
                if monitor is not None:
                    try:
                        result = monitor.finish()
                        self.monitor_changed.emit(result)
                    except (OSError, ValueError, RuntimeError):
                        logger.exception("GPU report could not be saved")
                if primary and start_time is not None and overlay_output and self.record_telemetry:
                    try:
                        outcome = ("cancelled" if cancel() else "failure" if failed or code != 0
                                   else "exit_zero")
                        try:
                            verify_launch_files(plan)
                            stable = driver_identity(driver) == evidence.get("gpu_module_identity")
                        except (OSError, ValueError):
                            stable = False
                        self.record_telemetry(current.prefix_key, log, wall_time, {
                            **evidence, "launch_files_stable": stable,
                            "runner": str(plan.runner), "executable": str(path),
                            "gpu": plan.gpu_pci or plan.gpu_name,
                            "arguments": list(arguments), "gamemode": effective.gamemode,
                            "mangohud": effective.mangohud, "profile": profile.mode,
                            "effective_mode": effective.mode, "fps_limit": effective.fps,
                            "signature": overlay.signature(effective), "kernel": snapshot.kernel,
                            "cpu": snapshot.cpu, "gpu_name": plan.gpu_name,
                            "gpu_driver": gpu.gpu.driver if gpu.gpu else None,
                            "exit_code": code,
                        }, outcome)
                    except (OSError, ValueError, RuntimeError, sqlite3.Error):
                        logger.exception("Unable to save telemetry session")

        def diagnosed_launch(cancel, started):
            code = None
            error = None
            try:
                code = launch(cancel, started)
                return code, cancel()
            except InterruptedError:
                if not cancel():
                    raise
                return None, True
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                error = exc
                raise
            finally:
                try:
                    result = analyze(
                        "file not found" if isinstance(error, FileNotFoundError)
                        else str(error or ""),
                        exit_code=code, cancelled=cancel(), failed=error is not None,
                    )
                    note = None
                    if log.is_file():
                        try:
                            result = combine(result, analyze_log(log))
                        except (OSError, ValueError):
                            note = "read"
                    if debug_dir is not None and debug_dir.is_dir() and not debug_dir.is_symlink():
                        try:
                            candidates = sorted(debug_dir.glob("steam-*.log"))
                            for candidate in candidates[:3]:
                                result = combine(result, analyze_log(candidate))
                            if not candidates or len(candidates) > 3:
                                note = "read"
                        except (OSError, ValueError):
                            note = "read"
                    elif debug_dir is not None and code is not None:
                        note = "read"
                    if note == "read":
                        result = combine(result, analyze("", truncated=True))
                    self.diagnosis_changed.emit(self.store_diagnosis(
                        result, log.with_suffix(".diagnosis.json"), note,
                    ))
                except (OSError, ValueError, RuntimeError):
                    logger.exception("Launch diagnosis failed")

        self.timer.start()
        self.active_game_key = game.prefix_key if game else None
        self.run_task("launch", diagnosed_launch)
        self.publish_monitor_snapshot()
        self.session_changed.emit()
        return True

    @staticmethod
    def store_diagnosis(result, path, note=None):
        try:
            save_report(result, path)
        except OSError:
            logger.exception("Cannot save diagnosis report")
            return result, None, "write"
        return result, path, note

    def update_diagnosis(self, data):
        self.diagnosis, self.diagnosis_report, self.diagnosis_note = data
        self.controls()

    def choose_log(self):
        if self.busy:
            return
        selected, _ = QFileDialog.getOpenFileName(
            self, self.tr_text("Choose a log", "Выбрать журнал"),
            str(self.paths.state / "logs"), "Logs (*.log *.txt);;All files (*)",
        )
        if not selected:
            return
        self.diagnosis = None
        self.diagnosis_report = None
        self.diagnosis_note = None
        path = Path(selected)
        report = self.paths.state / "logs" / f"manual-{uuid4().hex}.diagnosis.json"

        def task(_cancel, _started):
            return self.store_diagnosis(analyze_log(path, infer_exit=True), report)

        set_theme_role(self.status, "tertiary")

        self.status.setText(self.tr_text("Analyzing…", "Анализ…"))
        self.run_task("diagnose", task)

    def show_diagnosis(self):
        if self.diagnosis is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr_text("Launch diagnosis", "Диагностика запуска"))
        dialog.resize(700, 450)
        layout = QVBoxLayout(dialog)
        output = QPlainTextEdit()
        output.setReadOnly(True)
        message = render(self.diagnosis, self.ru)
        if self.diagnosis_note:
            message += "\n\n" + self.tr_text(
                "Some logs were unavailable/limited, or the report could not be saved.",
                "Некоторые журналы недоступны/ограничены либо отчёт не сохранён.",
            )
        output.setPlainText(message)
        layout.addWidget(output)
        button = QPushButton(self.tr_text("Open JSON report", "Открыть отчёт JSON"))
        report = self.diagnosis_report
        button.setEnabled(bool(report and report.is_file()))
        if report is not None:
            button.clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(report)))
            )
        layout.addWidget(button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.tr_text("Close", "Закрыть"))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def update_monitor(self, data):
        self.monitor_data = data
        self.render_monitor()
        self.publish_monitor_snapshot()

    def publish_monitor_snapshot(self):
        self.monitor_snapshot_changed.emit(
            self.monitor_data, self.busy and self.operation == "launch",
        )

    def render_monitor(self):
        data = self.monitor_data
        self.report_button.setEnabled(bool(
            self.monitor_report and self.monitor_report.is_file() and not self.busy
        ))
        self.report_button.setVisible(self.report_button.isEnabled())
        if not data:
            message = self.tr_text("No GPU observations yet.", "Наблюдения GPU пока отсутствуют.")
            self.monitor_view.setPlainText(message)
            self.monitor_summary.setText(message)
            return
        labels = {
            "unknown": ("Unconfirmed", "Не подтверждено"),
            "matched": ("Selected GPU observed", "Выбранный GPU обнаружен"),
            "multiple": ("Multiple GPUs observed", "Обнаружено несколько GPU"),
            "other": ("Only other GPU observed", "Пока обнаружен другой GPU"),
            "observed": ("GPU observed (system choice)", "GPU обнаружен (выбор системы)"),
        }
        latest = data.get("latest") or {}
        lines = [
            labels[data["status"]][int(self.ru)],
            self.tr_text("Requested: ", "Выбран: ") + (data["expected"] or "system"),
            self.tr_text("Observed: ", "Обнаружены: ") + (", ".join(data["observed"]) or "—"),
            self.tr_text("Samples: ", "Замеры: ") + str(data["samples"]),
            self.tr_text("Latest observation: ", "Последний замер: ") +
            labels[latest.get("status", "unknown")][int(self.ru)],
            self.tr_text("Device-wide metrics (not game-only):",
                         "Общая нагрузка устройств (не только игра):"),
        ]

        def fmt(value, unit):
            return "—" if value is None else f"{value}{unit}"

        for item in latest.get("metrics", ()):
            peaks = data["peaks"].get(item["pci"], {})
            lines.append(f'{item["name"]} [{item["pci"]}]')
            lines.append(
                f'GPU {fmt(item["load"], "%")} | VRAM {fmt(item["used_mib"], " MiB")}'
                f' / {fmt(item["total_mib"], " MiB")} | {fmt(item["temperature"], " °C")}'
            )
            lines.append(self.tr_text("Peak: ", "Пик: ") +
                         f'{fmt(peaks.get("load"), "%")} | '
                         f'{fmt(peaks.get("used_mib"), " MiB")} | '
                         f'{fmt(peaks.get("temperature"), " °C")}')
        for item in latest.get("evidence", ()):
            lines.append(f'PID {item["pid"]} | {item["pci"]} | {item["source"]}')
        if latest.get("nvidia_status") not in (None, "ok", "not-applicable"):
            lines.append("nvidia-smi: " + latest["nvidia_status"])
        if data.get("error"):
            lines.append(data["error"])
        self.monitor_view.setPlainText("\n".join(lines))
        summary = [
            labels[data["status"]][int(self.ru)],
            self.tr_text("Device-wide metrics (not game-only):",
                         "Общая нагрузка устройств (не только игра):"),
        ]
        for item in latest.get("metrics", ()):
            summary.append(
                f'{item["name"]} · GPU {fmt(item["load"], "%")} · '
                f'VRAM {fmt(item["used_mib"], " MiB")} / {fmt(item["total_mib"], " MiB")} · '
                f'{fmt(item["temperature"], " °C")}'
            )
        if not latest.get("metrics"):
            summary.append(self.tr_text("No device metrics available.", "Нет показателей устройств."))
        if data.get("error"):
            summary.append(self.tr_text("Monitoring error: ", "Ошибка мониторинга: ") + data["error"])
        if latest.get("nvidia_status") not in (None, "ok", "not-applicable"):
            summary.append("nvidia-smi: " + latest["nvidia_status"])
        self.monitor_summary.setText("\n".join(summary))

    def open_monitor_report(self):
        if self.monitor_report and self.monitor_report.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.monitor_report)))

    def append_save_notice(self, message):
        self.save_messages.append(message)

    def process_started(self, pid):
        if self.operation == "launch":
            self.process_observed = True
        set_theme_role(self.status, "tertiary")
        self.status.setText(self.tr_text(
            "UMU running; gameplay not yet verified. PID ",
            "UMU запущен; работа игры ещё не подтверждена. PID ",
        ) + str(pid))

    def read_log(self):
        if self.log is None:
            return
        try:
            with self.log.open("rb") as handle:
                handle.seek(0, 2)
                handle.seek(max(0, handle.tell() - 65536))
                text = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return
        if text != self.output.toPlainText():
            self.output.setPlainText(text)
            bar = self.output.verticalScrollBar()
            bar.setValue(bar.maximum())

    def accept(self, data):
        if self.operation == "scan":
            self.runners = data
            prior = self.runner.currentData() or str(self.settings.value("proton/default", ""))
            self.runner.clear()
            for item in data:
                self.runner.addItem(f"{item.name} [{item.source}]", str(item.path))
            index = self.runner.findData(prior)
            self.runner.setCurrentIndex(index if index >= 0 else -1)
            # A navigation-triggered scan must not overwrite the last launch/diagnosis result.
            if self.log is None and self.diagnosis is None:
                set_theme_role(self.status, "secondary")
                self.status.setText(self.tr_text(
                    "Proton version selected" if self.runner.currentData() else "Select a Proton version",
                    "Версия Proton выбрана" if self.runner.currentData() else "Выбери версию Proton",
                ))
        elif self.operation == "diagnose":
            self.update_diagnosis(data)
            set_theme_role(self.status, "")
            self.status.setText(self.tr_text("Log analyzed", "Журнал проанализирован"))
        else:
            code, stopped = data
            self.clean_exit = self.process_observed and code == 0 and not stopped
            if stopped:
                set_theme_role(self.status, "")
                message = self.tr_text("Stopped by user.", "Остановлено пользователем.")
                if code is not None:
                    message += "\n" + self.tr_text("UMU exit code: ", "Код завершения UMU: ") + str(code)
                self.status.setText(message)
                return
            data = code
            set_theme_role(self.status, "" if data == 0 else "error")
            self.status.setText(self.tr_text("UMU exit code: ", "Код завершения UMU: ") + str(data)
                                + "\n" + self.tr_text(
                                    "Process ended; gameplay not verified." if data == 0 else
                                    "Nonzero exit; review launch diagnosis.",
                                    "Процесс завершён; работа игры не подтверждена." if data == 0 else
                                    "Ненулевой код; проверь диагностику запуска.",
                                ))

    def fail(self, error):
        if self.operation == "launch":
            self.clean_exit = False
        set_theme_role(self.status, "error")
        self.status.setText(self.tr_text("Error: ", "Ошибка: ") + error)

    def cancel(self):
        if self.thread is not None and self.operation == "launch":
            self.thread.requestInterruption()
            set_theme_role(self.status, "")
            self.status.setText(self.tr_text("Stopping…", "Остановка…"))

    def finished(self):
        launched = self.operation == "launch"
        clean_exit = self.clean_exit and not self.thread.isInterruptionRequested()
        self.timer.stop()
        self.read_log()
        self.thread.deleteLater()
        self.thread = None
        self.active_game_key = None
        self.render_monitor()
        self.publish_monitor_snapshot()
        self.controls()
        if self.save_messages:
            self.status.setText(self.status.text() + "\n" + "\n".join(self.save_messages))
            self.save_messages.clear()
        self.session_changed.emit()
        if launched:
            self.launch_completed.emit(clean_exit and not self.close_when_done)
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)

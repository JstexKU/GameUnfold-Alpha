"""Content analysis page, with one background scanner and bounded result history."""
import json
import re
import sqlite3
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gameunfold.downloads.analysis import scan
from gameunfold.downloads.candidates import suggested_candidate
from gameunfold.downloads.extract import extract
from gameunfold.hardware.probe import discover as discover_hardware
from gameunfold.library.installed import (
    adopt,
    list_installations,
    prefix_identity,
    scan_roots,
    validate_candidate,
)
from gameunfold.runners.diagnose import read_log
from gameunfold.runners.install import install, make_request
from gameunfold.runners.preflight import installation_checks
from gameunfold.runners.proton import discover, managed_root
from gameunfold.runners.recommend import recommend_new
from gameunfold.storage.paths import Paths
from gameunfold.ui.page_layout import scrollable_layout

KINDS = {
    "windows": ("Windows executable candidate", "Кандидат на запуск через Proton"),
    "linux": ("Linux executable candidate", "Кандидат на нативный запуск"),
    "installer": ("Possible installer", "Возможный установщик"),
    "archive": ("Archive", "Архив"),
    "iso": ("Disc image", "Образ диска"),
    "auxiliary": ("Auxiliary program", "Вспомогательная программа"),
    "dependency": ("Dependency", "Зависимость"),
    "backup": ("Backup file", "Резервная копия"),
    "container": ("Container", "Контейнер"),
    "unknown": ("Unknown format", "Неизвестный формат"),
    "review": ("Manual review required", "Требуется ручная проверка"),
}
ACTIONS = {
    "windows": (
        "Review candidate for library import", "Проверить кандидат для импорта в библиотеку",
    ),
    "linux": ("Review native launch candidate", "Проверить кандидат для нативного запуска"),
    "installer": (
        "Review preliminary installation plan", "Проверить предварительный план установки",
    ),
    "archive": ("Select archive for extraction", "Выбрать архив для распаковки"),
    "iso": ("Select disc image for extraction", "Выбрать образ диска для извлечения"),
    "unknown": ("No clear launch candidate", "Нет однозначного кандидата на запуск"),
    "review": ("Review mixed or incomplete results", "Проверить смешанные или неполные результаты"),
}

DETAILS_RU = {
    "MZ without complete PE header": "Неполный заголовок PE",
    "Invalid or unsupported PE offset": "Недопустимое или неподдерживаемое смещение PE",
    "MZ without PE signature": "MZ без сигнатуры PE",
    "Unsupported PE header": "Неподдерживаемый заголовок PE",
    "unknown architecture": "неизвестная архитектура",
    "PE without EXE extension": "PE без расширения EXE",
    "MSI package signature": "Сигнатура пакета MSI",
    "MSI candidate (OLE + extension)": "Кандидат MSI (OLE и расширение файла)",
    "OLE compound file": "Составной файл OLE",
    "ELF executable candidate": "Возможный исполняемый файл ELF",
    "ELF non-executable or shared object": "Неисполняемый ELF или разделяемая библиотека",
    "Incomplete ELF header": "Неполный заголовок ELF",
    "ISO 9660 signature": "Сигнатура ISO 9660",
    "Extension without recognized signature": "Расширение без распознанной сигнатуры",
}


def localize_detail(detail, ru):
    if not ru:
        return detail
    return DETAILS_RU.get(detail, detail.replace("filename heuristic", "по имени файла"))

PLAN_ACTIONS = {
    "proton_exe": (
        "Run EXE via Proton after confirmation", "Запуск EXE через Proton после подтверждения",
    ),
    "msiexec": ("MSI via msiexec in Proton prefix", "MSI через msiexec в префиксе Proton"),
    "extract_review": (
        "Review SFX extraction first", "Сначала проверить возможность распаковки SFX",
    ),
}
PLAN_REASONS = {
    "msi_root_clsid": ("MSI root storage CLSID", "CLSID корневого хранилища MSI"),
    "ole_extension": ("OLE + file extension", "OLE и расширение файла"),
    "inno_marker": ("Inno loader/data marker", "Маркер загрузчика или данных Inno"),
    "gog_marker": ("Inno with GOG branding", "Inno с маркером GOG"),
    "nsis_header": ("NSIS first header", "Заголовок NSIS"),
    "installshield_markers": ("InstallShield strings", "Строковые маркеры InstallShield"),
    "sfx_overlay": ("Archive magic in PE overlay", "Сигнатура архива после секций PE"),
    "filename": ("Filename only", "Только имя файла"),
}


def render_plan(plan, ru):
    lang = int(ru)
    evidence = plan.evidence
    confidence = ("Signature", "Сигнатура") if evidence.confidence == "signature" else (
        "Heuristic", "Предположение",
    )
    technology = evidence.technology
    if ru and technology == "Unknown EXE installer":
        technology = "Неизвестный EXE-установщик"
    arch = evidence.architecture
    if ru and arch == "unknown":
        arch = "неизвестно"
    lines = [
        ("Installation plan (preview only)", "План установки (предварительный)")[lang],
        plan.path,
        f"{technology} | {arch} | {confidence[lang]}",
        PLAN_REASONS[evidence.reason][lang],
        PLAN_ACTIONS[plan.action][lang],
        ("Working directory: ", "Рабочий каталог: ")[lang] + str(Path(plan.path).parent),
        ("Completeness not proven.", "Комплектность не доказана.")[lang],
    ]
    if plan.completeness == "incomplete_scan":
        lines.append(("Scan incomplete.", "Анализ неполный.")[lang])
    if plan.companions:
        lines.append(("Possible companion files:", "Возможные сопутствующие файлы:")[lang])
        lines.extend(plan.companions)
    if plan.missing:
        lines.append(
            ("Possible missing BIN numbers: ", "Возможные отсутствующие номера BIN: ")[lang]
            + ", ".join(map(str, plan.missing))
        )
    if plan.empty:
        lines.append(("Empty files:", "Пустые файлы:")[lang])
        lines.extend(plan.empty)
    return "\n".join(lines)


CANDIDATE_REASONS = {
    "windows_pe": ("Windows PE", "Windows PE"),
    "unity_data": ("Unity data files", "Файлы данных Unity"),
    "unreal_shipping": ("Unreal Shipping binary", "Исполняемый файл Unreal Shipping"),
    "unreal_bootstrap": ("Matching Unreal bootstrap", "Связанный загрузчик Unreal"),
    "gamemaker_data": ("Possible GameMaker data", "Возможные данные GameMaker"),
    "godot_pack": ("Matching Godot pack", "Пакет ресурсов Godot"),
    "possible_launcher": ("Possible launcher or settings", "Возможный лаунчер или настройки"),
    "size_hint": ("Size hint", "Дополнительный признак размера"),
}


def render(result, ru):
    lang = int(ru)
    lines = [
        result.root,
        ("Recommendation: ", "Рекомендация: ")[lang] + ACTIONS[result.recommendation][lang],
        ("Entries: ", "Объектов: ")[lang] + str(result.entries),
        ("Skipped: ", "Пропущено: ")[lang] + str(result.skipped),
        ("Heuristic only; no files were executed.", "Это эвристика; файлы не запускались.")[lang],
    ]
    if result.limited:
        lines.append(("Scan incomplete or cancelled.", "Анализ неполный или отменён.")[lang])
    if result.candidates:
        lines.append(("\nRanked game candidates:", "\nКандидаты на запуск:")[lang])
        for candidate in result.candidates:
            engine = candidate.engine if candidate.engine != "unknown" or not ru else "неизвестен"
            lines.append(f"{candidate.path} | {engine} | {candidate.architecture} | "
                         f"{candidate.score} | " + ", ".join(
                             CANDIDATE_REASONS[reason][lang] for reason in candidate.reasons
                         ))
    for plan in result.plans:
        lines.append("\n" + render_plan(plan, ru))
    for item in result.findings:
        detail = localize_detail(item.detail, ru)
        unit = "Б" if ru else "B"
        lines.append(f"\n{KINDS[item.kind][lang]} | {detail} | {item.size} {unit}\n{item.path}")
    return "\n".join(lines)


class ScanWorker(QThread):
    result = Signal(object)
    failed = Signal(str)

    def __init__(self, path, parent):
        super().__init__(parent)
        self.path = path

    def run(self):
        try:
            self.result.emit(scan(self.path, cancelled=self.isInterruptionRequested))
        except (OSError, ValueError, RuntimeError) as error:
            self.failed.emit(str(error))


class ExtractWorker(QThread):
    result = Signal(object)
    failed = Signal(str)
    progress = Signal(str, object, object)

    def __init__(self, sources, destination, password, parent):
        super().__init__(parent)
        self.sources = sources
        self.path = None
        self.destination = destination
        self.password = password

    def run(self):
        try:
            self.result.emit(extract(
                self.sources, self.destination, password=self.password,
                progress=self.progress.emit, cancelled=self.isInterruptionRequested,
            ))
        except (OSError, ValueError, RuntimeError, AttributeError, MemoryError) as error:
            self.failed.emit(str(error))
        finally:
            self.password = ""


class InstallWorker(QThread):
    result = Signal(object)
    failed = Signal(str)
    receipt = Signal(object)
    started_process = Signal(int)

    def __init__(self, request, preference, state, parent):
        super().__init__(parent)
        self.path = None
        self.request = request
        self.preference = preference
        self.state = state

    def run(self):
        try:
            self.result.emit(install(
                self.request, self.state, managed_root(), discover_hardware().gpus,
                self.preference, self.isInterruptionRequested, self.started_process.emit,
                self.receipt.emit,
            ))
        except (OSError, ValueError, RuntimeError) as error:
            self.failed.emit(str(error))


def volume_order(path):
    return tuple(int(part) if part.isdigit() else part.casefold()
                 for part in re.split(r"(\d+)", str(path)))


class AnalysisPage(QWidget):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings
        self.runner_removal_busy = lambda: False
        self.library = None
        self.imported = None
        self.install_state = Paths.discover().state / "installations"
        self.active_receipt = None
        self.install_result = None
        self.install_phase = None
        self.install_started_at = None
        self.install_elapsed_seconds = 0
        self.install_error = ""
        self.install_log_text = ""
        self.ru = False
        self.worker = None
        self.close_when_done = False
        self.pending = deque()
        self.install_scan_roots = ()
        self.results = []
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.source_heading = QLabel()
        self.source_heading.setObjectName("sectionHeading")
        self.result_heading = QLabel()
        self.result_heading.setObjectName("sectionHeading")
        self.result_summary = QLabel()
        self.result_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.result_summary.setWordWrap(True)
        self.choose = QPushButton()
        self.choose.setProperty("primaryAction", True)
        self.cancel_button = QPushButton()
        self.extract_button = QPushButton()
        self.install_button = QPushButton()
        self.install_button.setProperty("primaryAction", True)
        self.install_button.clicked.connect(self.choose_install)
        self.install_status = QLabel()
        self.install_status.setWordWrap(True)
        self.install_elapsed = QLabel()
        self.install_elapsed.hide()
        self.install_log_button = QPushButton()
        self.install_log_button.setEnabled(False)
        self.install_log_button.clicked.connect(self.open_install_log)
        self.receipts_button = QPushButton()
        self.reopen_button = QPushButton()
        self.reopen_button.clicked.connect(self.reopen_installation)
        self.import_button = QPushButton()
        self.import_button.clicked.connect(self.choose_import)
        self.receipts_button.clicked.connect(self.open_receipts)
        self.install_timer = QTimer(self)
        self.install_timer.setInterval(700)
        self.install_timer.timeout.connect(self.tick_installation)
        self.progress = QProgressBar()
        self.progress.hide()
        self.extract_button.clicked.connect(self.choose_archive)
        self.history = QListWidget()
        self.history.setMaximumHeight(100)
        self.history.hide()
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.choose.clicked.connect(self.choose_folder)
        self.cancel_button.clicked.connect(self.cancel)
        self.history.currentRowChanged.connect(self.show_result)
        self.page_scroll, layout = scrollable_layout(self)
        layout.addWidget(self.heading)
        layout.addWidget(self.note)
        layout.addWidget(self.source_heading)
        row = QHBoxLayout()
        row.addWidget(self.choose)
        row.addWidget(self.extract_button)
        row.addWidget(self.cancel_button)
        layout.addLayout(row)
        layout.addWidget(self.result_heading)
        layout.addWidget(self.result_summary)
        layout.addWidget(self.history)
        next_row = QHBoxLayout()
        next_row.addWidget(self.install_button)
        next_row.addWidget(self.import_button)
        layout.addLayout(next_row)
        layout.addWidget(self.install_status)
        layout.addWidget(self.install_elapsed)
        layout.addWidget(self.progress)
        self.tools_toggle = QPushButton()
        self.tools_toggle.setCheckable(True)
        layout.addWidget(self.tools_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.tools_panel = QWidget()
        tools = QVBoxLayout(self.tools_panel)
        tools.setContentsMargins(0, 0, 0, 0)
        records = QHBoxLayout()
        records.addWidget(self.reopen_button)
        records.addWidget(self.receipts_button)
        records.addWidget(self.install_log_button)
        tools.addLayout(records)
        tools.addWidget(self.output, 1)
        layout.addWidget(self.tools_panel, 1)
        layout.addStretch()
        self.tools_toggle.toggled.connect(self.set_tools_expanded)
        self.set_tools_expanded(False)
        self.set_language(False)

    def set_tools_expanded(self, expanded):
        self.tools_panel.setVisible(expanded)
        self.tools_toggle.setText(self.tr_text(
            "Hide report and tools" if expanded else "Show report and tools",
            "Скрыть отчёт и инструменты" if expanded else "Показать отчёт и инструменты",
        ))

    def operation_message(self, message):
        self.result_summary.setText(message)
        self.output.setPlainText(message)

    def operation_failed(self, message):
        self.operation_message(self.tr_text("Operation failed: ", "Ошибка операции: ") + message)
        self.tools_toggle.setChecked(True)

    def render_result_summary(self, index):
        if not 0 <= index < len(self.results):
            self.result_summary.setText(self.tr_text(
                "Choose a folder or archive to get started. No files have been checked yet.",
                "Выбери папку или архив. Файлы ещё не проверены.",
            ))
            return
        result = self.results[index]
        lines = [
            Path(result.root).name or str(result.root),
            ACTIONS[result.recommendation][int(self.ru)],
            self.tr_text("Files checked: ", "Проверено объектов: ") + str(result.entries),
        ]
        if result.limited:
            lines.append(self.tr_text("Scan incomplete or cancelled.", "Анализ неполный или отменён."))
        if result.candidates:
            lines.append(self.tr_text("Game candidates: ", "Возможных игр: ") + str(len(result.candidates)))
        if result.plans and not self.available_plans():
            lines.append(self.tr_text(
                "Review the report before installing; no confirmed installation option.",
                "Проверь отчёт перед установкой: нет подтверждённого варианта установки.",
            ))
        self.result_summary.setText("\n".join(lines))

    @property
    def busy(self):
        return self.worker is not None

    def set_language(self, ru):
        self.ru = ru
        self.heading.setText(self.tr_text("Install games", "Установка игр"))
        self.source_heading.setText(self.tr_text("1. Choose files", "1. Выбери файлы"))
        self.result_heading.setText(self.tr_text("2. Review and continue", "2. Проверь и продолжи"))
        self.set_tools_expanded(self.tools_toggle.isChecked())
        self.note.setText(
            "Только чтение. Форматы и назначения файлов определяются приблизительно. "
            "Распаковка и установка — только по запросу. Wine не является песочницей."
            if ru else "Heuristic inspection. Explicit extraction/install. Wine is not a sandbox."
        )
        self.choose.setText("Выбрать папку" if ru else "Choose folder")
        self.extract_button.setText("Распаковать архив / ISO" if ru else "Extract archive / ISO")
        self.cancel_button.setText("Отмена" if ru else "Cancel")
        self.install_button.setText("Установить…" if ru else "Install…")
        self.install_log_button.setText(self.tr_text("Last install log", "Журнал последней установки"))
        self.receipts_button.setText("Журналы установок" if ru else "Installation records")
        self.reopen_button.setText("Найти установленную игру" if ru else "Find installed game")
        self.import_button.setText("Добавить в библиотеку…" if ru else "Add to library…")
        self.update_install_controls()
        self.cancel_button.setEnabled(self.busy)
        self.show_result(self.history.currentRow())
        if self.install_phase is not None:
            self.render_install_state()

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def available_plans(self):
        index = self.history.currentRow()
        if not 0 <= index < len(self.results):
            return ()
        result = self.results[index]
        if result.limited:
            return ()
        return tuple(
            plan for plan in result.plans
            if plan.action in {"proton_exe", "msiexec"} and not plan.missing and not plan.empty
            and (plan.action != "msiexec" or plan.evidence.confidence == "signature")
        )

    def update_install_controls(self):
        self.install_button.setEnabled(bool(
            self.settings is not None and not self.busy and not self.close_when_done
            and self.available_plans()
        ))
        self.receipts_button.setEnabled(self.install_state.is_dir())
        self.install_log_button.setEnabled(self.active_receipt is not None and not self.busy)
        idle = not self.busy and not self.close_when_done
        self.reopen_button.setEnabled(idle and self.install_state.is_dir())
        index = self.history.currentRow()
        self.import_button.setEnabled(bool(
            idle and self.library is not None and 0 <= index < len(self.results)
            and self.results[index].candidates
        ))
        self.install_button.setVisible(self.install_button.isEnabled())
        self.import_button.setVisible(self.import_button.isEnabled())
        self.cancel_button.setVisible(self.busy)
        self.history.setVisible(bool(self.results))

    def reopen_installation(self):
        if self.busy or self.close_when_done:
            return
        try:
            records = list_installations(self.install_state)
            if not records:
                raise ValueError(self.tr_text(
                    "No completed installations with available prefixes.",
                    "Нет завершённых установок с доступными префиксами.",
                ))
            labels = [f"{Path(r.source).name} — {r.key}" for r in records]
            label, ok = QInputDialog.getItem(
                self, self.reopen_button.text(), self.tr_text("Installation", "Установка"),
                labels, 0, False,
            )
            if not ok or label not in labels:
                return
            roots = scan_roots(self.install_state, records[labels.index(label)].key)
            if not roots:
                raise ValueError(self.tr_text(
                    "No ordinary C: directories found.", "Не найдены обычные каталоги C:.",
                ))
            labels = [str(path) for path in roots]
            label, ok = QInputDialog.getItem(
                self, self.reopen_button.text(), self.tr_text("Scan folder", "Каталог анализа"),
                labels, 0, False,
            )
            if ok and label in labels and not self.busy:
                self.enqueue(Path(label))
        except (OSError, ValueError, RuntimeError) as error:
            self.install_failed(str(error))

    def choose_import(self):
        index = self.history.currentRow()
        if self.busy or self.close_when_done or self.library is None:
            return
        if not 0 <= index < len(self.results):
            return
        result = self.results[index]
        if not result.candidates:
            return
        suggested = suggested_candidate(result.candidates, limited=result.limited)
        labels = []
        for candidate in result.candidates:
            reasons = ", ".join(
                CANDIDATE_REASONS.get(reason, (reason, reason))[int(self.ru)]
                for reason in candidate.reasons
            )
            marker = self.tr_text("Suggested: ", "Предложено: ") if candidate == suggested else ""
            labels.append(f"{marker}{candidate.path} — {candidate.engine} | {reasons}")
        prompt = self.tr_text(
            "Review the main EXE. Ranking is heuristic; no file will be launched.",
            "Проверь основной EXE. Рейтинг эвристический; файлы не будут запущены.",
        )
        if suggested is None:
            prompt += "\n" + self.tr_text(
                "No unambiguous suggestion; compare candidates manually.",
                "Нет однозначной рекомендации; сравни кандидатов вручную.",
            )
        selected, ok = QInputDialog.getItem(
            self, self.import_button.text(), prompt, labels, 0, False,
        )
        if not ok or selected not in labels:
            return
        candidate = result.candidates[labels.index(selected)]
        path = Path(result.root) / candidate.path
        try:
            resolved_root = Path(result.root).resolve(strict=True)
            path = validate_candidate(resolved_root, candidate.path)
        except (OSError, ValueError, RuntimeError) as error:
            self.install_failed(str(error))
            return
        key = prefix_identity(path)
        title, ok = QInputDialog.getText(
            self, self.import_button.text(), self.tr_text("Game title", "Название игры"),
            text=path.stem,
        )
        if not ok or not title.strip():
            return
        prompt = self.tr_text(
            "Add this game without launching it?",
            "Добавить игру без запуска?",
        )
        if key:
            prompt += "\n" + self.tr_text(
                "Reuse the original installation prefix and Proton.",
                "Сохранить исходный префикс установки и Proton.",
            )
        else:
            prompt += "\n" + self.tr_text(
                "A separate prefix will be created on the first library launch.",
                "При первом запуске из библиотеки будет создан отдельный префикс.",
            )
        if QMessageBox.question(
            self, self.import_button.text(), prompt + f"\n{path}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        if self.busy or self.close_when_done:
            return
        try:
            if key:
                game_id = adopt(
                    self.library, self.install_state, key, path, title, managed_root(),
                )
            else:
                executable = validate_candidate(resolved_root, candidate.path)
                if prefix_identity(executable):
                    raise ValueError("Installation prefix requires a matching receipt")
                game_id = self.library.save(title, executable)
            self.install_status.setText(self.tr_text(
                "Added to library.", "Добавлено в библиотеку.",
            ))
            if self.imported:
                self.imported(game_id)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.install_failed(str(error))

    def open_receipts(self):
        if self.install_state.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.install_state)))

    def choose_install(self):
        plans = self.available_plans()
        if self.busy or self.close_when_done or self.runner_removal_busy() or not plans or self.settings is None:
            return
        result = self.results[self.history.currentRow()]
        title = self.install_button.text()
        labels = [f"{plan.path} — {plan.evidence.technology}" for plan in plans]
        selected, ok = QInputDialog.getItem(
            self, title, self.tr_text("Installer", "Установщик"), labels, 0, False,
        )
        if not ok or selected not in labels:
            return
        plan = plans[labels.index(selected)]
        try:
            raw = json.loads(str(self.settings.value("proton/custom", "[]")))
            custom = tuple(Path(p) for p in raw if isinstance(p, str) and Path(p).is_absolute())
        except (TypeError, ValueError):
            custom = ()
        runners = discover(managed_root(), custom)
        default = str(self.settings.value("proton/default", ""))
        preference = str(self.settings.value("graphics/preferred", "auto"))
        recommendation = recommend_new(runners, discover_hardware().gpus, preference, default)
        if recommendation.blocked:
            self.install_failed(self.tr_text(
                "GPU selection blocked; check Graphics: ", "Выбор GPU заблокирован; проверь графику: ",
            ) + recommendation.blocked)
            return
        if not recommendation.choices:
            self.install_failed(self.tr_text(
                "No installed Proton found. Open Proton manager.",
                "Proton не найден. Открой менеджер Proton.",
            ))
            return
        options = [
            f"{choice.name} — {choice.path} — " + (
                self.tr_text("Configured default", "Настроенная версия по умолчанию")
                if choice.reason in ("current", "default") else
                self.tr_text("Untested for this installer", "Для установщика не проверена")
            )
            for choice in recommendation.choices
        ]
        selected, ok = QInputDialog.getItem(
            self, title, self.tr_text(
                "Choose Proton; no installer-specific compatibility evidence.",
                "Выбери Proton; совместимость с установщиком не подтверждена.",
            ), options, 0, False,
        )
        if not ok or selected not in options:
            return
        runner = recommendation.choices[options.index(selected)].path
        parent = QFileDialog.getExistingDirectory(
            self, self.tr_text("Storage for new prefix", "Каталог хранения нового префикса"),
        )
        if not parent:
            return
        try:
            request = make_request(result.root, plan, runner, parent)
        except (OSError, ValueError, RuntimeError) as error:
            self.install_failed(str(error))
            return
        checks = installation_checks(
            request.runner, request.destination, discover_hardware().gpus, preference,
            source_bytes=request.identity[2],
        )
        labels = {
            "umu": "UMU Launcher", "proton": "Proton", "gpu": "GPU",
            "storage": self.tr_text("Storage", "Хранилище"),
            "vulkan": "Vulkan", "lib32": "32-bit libraries", "winetricks": "Winetricks",
            "dependencies": self.tr_text("Game dependencies", "Зависимости игры"),
        }
        statuses = {
            "ok": self.tr_text("Ready", "Готово"),
            "warning": self.tr_text("Review", "Проверить"),
            "blocked": self.tr_text("Blocked", "Заблокировано"),
        }
        report = "\n".join(
            f"{labels[item.key]}: {statuses[item.status]} {item.detail}" for item in checks
        )
        if any(item.status == "blocked" for item in checks):
            self.install_failed(report)
            return
        prompt = self.tr_text(
            "Run this installer interactively? Only run trusted software. Wine is not a sandbox. "
            "The installer may access your Linux account files and network. "
            "A new prefix will be created in the selected storage. "
            "Choose a location inside C: in the installer for automatic analysis.",
            "Запустить установщик интерактивно? Используй только доверенные программы. "
            "Wine не является песочницей. Установщик может обращаться к файлам и сети "
            "с правами твоей учётной записи Linux. В выбранном каталоге будет создан новый префикс. "
            "Для автоматического анализа выбери каталог на диске C: внутри установщика.",
        )
        prompt += "\n\n" + report
        prompt += f"\n\n{request.root / request.relative}\n{request.runner}\n{request.destination}"
        if QMessageBox.question(
            self, title, prompt, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        # Modal dialogs process events; another operation might have started meanwhile.
        if self.busy or self.close_when_done or self.runner_removal_busy():
            self.install_failed(self.tr_text("Analysis busy; try again.", "Анализ занят; повтори."))
            return
        index = self.history.currentRow()
        if (not 0 <= index < len(self.results) or self.results[index] is not result
                or str(self.settings.value("graphics/preferred", "auto")) != preference):
            self.install_failed(self.tr_text("Installation selection changed; review again.",
                                             "Параметры установки изменились; проверь заново."))
            return
        # No work is dispatched until the explicit confirmation.
        self.active_receipt = None
        self.install_result = None
        self.worker = InstallWorker(
            request, preference, self.install_state, self,
        )
        self.worker.receipt.connect(self.install_receipt)
        self.worker.started_process.connect(self.install_started)
        self.worker.result.connect(self.install_finished)
        self.worker.failed.connect(self.install_failed)
        self.worker.finished.connect(self.finished)
        self.extract_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.update_install_controls()
        self.begin_install_state()
        self.output.clear()
        self.install_timer.start()
        self.worker.start()

    def begin_install_state(self):
        self.install_phase = "preparing"
        self.install_started_at = time.monotonic()
        self.install_elapsed_seconds = 0
        self.install_error = ""
        self.install_log_text = ""
        self.progress.setRange(0, 0)
        self.progress.show()
        self.install_elapsed.show()
        self.render_install_state()

    def render_install_state(self):
        labels = {
            "preparing": ("Preparing installation…", "Подготовка установки…"),
            "running": ("Installer running — follow its window", "Установщик работает — следуй его окну"),
            "cancelling": ("Cancellation requested — waiting for process", "Отмена запрошена — ожидание процесса"),
            "exit_zero": ("Installer exited with code 0; review installed files.",
                          "Установщик завершился с кодом 0; проверь установленные файлы."),
            "failed": ("Installer returned an error.", "Установщик вернул ошибку."),
            "error": ("Installation error.", "Ошибка установки."),
            "cancelled": ("Installation cancelled.", "Установка отменена."),
        }
        message = labels[self.install_phase][int(self.ru)]
        if self.install_result is not None and self.install_result.exit_code is not None:
            message += "\n" + self.tr_text("Exit code: ", "Код завершения: ") + str(
                self.install_result.exit_code
            )
        if self.active_receipt is not None:
            message += "\n" + str(self.active_receipt)
        if self.install_error:
            message += "\n" + self.install_error
        self.install_status.setText(message)
        seconds = self.install_elapsed_seconds
        self.install_elapsed.setText(
            self.tr_text("Elapsed: ", "Прошло: ") + f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
        )

    def tick_installation(self):
        if self.install_started_at is not None:
            self.install_elapsed_seconds = int(time.monotonic() - self.install_started_at)
            self.render_install_state()
        self.read_install_log()

    def finish_install_state(self):
        if self.install_started_at is not None:
            self.install_elapsed_seconds = int(time.monotonic() - self.install_started_at)
            self.install_started_at = None
        self.progress.hide()
        self.render_install_state()

    def install_receipt(self, path):
        self.active_receipt = path
        self.update_install_controls()

    def install_started(self, _pid):
        if self.install_phase != "cancelling":
            self.install_phase = "running"
        self.render_install_state()

    def read_install_log(self):
        if self.active_receipt is None:
            return
        path = self.active_receipt.parent / "install.log"
        if path.is_file():
            try:
                text, _ = read_log(path)
            except (OSError, ValueError):
                return
            text = text[-64_000:]
            if text == self.install_log_text:
                return
            self.install_log_text = text
            self.show_install_log()

    def open_install_log(self):
        self.tools_toggle.setChecked(True)
        self.show_install_log()

    def show_install_log(self):
        self.output.setPlainText(self.install_log_text or self.tr_text(
            "No installation log available.", "Журнал установки пока недоступен.",
        ))
        self.output.verticalScrollBar().setValue(self.output.verticalScrollBar().maximum())

    def install_finished(self, result):
        self.install_result = result
        self.install_phase = result.status
        self.install_error = result.error
        self.active_receipt = result.receipt
        self.finish_install_state()
        self.read_install_log()
        if result.status == "exit_zero" and not self.close_when_done:
            self.install_scan_roots = tuple(str(root) for root in result.roots[:32 - len(self.pending)])
            self.pending.extendleft(reversed(tuple(map(Path, self.install_scan_roots))))

    def install_failed(self, error):
        if isinstance(self.worker, InstallWorker):
            self.install_phase = "error"
            self.install_error = error
            self.finish_install_state()
        else:
            self.install_status.setText(
                self.tr_text("Installation error: ", "Ошибка установки: ") + error,
            )

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, self.choose.text())
        if path:
            self.enqueue(Path(path))

    def choose_archive(self, *, initial=None):
        if self.busy or self.close_when_done:
            return
        index = self.history.currentRow()
        start = initial or (self.results[index].root if 0 <= index < len(self.results) else "")
        sources, _ = QFileDialog.getOpenFileNames(
            self, self.extract_button.text(), start, "All files (*)",
        )
        if not sources:
            return
        sources = sorted(sources, key=volume_order)
        if len(sources) > 1:
            answer = QMessageBox.question(
                self, self.extract_button.text(),
                ("Тома одного архива в таком порядке?\n" if self.ru else
                 "Volumes of one archive in this order?\n") + "\n".join(sources),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        parent = QFileDialog.getExistingDirectory(
            self, "Каталог назначения" if self.ru else "Destination folder",
        )
        if not parent:
            return
        password, ok = QInputDialog.getText(
            self, self.extract_button.text(),
            "Пароль (если нет — оставь пустым)" if self.ru else "Password (blank if none)",
            QLineEdit.EchoMode.Password,
        )
        if not ok:
            return
        if self.busy or self.close_when_done:
            return
        self.worker = ExtractWorker(sources, parent, password, self)
        self.worker.result.connect(self.extracted)
        self.worker.failed.connect(self.operation_failed)
        self.worker.progress.connect(self.extract_progress)
        self.worker.finished.connect(self.finished)
        self.extract_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.update_install_controls()
        self.progress.setRange(0, 0)
        self.progress.show()
        self.operation_message(self.tr_text("Inspecting archive…", "Проверка архива…"))
        self.worker.start()

    def extract_progress(self, phase, done, total):
        if phase == "inspect":
            self.progress.setRange(0, 0)
            self.operation_message(
                f"Проверено объектов: {done}" if self.ru else f"Inspected entries: {done}"
            )
        else:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(done * 1000 / total) if total else 1000)
            self.operation_message(
                f"Распаковка: {done} / {total} Б" if self.ru else f"Extracting: {done} / {total} B"
            )

    def extracted(self, path):
        self.operation_message(self.tr_text("Extracted: ", "Распаковано: ") + str(path))
        if not self.close_when_done:
            self.pending.appendleft(path)

    def enqueue(self, path):
        if self.close_when_done:
            return False
        if len(self.pending) >= 32:
            return False
        path = Path(path)
        if path in self.pending or (self.worker and self.worker.path == path):
            return True
        self.pending.append(path)
        self.start_next()
        return True

    def start_next(self):
        if self.busy or not self.pending or self.close_when_done:
            return
        self.worker = ScanWorker(self.pending.popleft(), self)
        self.extract_button.setEnabled(False)
        self.update_install_controls()
        self.worker.result.connect(self.accept_result)
        self.worker.failed.connect(self.operation_failed)
        self.worker.finished.connect(self.finished)
        self.cancel_button.setEnabled(True)
        self.operation_message(self.tr_text("Scanning…", "Анализ…"))
        self.worker.start()

    def accept_result(self, result):
        index = next((i for i, old in enumerate(self.results) if old.root == result.root), -1)
        if index >= 0:
            self.results[index] = result
        else:
            self.results.append(result)
            self.history.addItem(result.root)
            if len(self.results) > 30:
                self.results.pop(0)
                self.history.takeItem(0)
            index = len(self.results) - 1
        if result.root in self.install_scan_roots:
            completed = {item.root: i for i, item in enumerate(self.results) if item.candidates}
            index = next((completed[root] for root in self.install_scan_roots if root in completed), index)
        self.history.setCurrentRow(index)
        self.show_result(index)

    def show_result(self, index):
        self.update_install_controls()
        if isinstance(self.worker, InstallWorker):
            return
        self.render_result_summary(index)
        if 0 <= index < len(self.results):
            self.output.setPlainText(render(self.results[index], self.ru))

    def cancel(self):
        self.pending.clear()
        if self.worker is not None:
            if isinstance(self.worker, InstallWorker) and self.install_started_at is not None:
                self.install_phase = "cancelling"
                self.render_install_state()
                self.cancel_button.setEnabled(False)
            self.worker.requestInterruption()

    def finished(self):
        worker = self.worker
        self.worker = None
        self.install_timer.stop()
        worker.deleteLater()
        self.cancel_button.setEnabled(False)
        self.extract_button.setEnabled(True)
        self.update_install_controls()
        self.progress.hide()
        if self.close_when_done:
            self.window().close()
        else:
            if not self.pending:
                self.install_scan_roots = ()
            self.start_next()

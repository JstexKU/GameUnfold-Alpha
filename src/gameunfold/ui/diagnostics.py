"""Qt diagnostics page; hardware probes run outside the GUI thread."""
import logging

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QWidget,
)

from gameunfold.hardware.diagnostics import Diagnostics, discover_diagnostics
from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.ui.page_layout import scrollable_layout

logger = logging.getLogger(__name__)


FEATURES = {
    "umu": ("Windows games (UMU)", "Windows-игры (UMU)", "umu-launcher"),
    "torrent": ("Torrent downloads", "Торрент-загрузки", "libtorrent-rasterbar"),
    "archive": ("Archive extraction", "Распаковка архивов", "libarchive"),
    "gamemode": ("GameMode (optional)", "GameMode (необязательно)", "gamemode"),
    "mangohud": ("MangoHud (optional)", "MangoHud (необязательно)", "mangohud"),
    "isolation": ("Process isolation (optional)", "Изоляция процессов (необязательно)", "bubblewrap"),
    "controller": ("Direct controller input (optional)", "Прямой ввод геймпада (необязательно)", "sdl2-compat"),
}


def format_readiness(data, ru, *, details=False):
    sandboxed = is_flatpak()
    if not data and not sandboxed:
        return "Components not checked" if not ru else "Компоненты не проверены"
    labels = {
        "found": ("Component detected", "Компонент обнаружен"),
        "missing": ("Unavailable", "Недоступно"),
        "error": ("Not verified", "Не подтверждено"),
    }
    lines = []
    if sandboxed:
        lines.append(
            "Flatpak: checks apply only inside the sandbox. Host game tools are not exposed. "
            "Bundled UMU uses private app data. Use a native package or AppImage for host Steam; "
            "external game folders need explicit access."
            if not ru else
            "Flatpak: проверяется только песочница. Системные игровые утилиты недоступны. "
            "Встроенный UMU использует приватные данные. Для системного Steam используйте нативный пакет или AppImage; "
            "для внешних каталогов игр нужен отдельный доступ."
        )
    for check in data:
        en, local, package = FEATURES[check.key]
        status = labels[check.status][int(ru)]
        lines.append(f"{local if ru else en}: {status}")
        if check.status != "found" and not sandboxed:
            prefix = "Arch/CachyOS — проверьте пакет" if ru else "Arch/CachyOS — check package"
            lines.append(f"  {prefix}: {package}")
        if details and check.detail:
            lines.append("  " + check.detail)
    lines.append(
        "Проверка компонентов, не совместимости игр. Установка не выполняется."
        if ru else "Component checks only, not game compatibility. Nothing is installed."
    )
    return "\n".join(lines)


def format_diagnostics(data: Diagnostics, ru: bool) -> str:
    states = {
        "ok": ("OK", "Успешно"),
        "missing": ("Tool not installed", "Утилита не установлена"),
        "error": ("Error", "Ошибка"),
        "timeout": ("Timeout", "Тайм-аут"),
    }
    unknown = "Не определено" if ru else "Unknown"

    def status(result):
        return states[result.status][int(ru)]

    lines = [f"NVIDIA (nvidia-smi): {status(data.nvidia)}"]
    for gpu in data.nvidia_devices:
        memory = f"{gpu.memory_mib} MiB" if gpu.memory_mib is not None else unknown
        lines.append(f"  {gpu.name} [{gpu.pci}] | {gpu.driver} | VRAM: {memory}")
    if data.nvidia.status == "error":
        lines.append(data.nvidia.output)
    lines += ["", f"Vulkan: {status(data.vulkan)}"]
    lines.append(f"Instance API: {data.vulkan_instance or unknown}")
    for gpu in data.vulkan_devices:
        lines.append(f"  {gpu.name} | API: {gpu.api or unknown}")
        lines.append(f"  {gpu.kind or unknown} | {gpu.driver or unknown}")
    if data.vulkan.status == "error":
        lines.append(data.vulkan.output)
    lines += ["", f"OpenGL / GLX: {status(data.opengl)}"]
    if data.opengl.status in ("ok", "error"):
        lines.append(data.opengl.output.strip())
    lines += ["", "32-bit libraries (ELF check only)" if not ru else
              "32-битные библиотеки (только проверка ELF)"]
    for name in ("libvulkan.so.1", "libGL.so.1", "libGLX.so.0", "libEGL.so.1"):
        present = name in data.libraries_32
        label = ("Found" if present else "Not found in scanned paths") if not ru else (
            "Найдена" if present else "Не найдена в проверенных каталогах"
        )
        lines.append(f"  {name}: {label}")
    lines += ["", "Game tools" if not ru else "Игровые компоненты"]
    for name, path in data.tools.items():
        lines.append(f"  {name}: {path or states['missing'][int(ru)]}")
    lines += ["", "Feature prerequisites" if not ru else "Компоненты функций",
              format_readiness(data.readiness, ru, details=True)]
    lines += ["", "Availability is not a compatibility test." if not ru else
              "Наличие компонентов не гарантирует совместимость."]
    return "\n".join(lines)


class DiagnosticsThread(QThread):
    data_ready = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.data_ready.emit(discover_diagnostics())
        except (OSError, RuntimeError, ValueError) as error:
            logger.exception("Diagnostics failed")
            self.failed.emit(str(error))


class DiagnosticsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.ru = False
        self.thread = None
        self.snapshot = None
        self.error = None
        self.close_when_done = False
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.button = QPushButton()
        self.button.setProperty("primaryAction", True)
        self.button.clicked.connect(self.refresh)
        self.details_toggle = QPushButton()
        self.details_toggle.setCheckable(True)
        self.copy_button = QPushButton()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.readiness_heading = QLabel()
        self.readiness_heading.setStyleSheet("font-weight: bold")
        self.readiness_summary = QLabel()
        self.readiness_summary.setWordWrap(True)
        self.readiness_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.heading)
        actions = QHBoxLayout()
        for button in (self.button, self.details_toggle, self.copy_button):
            actions.addWidget(button)
        layout.addLayout(actions)
        layout.addWidget(self.summary)
        layout.addWidget(self.readiness_heading)
        layout.addWidget(self.readiness_summary)
        layout.addWidget(self.output, 1)
        layout.addStretch()
        self.details_toggle.toggled.connect(self.set_details_expanded)
        self.copy_button.clicked.connect(self.copy_report)
        self.render()

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_details_expanded(self, expanded):
        self.output.setVisible(expanded)
        self.details_toggle.setText(self.tr_text(
            "Hide technical report" if expanded else "Technical report",
            "Скрыть технический отчёт" if expanded else "Технический отчёт",
        ))

    def copy_report(self):
        if self.snapshot is not None:
            QApplication.clipboard().setText(format_diagnostics(self.snapshot, self.ru))

    def render_summary(self):
        if self.error or self.snapshot is None:
            self.summary.setText(self.output.toPlainText())
            return
        data = self.snapshot
        states = {
            "ok": ("Check completed", "Проверка выполнена"),
            "missing": ("Utility not installed", "Утилита не установлена"),
            "error": ("Check failed", "Ошибка проверки"),
            "timeout": ("Timed out", "Время проверки истекло"),
        }
        lines = []
        for name, result in (("Vulkan", data.vulkan), ("OpenGL / GLX", data.opengl),
                             ("NVIDIA (nvidia-smi)", data.nvidia)):
            lines.append(f"{name}: " + self.tr_text(*states[result.status]))
        if data.vulkan_devices:
            lines.append(self.tr_text("Vulkan devices: ", "Устройства Vulkan: ")
                         + ", ".join(gpu.name for gpu in data.vulkan_devices))
        if data.vulkan_instance:
            lines.append("Vulkan API: " + data.vulkan_instance)
        for gpu in data.nvidia_devices:
            memory = f"{gpu.memory_mib} MiB" if gpu.memory_mib is not None else "—"
            lines.append(f"{gpu.name} · VRAM: {memory}")
        lines.append(self.tr_text("32-bit libraries found: ", "Найдено 32-битных библиотек: ")
                     + f"{len(data.libraries_32)} / 4")
        lines.append("UMU: " + self.tr_text("Found" if data.tools.get("umu-run") else "Unavailable",
                                          "Найден" if data.tools.get("umu-run") else "Недоступен"))
        lines.append(self.tr_text(
            "Other tools are optional depending on the game and launch method. "
            "These checks do not prove game compatibility.",
            "Необходимость других утилит зависит от игры и способа запуска. "
            "Эти проверки не доказывают совместимость игр.",
        ))
        self.summary.setText("\n".join(lines))

    @property
    def busy(self):
        return self.thread is not None

    def set_language(self, ru):
        self.ru = ru
        self.render()

    def refresh(self):
        if self.busy or self.close_when_done:
            return
        self.error = None
        self.snapshot = None
        self.thread = DiagnosticsThread(self)
        self.thread.data_ready.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished)
        self.render()
        self.thread.start()

    def accept(self, data):
        self.snapshot = data
        self.render()

    def fail(self, error):
        self.error = error
        self.render()

    def finished(self):
        self.thread.deleteLater()
        self.thread = None
        self.render()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)

    def render(self):
        self.heading.setText("Диагностика" if self.ru else "Diagnostics")
        self.button.setText("Проверить" if self.ru else "Scan")
        self.button.setEnabled(not self.busy and not self.close_when_done)
        self.copy_button.setText(self.tr_text("Copy report", "Копировать отчёт"))
        self.copy_button.setEnabled(self.snapshot is not None and not self.busy)
        self.set_details_expanded(self.details_toggle.isChecked())
        if self.error:
            self.output.setPlainText(("Ошибка: " if self.ru else "Error: ") + self.error)
        elif self.snapshot is not None:
            self.output.setPlainText(format_diagnostics(self.snapshot, self.ru))
        elif self.busy:
            self.output.setPlainText("Проверка…" if self.ru else "Scanning…")
        else:
            self.output.setPlainText("Нажмите «Проверить»." if self.ru else "Press Scan.")
        self.render_summary()
        self.readiness_heading.setText(self.tr_text("Feature prerequisites", "Компоненты функций"))
        self.readiness_summary.setText(format_readiness(
            self.snapshot.readiness if self.snapshot is not None else (), self.ru,
        ))

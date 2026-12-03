import logging

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gameunfold.hardware.probe import Hardware, discover, with_nvidia_vram
from gameunfold.ui.page_layout import scrollable_layout

logger = logging.getLogger(__name__)


class ProbeThread(QThread):
    data_ready = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.data_ready.emit(with_nvidia_vram(discover()))
        except (OSError, RuntimeError, ValueError) as error:
            logger.exception("Hardware discovery failed")
            self.failed.emit(str(error))


class HardwarePage(QWidget):
    snapshot_changed = Signal(object, bool)

    def __init__(self):
        super().__init__()
        self.ru = False
        self.thread = None
        self.snapshot = None
        self.error = None
        self.monitor_data = None
        self.monitor_active = False
        self.close_when_done = False
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.button = QPushButton()
        self.button.setProperty("primaryAction", True)
        self.button.clicked.connect(self.refresh)
        self.details_toggle = QPushButton()
        self.details_toggle.setCheckable(True)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.heading)
        row = QHBoxLayout()
        row.addWidget(self.button)
        row.addWidget(self.details_toggle)
        row.addStretch()
        layout.addLayout(row)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.cards = []
        for _ in range(3):
            frame = QFrame()
            frame.setObjectName("dashboardPanel")
            column = QVBoxLayout(frame)
            title = QLabel()
            title.setObjectName("sectionHeading")
            value = QLabel()
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setWordWrap(True)
            column.addWidget(title)
            column.addWidget(value)
            layout.addWidget(frame)
            self.cards.append((frame, title, value))
        self.monitor_heading = QLabel()
        self.monitor_heading.setObjectName("sectionHeading")
        self.monitor_summary = QLabel()
        self.monitor_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.monitor_summary.setWordWrap(True)
        layout.addWidget(self.monitor_heading)
        layout.addWidget(self.monitor_summary)
        layout.addWidget(self.output, 1)
        layout.addStretch()
        self.details_toggle.toggled.connect(self.set_details_expanded)
        self.render()

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_details_expanded(self, expanded):
        self.output.setVisible(expanded)
        self.details_toggle.setText(self.tr_text(
            "Hide technical report" if expanded else "Technical report",
            "Скрыть технический отчёт" if expanded else "Технический отчёт",
        ))

    def set_gpu(self, data, active=False):
        self.monitor_data = data
        self.monitor_active = active
        self.render_monitor()

    def render_monitor(self):
        self.monitor_heading.setText(self.tr_text("GPU monitoring", "Мониторинг GPU"))
        data = self.monitor_data or {}
        latest = data.get("latest") or {}
        if self.monitor_active and "history" not in data:
            heading = self.tr_text("Launch active · latest sample", "Запуск выполняется · последний замер")
        elif data:
            heading = self.tr_text("Last launch · latest sample", "Последний запуск · последний замер")
        else:
            heading = self.tr_text("No launch measurements yet.", "Замеров запуска пока нет.")
        lines = [heading]
        if data.get("error"):
            lines.append(self.tr_text("Monitoring error: ", "Ошибка мониторинга: ") + str(data["error"]))
        metrics = latest.get("metrics") or ()
        if metrics:
            lines.append(self.tr_text("Whole-device readings, not game-only.",
                                      "Показатели всего устройства, не только игры."))
        elif data or self.monitor_active:
            lines.append(self.tr_text("No device metrics available.", "Нет показателей устройств."))

        def fmt(value, unit):
            return "—" if value is None else f"{value}{unit}"

        for item in metrics:
            lines.append(
                f'{item.get("name") or "GPU"} · GPU {fmt(item.get("load"), "%")} · '
                f'VRAM {fmt(item.get("used_mib"), " MiB")} / {fmt(item.get("total_mib"), " MiB")} · '
                f'{fmt(item.get("temperature"), " °C")}'
            )
        self.monitor_summary.setText("\n".join(lines))

    def render_cards(self):
        data = self.snapshot
        unknown = self.tr_text("Unknown", "Не определено")

        def gib(value):
            return f"{value / 1024**3:.2f} GiB" if value is not None else unknown

        if self.error:
            message = self.tr_text("Refresh failed: ", "Ошибка обновления: ") + self.error
            if data is not None:
                message += "\n" + self.tr_text("Previous snapshot retained.", "Прежний снимок сохранён.")
        elif self.busy:
            message = self.tr_text("Detecting…", "Проверка…")
        elif data is None:
            message = self.tr_text("Refresh to detect your hardware.", "Обнови данные оборудования.")
        else:
            message = self.tr_text("Last hardware snapshot", "Последний снимок оборудования")
        self.summary.setText(message)
        for frame, _, _ in self.cards:
            frame.setVisible(data is not None)
        if data is None:
            return
        _, title, value = self.cards[0]
        title.setText(self.tr_text("Processor", "Процессор"))
        value.setText((data.cpu or unknown) + "\n" + self.tr_text("Cores: ", "Ядер: ")
                      + str(data.physical_cores if data.physical_cores is not None else unknown)
                      + self.tr_text(" · Threads: ", " · Потоков: ")
                      + str(data.logical_cpus if data.logical_cpus is not None else unknown))
        _, title, value = self.cards[1]
        title.setText(self.tr_text("Memory", "Оперативная память"))
        value.setText(self.tr_text("Total: ", "Всего: ") + gib(data.memory_total)
                      + self.tr_text(" · Available: ", " · Доступно: ") + gib(data.memory_available))
        _, title, value = self.cards[2]
        title.setText(self.tr_text("Graphics adapters", "Видеокарты"))
        value.setText("\n".join(
            f"{gpu.name} · VRAM: {gib(gpu.vram_bytes)} · "
            + (self.tr_text("Shared system memory · ", "Общая системная память · ")
               if gpu.kind == "integrated" else "")
            + (f"GTT: {gib(gpu.gtt_bytes)} · " if gpu.gtt_bytes is not None else "")
            + self.tr_text("Driver: ", "Драйвер: ") + (gpu.driver or unknown)
            for gpu in data.gpus
        ) or self.tr_text("No adapters detected.", "Видеокарты не обнаружены."))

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
        self.thread = ProbeThread(self)
        self.thread.data_ready.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished)
        self.render()
        self.thread.start()

    def accept(self, data):
        self.snapshot = data
        self.render()
        self.snapshot_changed.emit(data, False)

    def fail(self, error):
        self.error = error
        self.render()
        self.snapshot_changed.emit(None, True)

    def finished(self):
        self.thread.deleteLater()
        self.thread = None
        self.render()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)

    def render(self):
        self.heading.setText("Оборудование" if self.ru else "Hardware")
        self.button.setText("Обновить" if self.ru else "Refresh")
        self.button.setEnabled(not self.busy and not self.close_when_done)
        self.set_details_expanded(self.details_toggle.isChecked())
        self.render_cards()
        self.render_monitor()
        if self.error:
            self.output.setPlainText(
                ("Ошибка: " if self.ru else "Error: ") + self.error
                + ("\n\n" + format_hardware(self.snapshot, self.ru) if self.snapshot else "")
            )
        elif self.snapshot is not None:
            self.output.setPlainText(format_hardware(self.snapshot, self.ru))
        elif self.busy:
            self.output.setPlainText("Проверка…" if self.ru else "Detecting…")
        else:
            self.output.setPlainText("Нажмите «Обновить»." if self.ru else "Press Refresh.")


def format_hardware(data: Hardware, ru: bool) -> str:
    unknown = "Не определено" if ru else "Unknown"

    def line(en, russian, value):
        return f"{russian if ru else en}: {value if value is not None else unknown}"

    def gib(value):
        return f"{value / 1024**3:.2f} GiB" if value is not None else None

    lines = [
        line("CPU", "Процессор", data.cpu),
        line("Physical cores", "Физические ядра", data.physical_cores),
        line("Logical CPUs", "Логические CPU", data.logical_cpus),
        line("RAM total", "ОЗУ всего", gib(data.memory_total)),
        line("RAM available", "ОЗУ доступно", gib(data.memory_available)),
        line("Distribution", "Дистрибутив", data.distro),
        line("Kernel", "Ядро", data.kernel),
        line("Session", "Сессия", data.session),
        line("Desktop", "Рабочий стол", data.desktop),
        "",
        "Графические адаптеры (PCI)" if ru else "Graphics adapters (PCI)",
    ]
    if not data.gpus:
        lines.append("Не обнаружены" if ru else "None detected")
    kinds = {
        "integrated": ("Integrated (heuristic)", "Встроенная (эвристика)"),
        "discrete": ("Discrete (heuristic)", "Дискретная (эвристика)"),
        "unknown": ("Unknown", "Не определено"),
    }
    for gpu in data.gpus:
        lines.extend([
            "", gpu.name,
            line("PCI address", "PCI-адрес", gpu.pci),
            line("Type", "Тип", kinds[gpu.kind][int(ru)]),
            line("Driver", "Драйвер", gpu.driver),
            line("VRAM (reported by kernel/driver)", "VRAM (по данным ядра/драйвера)", gib(gpu.vram_bytes)),
            line("Boot VGA", "Boot VGA", str(gpu.boot_vga) if gpu.boot_vga is not None else None),
        ])
        if gpu.kind == "integrated":
            lines.append(line("Memory model", "Модель памяти",
                              "Общая системная память; VRAM не отражает весь доступный объём."
                              if ru else "Shared system memory; VRAM is not the full usable capacity."))
        if gpu.gtt_bytes is not None:
            lines.append(line("GTT (driver-reported, not guaranteed free memory)",
                              "GTT (по данным драйвера, не гарантированно свободная память)",
                              gib(gpu.gtt_bytes)))
    return "\n".join(lines)

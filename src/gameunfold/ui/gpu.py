"""GPU preferences and isolated synthetic preview."""
import json
from dataclasses import asdict

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gameunfold.graphics.selection import plan_gpu
from gameunfold.graphics.simulation import SCENARIOS
from gameunfold.ui.hardware import ProbeThread
from gameunfold.ui.page_layout import scrollable_layout

REASONS = {
    "system": ("System default; inherited environment retained.",
               "Выбор системы; окружение сохраняется."),
    "single": ("Single GPU; no offload variables required.",
               "Один GPU; параметры переключения не нужны."),
    "offload": ("Offload requested; actual rendering is not verified.",
                "Запрошено переключение; фактический рендеринг не проверен."),
    "no_gpu": ("No usable GPU detected.", "Рабочий GPU не обнаружен."),
    "multiple_discrete": ("Multiple discrete GPUs; select one manually.",
                          "Несколько дискретных GPU; выберите вручную."),
    "ambiguous": ("GPU types are ambiguous; select manually.",
                  "Типы GPU неоднозначны; выберите вручную."),
    "missing_selection": ("Saved GPU unavailable; select again.",
                          "Сохранённый GPU недоступен; выберите заново."),
    "no_driver": ("GPU driver unavailable.", "Драйвер GPU недоступен."),
    "invalid_pci": ("Invalid PCI address.", "Некорректный PCI-адрес."),
    "multiple_nvidia": ("Exact NVIDIA GPU selection not supported yet.",
                        "Точный выбор одного из NVIDIA GPU пока не поддерживается."),
    "unsupported_driver": ("Offload method unknown for this driver.",
                           "Метод переключения для этого драйвера неизвестен."),
}
SCENARIO_NAMES = {
    "real": ("Real hardware", "Реальное оборудование"),
    "intel_nvidia": ("Intel + NVIDIA", "Intel + NVIDIA"),
    "amd_nvidia": ("AMD + NVIDIA", "AMD + NVIDIA"),
    "amd_amd": ("AMD + AMD", "AMD + AMD"),
    "intel_arc": ("Intel + Intel Arc", "Intel + Intel Arc"),
    "igpu": ("Integrated only", "Только встроенная"),
    "dual_discrete": ("Two discrete GPUs", "Два дискретных GPU"),
    "dual_nvidia": ("Two NVIDIA GPUs", "Два NVIDIA GPU"),
    "unknown": ("Unknown / no driver", "Неизвестная / без драйвера"),
}


class GPUPage(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.ru = False
        self.thread = None
        self.close_when_done = False
        self.gpus = ()
        self.loaded = False
        self.error = None
        self.preview_choice = "auto"
        self.report = None
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.mode_label = QLabel()
        self.mode = QComboBox()
        for key in SCENARIO_NAMES:
            self.mode.addItem(key, key)
        self.refresh_button = QPushButton()
        self.choice_label = QLabel()
        self.choice = QComboBox()
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.copy_button = QPushButton()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.developer_toggle = QPushButton()
        self.developer_toggle.setCheckable(True)
        self.developer_panel = QWidget()
        developer = QVBoxLayout(self.developer_panel)
        developer.setContentsMargins(0, 0, 0, 0)
        developer.addWidget(self.mode_label)
        developer.addWidget(self.mode)
        self.details_toggle = QPushButton()
        self.details_toggle.setCheckable(True)
        layout.addWidget(self.heading)
        layout.addWidget(self.refresh_button)
        layout.addWidget(self.developer_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.developer_panel)
        layout.addWidget(self.choice_label)
        layout.addWidget(self.choice)
        layout.addWidget(self.summary)
        actions = QHBoxLayout()
        actions.addWidget(self.details_toggle)
        actions.addWidget(self.copy_button)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addWidget(self.output, 1)
        layout.addStretch()
        self.developer_toggle.toggled.connect(self.set_developer_expanded)
        self.details_toggle.toggled.connect(self.set_details_expanded)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.choice.currentIndexChanged.connect(self.choice_changed)
        self.refresh_button.clicked.connect(self.refresh)
        self.copy_button.clicked.connect(self.copy_report)
        self.set_language(False)

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def set_developer_expanded(self, expanded):
        if not expanded and self.simulated:
            self.mode.setCurrentIndex(self.mode.findData("real"))
        self.developer_panel.setVisible(expanded)
        self.developer_toggle.setText(self.tr_text(
            "Close developer mode" if expanded else "Developer mode",
            "Закрыть режим разработчика" if expanded else "Режим разработчика",
        ))

    def set_details_expanded(self, expanded):
        self.output.setVisible(expanded)
        self.details_toggle.setText(self.tr_text(
            "Hide technical report" if expanded else "Technical report",
            "Скрыть технический отчёт" if expanded else "Технический отчёт",
        ))

    @property
    def busy(self):
        return self.thread is not None

    @property
    def simulated(self):
        return self.mode.currentData() != "real"

    def set_language(self, ru):
        self.ru = ru
        self.heading.setText("Графика" if ru else "Graphics")
        self.mode_label.setText("Конфигурация (режим разработчика)" if ru else
                                "Configuration (developer mode)")
        self.choice_label.setText("Предпочтительный GPU" if ru else "Preferred GPU")
        self.refresh_button.setText("Обновить оборудование" if ru else "Refresh hardware")
        self.copy_button.setText("Копировать отчёт JSON" if ru else "Copy JSON report")
        for i, key in enumerate(SCENARIO_NAMES):
            self.mode.setItemText(i, SCENARIO_NAMES[key][int(ru)])
        self.set_developer_expanded(self.developer_toggle.isChecked())
        self.set_details_expanded(self.details_toggle.isChecked())
        self.populate()

    def mode_changed(self):
        if self.simulated:
            self.developer_toggle.setChecked(True)
        self.preview_choice = "auto"
        self.populate()
        if not self.simulated and not self.loaded:
            self.refresh()

    def devices(self):
        return SCENARIOS[self.mode.currentData()] if self.simulated else self.gpus

    def populate(self):
        ru = self.ru
        preferred = self.preview_choice if self.simulated else str(
            self.settings.value("graphics/preferred", "auto")
        )
        self.choice.blockSignals(True)
        self.choice.clear()
        self.choice.addItem("Автоматически" if ru else "Automatic", "auto")
        self.choice.addItem("Выбор системы" if ru else "System default", "system")
        devices = self.devices()
        for gpu in devices:
            name = gpu.name
            if sum(item.name == name for item in devices) > 1:
                name += f" [{gpu.pci}]"
            self.choice.addItem(name, gpu.pci)
        if self.choice.findData(preferred) < 0:
            self.choice.addItem(("Недоступен: " if ru else "Unavailable: ") + preferred, preferred)
        self.choice.setCurrentIndex(self.choice.findData(preferred))
        self.choice.blockSignals(False)
        self.render()

    def choice_changed(self):
        if self.simulated:
            self.preview_choice = self.choice.currentData()
        else:
            self.settings.setValue("graphics/preferred", self.choice.currentData())
            self.settings.sync()
        self.render()

    def refresh(self):
        if self.busy or self.simulated or self.close_when_done:
            return
        self.error = None
        self.loaded = False
        self.thread = ProbeThread(self)
        self.thread.data_ready.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.finished.connect(self.finished)
        self.render()
        self.thread.start()

    def accept(self, snapshot):
        self.gpus = snapshot.gpus
        self.loaded = True
        self.populate()

    def fail(self, error):
        self.error = error
        self.loaded = False
        self.gpus = ()
        self.populate()

    def finished(self):
        self.thread.deleteLater()
        self.thread = None
        self.render()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)

    def render(self):
        ru = self.ru
        self.refresh_button.setEnabled(not self.busy and not self.simulated and not self.close_when_done)
        self.refresh_button.setVisible(not self.simulated)
        self.choice.setEnabled(self.simulated or self.loaded)
        self.report = None
        self.copy_button.setEnabled(False)
        if not self.simulated and not self.loaded:
            message = self.error or self.tr_text(
                "Detecting hardware…" if self.busy else "Refresh to detect graphics adapters.",
                "Проверка оборудования…" if self.busy else "Обнови данные видеокарт.",
            )
            self.output.setPlainText(message)
            self.summary.setText(message)
            return
        plan = plan_gpu(self.devices(), self.choice.currentData(), simulated=self.simulated)
        lines = []
        if self.simulated:
            lines.append("СИМУЛЯЦИЯ — только просмотр" if ru else "SIMULATION — preview only")
        lines.extend([
            ("Выбранный GPU: " if ru else "Selected GPU: ") + (
                plan.gpu.name if plan.gpu else ("Нет" if ru else "None")
            ),
            REASONS[plan.reason][int(ru)],
            "",
            "GPU:", *[
                f"  {g.name} | {g.pci} | {g.kind} | {g.driver or '-'}" for g in self.devices()
            ],
            "",
            "Параметры процесса:" if ru else "Process environment:",
            *[f"{k}={v}" for k, v in plan.variables.items()],
        ])
        if not plan.variables:
            lines.append("Нет дополнительных параметров" if ru else "No additional variables")
        note = self.tr_text(
            "This is a preview of the launch configuration. Actual GPU usage is checked during a supervised launch.",
            "Это предварительная конфигурация запуска. Фактическое использование GPU проверяется во время контролируемого запуска.",
        )
        if self.simulated:
            note = self.tr_text("Simulation only; real settings are unchanged.",
                                "Только симуляция; реальные настройки не изменяются.")
        lines.extend(("", note))
        self.output.setPlainText("\n".join(lines))
        self.summary.setText("\n".join(lines[:3 if self.simulated else 2] + ["", note]))
        self.report = {
            "simulation": self.simulated, "scenario": self.mode.currentData(),
            "devices": [asdict(g) for g in self.devices()], "plan": asdict(plan),
        }
        self.copy_button.setEnabled(True)

    def copy_report(self):
        if self.report is not None:
            QApplication.clipboard().setText(json.dumps(self.report, ensure_ascii=False, indent=2))

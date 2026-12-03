"""Local telemetry viewer: each CSV retains its own timeline."""
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from gameunfold.runners.adaptive import load_hint
from gameunfold.runners.benchmark import inspect

LOAD_HINTS = {
    "quality": ("Недостаточно качественных данных.", "Insufficient quality evidence."),
    "cap": ("Лимит FPS: нагрузку нельзя трактовать как узкое место.",
            "FPS cap: utilization cannot identify a bottleneck."),
    "unknown_load": ("Нет достаточных показаний CPU/GPU.", "Insufficient CPU/GPU readings."),
    "high_gpu": ("Высокая загрузка GPU; проверь влияние графических настроек.",
                 "High GPU load; test the effect of graphics settings."),
    "high_cpu": ("Высокая общая загрузка CPU; проверь фоновые задачи и нагрузку ядер.",
                 "High total CPU load; check background tasks and per-core utilization."),
    "no_pattern": ("Однозначного сигнала нагрузки нет.", "No clear utilization pattern."),
}


class Plot(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.points = []
        self.axis = "sample"
        self.setMinimumHeight(180)

    def set_series(self, points, axis):
        self.points = points
        self.axis = axis
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().base())
        painter.setPen(self.palette().text().color())
        values = [y for _, y in self.points if y is not None]
        if not values:
            return
        left, top = 60, 20
        right, bottom = max(left + 1, self.width() - 20), self.height() - 32
        lo, hi = min(values), max(values)
        low_x, high_x = self.points[0][0], self.points[-1][0]
        painter.drawLine(left, top, left, bottom)
        painter.drawLine(left, bottom, right, bottom)
        painter.drawText(4, top + 6, f"{hi:.1f}")
        painter.drawText(4, bottom, f"{lo:.1f}")
        painter.drawText(left, bottom + 20, f"{low_x:.1f}")
        painter.drawText(max(left, right - 130), bottom + 20, f"{high_x:.1f} {self.axis}")
        painter.setPen(QPen(self.palette().highlight().color(), 2))
        previous = None
        for x, y in self.points:
            if y is None:
                previous = None
                continue
            point = QPointF(
                left + (right - left) * (x - low_x) / (high_x - low_x or 1),
                (top + bottom) / 2 if hi == lo else bottom - (bottom - top) * (y - lo) / (hi - lo),
            )
            if previous is not None:
                painter.drawLine(previous, point)
            else:
                painter.drawPoint(point)
            previous = point


class TelemetryDialog(QDialog):
    def __init__(self, parent, session, ru):
        super().__init__(parent)
        self.session = session
        self.ru = ru
        self.setWindowTitle("Телеметрия" if ru else "Telemetry")
        self.resize(750, 650)
        layout = QVBoxLayout(self)
        self.note = QLabel(
            "Периодические замеры, не отдельные кадры. Нули датчиков могут означать "
            "отсутствие показаний." if ru else
            "Periodic samples, not individual frames. Sensor zero may mean unavailable."
        )
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.files = QComboBox()
        self.metrics = QComboBox()
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.plot = Plot()
        self.records = session["measurements"]["records"]
        for record in self.records:
            self.files.addItem(record["file"])
        layout.addWidget(self.files)
        layout.addWidget(self.metrics)
        layout.addWidget(self.plot)
        layout.addWidget(self.output)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.files.currentIndexChanged.connect(self.select_file)
        self.metrics.currentIndexChanged.connect(self.select_metric)
        self.select_file()

    def select_file(self, *_):
        index = self.files.currentIndex()
        self.metrics.clear()
        data = self.session["measurements"]
        config = self.session["configuration"]
        lines = [
            f"{self.session['outcome']} | {config.get('runner', '-')}",
            f"GPU: {config.get('gpu_name', config.get('gpu', '-'))}",
            f"Profile: {config.get('profile', '-')} / {config.get('effective_mode', '-')}",
            f"FPS limit: {config.get('fps_limit')}",
            f"GPU module: {config.get('gpu_module_identity') or '-'}",
            f"EXE SHA-256: {config.get('executable_sha256') or '-'}",
            f"Proton SHA-256: {config.get('proton_sha256') or '-'}",
            f"Wine SHA-256: {config.get('wine_sha256') or '-'}",
        ]
        if data["limited"]:
            lines.append("Неполный набор файлов" if self.ru else "Incomplete file set")
        for item in data["errors"]:
            lines.append(f"{item['file']}: {item['error']}")
        if index >= 0:
            record = self.records[index]
            issues = inspect(self.session, record)
            if "fps_limit" not in config:
                issues.append("unknown_cap")
            hint = load_hint(record, issues, config.get("fps_limit"))
            lines.append(LOAD_HINTS[hint][0 if self.ru else 1])
            lines.append("Не диагноз узкого места." if self.ru else "Not a bottleneck diagnosis.")
            lines.extend((
                f"Samples: {record['samples']} | rejected: {record['rejected']}",
                f"Observed span (s): {record['duration_s']}",
            ))
            if record["limited"]:
                lines.append("Лимит строк достигнут" if self.ru else "Row limit reached")
            if record["below_30_pct"] is not None:
                lines.append(f"FPS < 30: {record['below_30_pct']:.1f}% of samples")
            for name, stats in record["stats"].items():
                self.metrics.addItem(name)
                lines.append(
                    f"{name}: mean {stats['mean']:.2f}; min {stats['min']:.2f}; "
                    f"max {stats['max']:.2f}; P01 {stats['p01']:.2f}; "
                    f"P50 {stats['p50']:.2f}; P99 {stats['p99']:.2f}; n={stats['count']}"
                )
        else:
            lines.append("Нет измерений" if self.ru else "No measurements")
        self.output.setPlainText("\n".join(lines))
        self.select_metric()

    def select_metric(self, *_):
        index = self.files.currentIndex()
        name = self.metrics.currentText()
        if index < 0 or not name:
            self.plot.set_series([], "sample")
            return
        record = self.records[index]
        self.plot.set_series(
            [(row["x"], row.get(name)) for row in record["plot"]], record["axis"],
        )

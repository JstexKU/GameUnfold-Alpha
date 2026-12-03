"""Read-only presentation of a saved paired benchmark."""
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from gameunfold.runners.adaptive import advise


def advice_text(result, ru):
    advice = advise(result)
    if advice.candidate:
        settings = {"runner": ("Proton", "Proton"), "gamemode": ("GameMode", "GameMode"),
                    "profile": ("profile", "профиль")}
        setting = settings[advice.setting][int(ru)]
        return (
            f"Повтори тест конфигурации {advice.candidate} ({setting}): средний FPS и P99 "
            "времени кадра улучшились минимум на 5%. Это не доказательство причинности."
            if ru else f"Retest configuration {advice.candidate} ({setting}): mean FPS and "
            "frame-time P99 improved by at least 5%. This does not establish causality."
        )
    reasons = {
        "legacy": ("Create a new comparison from recordings.", "Создай новое сравнение записей."),
        "quality": ("Evidence is not comparable.", "Данные несопоставимы."),
        "cap": ("FPS cap is active or unknown.", "Лимит FPS включён или неизвестен."),
        "variables": ("Isolate one setting in the next test.", "Измени один параметр в новом тесте."),
        "metrics": ("Required metrics unavailable.", "Нет необходимых измерений."),
        "inconclusive": ("No consistent gain; repeat the test.", "Нет устойчивого улучшения; повтори тест."),
    }
    return reasons[advice.reason][int(ru)]


def series_text(series, ru):
    count = (
        f"Независимых пар: {series.independent}/3 (минимум); "
        f"повторы: {series.reused}; исключено: {series.excluded}."
        if ru else f"Independent pairs: {series.independent}/3 (minimum); "
        f"reused: {series.reused}; excluded: {series.excluded}."
    )
    if series.reason == "repeatable":
        message = (
            f"Повторяемое улучшение {series.candidate}: медиана прироста FPS "
            f"{series.fps_gain:.1f}%, снижения P99 {series.p99_gain:.1f}%."
            if ru else f"Repeatable gain {series.candidate}: median FPS increase "
            f"{series.fps_gain:.1f}%, P99 reduction {series.p99_gain:.1f}%."
        )
    else:
        messages = {
            "unavailable": ("No eligible reference.", "Нет подходящего исходного сравнения."),
            "mixed": ("Mixed or inconclusive evidence.", "Неоднозначные или противоречивые данные."),
            "insufficient": ("More independent pairs required.", "Нужны независимые пары запусков."),
        }
        message = messages[series.reason][int(ru)]
    suffix = (
        "История до 30 сравнений; настройки не изменены." if ru else
        "Up to 30 saved comparisons; no settings changed."
    )
    return f"{message} {count} {suffix}"


def format_value(value, suffix=""):
    return "—" if value is None else f"{value:.2f}{suffix}"


class BenchmarkDialog(QDialog):
    def __init__(self, parent, result, ru, series=None):
        super().__init__(parent)
        self.setWindowTitle("Сравнение бенчмарков" if ru else "Benchmark comparison")
        self.resize(900, 720)
        layout = QVBoxLayout(self)
        status = (
            ("Условия сопоставимы по имеющимся данным" if ru else "Recorded conditions match")
            if result["comparable"] else
            ("Только описательное сравнение" if ru else "Descriptive comparison only")
        )
        note = QLabel(status)
        note.setWordWrap(True)
        layout.addWidget(note)
        recommendation = QLabel(advice_text(result, ru))
        recommendation.setWordWrap(True)
        layout.addWidget(recommendation)
        if series is not None:
            history = QLabel(series_text(series, ru))
            history.setWordWrap(True)
            layout.addWidget(history)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        lines = [result["scene"]]
        for name in ("a", "b"):
            item = result[name]
            config = item["configuration"]
            lines.append(
                f"{name.upper()}: {Path(config.get('runner') or '-').name} | "
                f"{config.get('profile', '-')} | FPS cap: {config.get('fps_limit')} | "
                f"{item['file']} | n={item['samples']} | {item['duration_s']} s"
            )
        lines.extend(f"{key}: {values[0]} → {values[1]}" for key, values in result["changes"].items())
        lines.extend(result["issues"])
        lines.extend(result["notes"])
        details.setPlainText("\n".join(lines))
        layout.addWidget(details)
        table = QTableWidget(len(result["metrics"]), 5)
        table.setHorizontalHeaderLabels(
            ["Показатель", "A", "B", "Δ B−A", "Δ %"] if ru else
            ["Metric", "A", "B", "Δ B−A", "Δ %"]
        )
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for row, metric in enumerate(result["metrics"]):
            cells = [
                metric["label"], format_value(metric["a"]), format_value(metric["b"]),
                format_value(metric["delta"]), format_value(metric["percent"], "%"),
            ]
            for column, value in enumerate(cells):
                table.setItem(row, column, QTableWidgetItem(value))
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(table)
        footer = QLabel(
            "Периодические замеры. Δ не доказывает причинность или статистическую значимость."
            if ru else "Periodic samples. Delta does not establish causality or significance."
        )
        footer.setWordWrap(True)
        layout.addWidget(footer)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        if series is not None and series.reason == "repeatable":
            check = buttons.addButton(
                "Проверить и просмотреть" if ru else "Validate and preview",
                QDialogButtonBox.ButtonRole.AcceptRole,
            )
            check.clicked.connect(self.accept)
        layout.addWidget(buttons)

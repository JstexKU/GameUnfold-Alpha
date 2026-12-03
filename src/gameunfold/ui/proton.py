"""Proton management UI with cancellable background operations."""
import json
import logging
import sqlite3
import tarfile
import zipfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gameunfold.hardware.sandbox import is_flatpak
from gameunfold.library.runner_refs import runner_references
from gameunfold.runners import runtime, umu
from gameunfold.runners.cachyos_catalog import CachyRelease, list_cachyos_releases
from gameunfold.runners.cachyos_install import install_cachyos
from gameunfold.runners.cpu_arch import supports_architecture
from gameunfold.runners.proton import discover, managed_root
from gameunfold.runners.providers import ProviderRelease, install_provider, list_provider
from gameunfold.runners.releases import install, remove
from gameunfold.storage.paths import Paths
from gameunfold.ui.page_layout import scrollable_layout
from gameunfold.ui.progress import ProgressDisplay

logger = logging.getLogger(__name__)


class ProtonTask(QThread):
    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(int)

    def __init__(self, task, parent):
        super().__init__(parent)
        self.task = task

    def run(self):
        try:
            self.succeeded.emit(self.task(self.isInterruptionRequested, self.progress.emit))
        except (OSError, ValueError, TypeError, RuntimeError, tarfile.TarError, zipfile.BadZipFile,
                EOFError, sqlite3.Error) as error:
            logger.exception("Proton manager task failed")
            self.failed.emit(str(error))


class ProtonPage(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.library = None
        self.removal_blocked = lambda: False
        self.pending_selection = None
        self.ru = False
        self.root = managed_root()
        self.thread = None
        self.close_when_done = False
        self.installed = []
        self.releases = []
        self.release_source = "ge"
        self.cpu_architectures = {name for name in ("x86_64", "x86_64_v3") if supports_architecture(name)}
        self.operation = ""
        self.umu_releases = []
        self.refresh_after = False
        try:
            paths = json.loads(str(settings.value("proton/custom", "[]")))
            self.custom = [
                Path(p) for p in paths if isinstance(p, str) and Path(p).is_absolute()
            ]
        except (ValueError, TypeError):
            self.custom = []
        self.page_scroll, layout = scrollable_layout(self)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 26px; font-weight: bold")
        self.location = QLabel()
        self.location.setWordWrap(True)
        self.default = QLabel()
        self.default.setWordWrap(True)
        for label in (self.location, self.default):
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.installed_label = QLabel()
        self.installed_label.setObjectName("sectionHeading")
        self.installed_hint = QLabel()
        self.installed_hint.setWordWrap(True)
        self.installed_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.details_toggle = QPushButton()
        self.details_toggle.setCheckable(True)
        self.details_panel = QWidget()
        self.installed_list = QListWidget()
        self.refresh_button = QPushButton()
        self.add_button = QPushButton()
        self.default_button = QPushButton()
        self.clear_button = QPushButton()
        self.remove_button = QPushButton()
        self.release_label = QLabel()
        self.release_label.setObjectName("sectionHeading")
        self.release_hint = QLabel()
        self.release_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.release_hint.setWordWrap(True)
        self.release_list = QListWidget()
        self.releases_button = QPushButton()
        self.provider = QComboBox()
        for name, key in (("GE-Proton", "ge"), ("CachyOS SLR", "cachyos"),
                          ("UMU-Proton", "umu"), ("Proton-EM", "em")):
            self.provider.addItem(name, key)
        self.release_page = QPushButton()
        self.install_button = QPushButton()
        self.install_button.setProperty("primaryAction", True)
        self.default_button.setProperty("primaryAction", True)
        self.cancel_button = QPushButton()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.progress_bar = ProgressDisplay()
        layout.addWidget(self.heading)
        layout.addWidget(self.default)
        self.umu_toggle = QPushButton("UMU Launcher")
        self.umu_toggle.setCheckable(True)
        layout.addWidget(self.umu_toggle)
        self.umu_panel = QWidget()
        umu_layout = QVBoxLayout(self.umu_panel)
        umu_layout.setContentsMargins(0, 0, 0, 0)
        self.umu_status = QLabel()
        self.umu_status.setTextFormat(Qt.TextFormat.PlainText)
        self.umu_status.setWordWrap(True)
        umu_layout.addWidget(self.umu_status)
        self.umu_versions = QComboBox()
        self.umu_select_button = QPushButton()
        row = QHBoxLayout()
        row.addWidget(self.umu_versions, 1)
        row.addWidget(self.umu_select_button)
        umu_layout.addLayout(row)
        self.umu_catalog = QComboBox()
        self.umu_find = QPushButton()
        self.umu_install_button = QPushButton()
        row = QHBoxLayout()
        row.addWidget(self.umu_catalog, 1)
        row.addWidget(self.umu_find)
        row.addWidget(self.umu_install_button)
        umu_layout.addLayout(row)
        self.runtime_status = QLabel()
        self.runtime_status.setTextFormat(Qt.TextFormat.PlainText)
        self.runtime_status.setWordWrap(True)
        umu_layout.addWidget(self.runtime_status)
        self.runtime_policy = QComboBox()
        self.runtime_apply = QPushButton()
        row = QHBoxLayout()
        row.addWidget(self.runtime_policy, 1)
        row.addWidget(self.runtime_apply)
        umu_layout.addLayout(row)
        self.runtime_policy.currentIndexChanged.connect(self.umu_controls)
        self.runtime_apply.clicked.connect(self.save_runtime_policy)
        layout.addWidget(self.umu_panel)
        self.umu_panel.hide()
        self.umu_toggle.toggled.connect(self.toggle_umu)
        self.umu_versions.currentIndexChanged.connect(self.controls)
        self.umu_catalog.currentIndexChanged.connect(self.controls)
        self.umu_select_button.clicked.connect(self.select_umu)
        self.umu_find.clicked.connect(self.fetch_umu)
        self.umu_install_button.clicked.connect(self.install_umu)
        layout.addWidget(self.installed_label)
        layout.addWidget(self.installed_hint)
        layout.addWidget(self.installed_list, 1)
        row = QHBoxLayout()
        for button in (self.refresh_button, self.default_button, self.details_toggle):
            row.addWidget(button)
        layout.addLayout(row)
        details = QVBoxLayout(self.details_panel)
        details.setContentsMargins(0, 0, 0, 0)
        details.addWidget(self.location)
        management = QHBoxLayout()
        for button in (self.add_button, self.clear_button, self.remove_button):
            management.addWidget(button)
        details.addLayout(management)
        layout.addWidget(self.details_panel)
        layout.addWidget(self.release_label)
        row = QHBoxLayout()
        row.addWidget(self.provider)
        row.addWidget(self.releases_button)
        layout.addLayout(row)
        layout.addWidget(self.release_hint)
        layout.addWidget(self.release_list, 1)
        row = QHBoxLayout()
        for button in (self.install_button, self.release_page, self.cancel_button):
            row.addWidget(button)
        layout.addLayout(row)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status)
        self.refresh_button.clicked.connect(self.refresh)
        self.add_button.clicked.connect(self.add_directory)
        self.default_button.clicked.connect(self.choose_default)
        self.clear_button.clicked.connect(self.clear_default)
        self.remove_button.clicked.connect(self.remove_selected)
        self.releases_button.clicked.connect(self.fetch_releases)
        self.release_page.clicked.connect(self.open_release_page)
        self.install_button.clicked.connect(self.install_selected)
        self.cancel_button.clicked.connect(self.cancel)
        self.installed_list.currentRowChanged.connect(self.controls)
        self.release_list.currentRowChanged.connect(self.controls)
        self.provider.currentIndexChanged.connect(self.controls)
        self.details_toggle.toggled.connect(self.set_details_expanded)
        self.set_language(False)

    def set_details_expanded(self, expanded):
        self.details_panel.setVisible(expanded)
        self.details_toggle.setText(self.tr_text(
            "Hide version details" if expanded else "Version details and management",
            "Скрыть сведения о версиях" if expanded else "Сведения и управление версиями",
        ))
        self.populate()

    def source_label(self, source):
        labels = {
            "managed": ("GameUnfold", "GameUnfold"),
            "system": ("System package", "Системный пакет"),
            "steam": ("Steam", "Steam"),
            "steam-custom": ("Steam compatibility tool", "Дополнение Steam"),
            "custom": ("Custom folder", "Свой каталог"),
        }
        return self.tr_text(*labels.get(source, (source, source)))

    @property
    def busy(self):
        return self.thread is not None

    def tr_text(self, en, ru):
        return ru if self.ru else en

    def preferred(self):
        return str(self.settings.value("proton/default", ""))

    def set_language(self, ru):
        self.ru = ru
        for widget, en, russian in (
            (self.heading, "Proton manager", "Менеджер Proton"),
            (self.installed_label, "Installed versions", "Установленные версии"),
            (self.release_label, "Official GE-Proton releases", "Релизы GE-Proton"),
            (self.refresh_button, "Refresh", "Обновить"),
            (self.add_button, "Add folder", "Добавить каталог"),
            (self.default_button, "Set default", "По умолчанию"),
            (self.clear_button, "Clear default", "Сбросить выбор"),
            (self.remove_button, "Remove", "Удалить"),
            (self.releases_button, "Find versions", "Найти версии"),
            (self.release_page, "Release page", "Страница релиза"),
            (self.install_button, "Install", "Установить"),
            (self.cancel_button, "Cancel", "Отмена"),
            (self.umu_select_button, "Use version", "Использовать версию"),
            (self.umu_find, "Find UMU", "Найти UMU"),
            (self.umu_install_button, "Install UMU", "Установить UMU"),
            (self.runtime_apply, "Apply runtime policy", "Применить настройки Runtime"),
        ):
            widget.setText(self.tr_text(en, russian))
        self.location.setText(self.tr_text("Managed folder: ", "Каталог версий: ") + str(self.root))
        self.set_details_expanded(self.details_toggle.isChecked())
        self.populate_umu()

    def selected_installed(self):
        index = self.installed_list.currentRow()
        return self.installed[index] if 0 <= index < len(self.installed) else None

    def selected_release(self):
        index = self.release_list.currentRow()
        return self.releases[index] if 0 <= index < len(self.releases) else None

    def controls(self):
        installed = self.selected_installed()
        release = self.selected_release()
        idle = not self.busy and not self.close_when_done
        for button in (self.refresh_button, self.add_button, self.releases_button, self.provider):
            button.setEnabled(idle)
        self.default_button.setEnabled(idle and installed is not None)
        self.clear_button.setEnabled(idle and bool(self.preferred()))
        self.remove_button.setEnabled(bool(
            idle and installed and installed.source == "managed"
            and str(installed.path) != self.preferred() and not self.removal_blocked()
        ))
        external = isinstance(release, (CachyRelease, ProviderRelease))
        directory = release.directory if external else release.tag if release else ""
        compatible = not external or release.architecture in self.cpu_architectures
        installable = not isinstance(release, ProviderRelease) or release.installable
        self.install_button.setEnabled(bool(
            idle and release and compatible and installable and not (self.root / directory).exists()
        ))
        self.release_page.setEnabled(idle and external)
        self.cancel_button.setEnabled(self.busy and self.operation in ("install", "umu-install"))
        self.cancel_button.setVisible(self.busy and self.operation == "install")
        self.progress_bar.setVisible(self.busy)
        self.default_button.setVisible(installed is not None and str(installed.path) != self.preferred())
        self.install_button.setVisible(release is not None and self.install_button.isEnabled())
        self.release_page.setVisible(external)
        self.installed_list.setVisible(bool(self.installed))
        self.release_list.setVisible(bool(self.releases))
        if installed is None:
            hint = self.tr_text("No version found. Refresh or find versions below.",
                                "Версии не найдены. Обнови список или найди версии ниже.")
        elif str(installed.path) == self.preferred():
            hint = self.tr_text("This version is your default.", "Эта версия используется по умолчанию.")
        else:
            hint = self.tr_text("Select a default for local games.", "Выбери версию по умолчанию для локальных игр.")
        self.installed_hint.setText(hint)
        if self.provider.currentData() != self.release_source:
            hint = self.tr_text("Find versions to load the selected source.",
                                "Нажми «Найти версии», чтобы загрузить выбранный источник.")
            self.install_button.setEnabled(False)
            self.install_button.hide()
            self.release_page.setEnabled(False)
        elif release is None:
            hint = self.tr_text("Find versions from the selected source.",
                                "Найди версии из выбранного источника.")
        elif not compatible:
            hint = self.tr_text("CPU support is not confirmed for this version.",
                                "Поддержка этой версии процессором не подтверждена.")
        elif not installable:
            hint = self.tr_text("Catalog only. Installation is not supported.",
                                "Только каталог. Установка не поддерживается.")
        elif (self.root / directory).exists():
            hint = self.tr_text("This installation folder already exists.", "Каталог этой версии уже существует.")
        else:
            hint = self.tr_text("Review the version and confirm installation.",
                                "Проверь версию и подтверди установку.")
        self.release_hint.setText(hint)
        self.umu_controls()

    def populate(self):
        preferred = self.preferred()
        found = next((p for p in self.installed if str(p.path) == preferred), None)
        if found:
            label = found.name
        elif preferred:
            label = self.tr_text("Unavailable: ", "Недоступна: ") + (
                preferred if self.details_toggle.isChecked() else Path(preferred).name
            )
        else:
            label = self.tr_text("Not selected", "Не выбрана")
        self.default.setText(self.tr_text("Default: ", "По умолчанию: ") + label)
        row = self.installed_list.currentRow()
        self.installed_list.blockSignals(True)
        self.installed_list.clear()
        for item in self.installed:
            marker = self.tr_text(" · Default", " · По умолчанию") if str(item.path) == preferred else ""
            name = f"{item.name}{marker}\n{self.source_label(item.source)}"
            if self.details_toggle.isChecked():
                name += f"\n{item.path}"
            self.installed_list.addItem(name)
            self.installed_list.item(self.installed_list.count() - 1).setToolTip(str(item.path))
        if self.installed:
            self.installed_list.setCurrentRow(max(0, min(row, len(self.installed) - 1)))
        self.installed_list.blockSignals(False)
        names = {"ge": "GE-Proton", "cachyos": "CachyOS SLR", "umu": "UMU-Proton", "em": "Proton-EM"}
        label = self.tr_text("Releases: ", "Релизы: ") + names[self.release_source]
        if self.release_source == "em":
            label += self.tr_text(" (experimental, catalog only)", " (экспериментальные, только каталог)")
        self.release_label.setText(label)
        row = self.release_list.currentRow()
        self.release_list.blockSignals(True)
        self.release_list.clear()
        for release in self.releases:
            external = isinstance(release, (CachyRelease, ProviderRelease))
            architecture = f" · {release.architecture}" if external else ""
            warning = ""
            if external and release.architecture not in self.cpu_architectures:
                warning = self.tr_text(" · CPU unsupported/unconfirmed", " · CPU не подтверждён")
            elif isinstance(release, ProviderRelease) and not release.installable:
                warning = self.tr_text(" · Catalog only", " · Только каталог")
            name = f"{release.tag}{architecture} · {release.size / 1024**2:.0f} MiB{warning}"
            if external and self.details_toggle.isChecked():
                name += f"\n{release.archive}"
            self.release_list.addItem(name)
            if external:
                self.release_list.item(self.release_list.count() - 1).setToolTip(release.archive)
        if self.releases:
            self.release_list.setCurrentRow(max(0, min(row, len(self.releases) - 1)))
        self.release_list.blockSignals(False)
        self.controls()

    def toggle_umu(self, expanded):
        self.umu_panel.setVisible(expanded)
        if expanded:
            self.populate_umu()

    def populate_umu(self):
        choice = umu.selected_version()
        current = self.umu_versions.currentData()
        self.umu_versions.blockSignals(True)
        self.umu_versions.clear()
        if is_flatpak():
            self.umu_versions.addItem(self.tr_text("Bundled UMU", "Встроенный UMU"), "bundled")
        else:
            self.umu_versions.addItem(self.tr_text("System UMU", "Системный UMU"), "system")
            for version in umu.installed_versions(umu.managed_umu_root()):
                self.umu_versions.addItem(version, version)
        index = self.umu_versions.findData(current if current is not None else choice)
        self.umu_versions.setCurrentIndex(max(0, index))
        self.umu_versions.blockSignals(False)
        self.umu_catalog.blockSignals(True)
        self.umu_catalog.clear()
        if not umu.MANAGED_UMU_PAUSED:
            for release in self.umu_releases:
                self.umu_catalog.addItem(f"{release.version} · {release.size / 1024:.0f} KiB", release)
        self.umu_catalog.blockSignals(False)
        actual = umu.resolve_umu()
        self.umu_status.setText(self.tr_text("Selected: ", "Выбрано: ") + choice + "\n" + (
            actual or self.tr_text("Unavailable — select a working version.",
                                   "Недоступно — выбери рабочую версию.")
        ))
        if umu.MANAGED_UMU_PAUSED and not is_flatpak():
            self.umu_status.setText(self.umu_status.text() + "\n" + self.tr_text(
                "Managed UMU paused for security review. Select System UMU.",
                "Управляемый UMU временно недоступен по соображениям безопасности. Выбери системный UMU.",
            ))
        self.populate_runtime()
        self.umu_controls()

    def populate_runtime(self):
        policy = runtime.update_policy()
        self.runtime_policy.blockSignals(True)
        self.runtime_policy.clear()
        if policy == "bundled":
            self.runtime_policy.addItem(self.tr_text("Bundled policy", "Политика Flatpak"), "bundled")
        else:
            self.runtime_policy.addItem(self.tr_text("Automatic updates", "Автообновление Runtime"), "auto")
            self.runtime_policy.addItem(self.tr_text("Disable automatic updates",
                                                     "Отключить автообновление Runtime"), "disabled")
            if policy == "invalid":
                self.runtime_policy.addItem(self.tr_text("Invalid policy", "Некорректная настройка"), "invalid")
        self.runtime_policy.setCurrentIndex(self.runtime_policy.findData(policy))
        self.runtime_policy.blockSignals(False)
        root = runtime.runtime_root()
        if root is None:
            self.runtime_status.setText(self.tr_text(
                "Runtime is managed by bundled UMU.", "Runtime управляется встроенным UMU."
            ))
        else:
            observed = ", ".join(runtime.observed_runtimes()) or self.tr_text("none", "нет")
            self.runtime_status.setText(self.tr_text(
                "Shared UMU runtime: ", "Общий каталог UMU Runtime: "
            ) + str(root) + "\n" + self.tr_text(
                "Observed directories (not integrity checked): ", "Обнаруженные каталоги (без проверки целостности): "
            ) + observed + "\n" + self.tr_text(
                "Disabling updates does not prevent initial installation or network requests.",
                "Отключение обновлений не запрещает первую установку или сетевые запросы."
            ))

    def save_runtime_policy(self):
        if not self.runtime_apply.isEnabled():
            return
        try:
            runtime.set_update_policy(self.runtime_policy.currentData())
        except (OSError, ValueError) as error:
            self.fail(str(error))
        else:
            self.populate_runtime()
            self.umu_controls()
            self.status.setText(self.tr_text("Runtime policy saved", "Настройки Runtime сохранены"))

    def umu_controls(self):
        idle = not self.busy and not self.close_when_done and not is_flatpak()
        candidate = self.umu_versions.currentData()
        release = self.umu_catalog.currentData()
        self.runtime_policy.setEnabled(idle)
        policy = self.runtime_policy.currentData()
        self.runtime_apply.setEnabled(bool(
            idle and policy in ("auto", "disabled") and policy != runtime.update_policy()
        ))
        self.umu_versions.setEnabled(idle)
        managed_idle = idle and not umu.MANAGED_UMU_PAUSED
        self.umu_catalog.setEnabled(managed_idle)
        self.umu_find.setEnabled(managed_idle)
        self.umu_select_button.setEnabled(bool(
            idle and candidate and candidate != umu.selected_version() and not self.removal_blocked()
        ))
        self.umu_install_button.setEnabled(bool(
            managed_idle and isinstance(release, umu.UmuRelease)
            and not (umu.managed_umu_root() / release.version).exists()
        ))

    def fetch_umu(self):
        if not is_flatpak():
            self.start("umu-catalog", lambda _cancel, _progress: umu.list_releases())

    def install_umu(self):
        release = self.umu_catalog.currentData()
        if not self.umu_install_button.isEnabled() or not isinstance(release, umu.UmuRelease):
            return
        if self.confirm(f"Download and install UMU {release.version}?",
                        f"Скачать и установить UMU {release.version}?") and not is_flatpak():
            self.start("umu-install", lambda cancel, progress: umu.install(
                release, umu.managed_umu_root(), cancel, progress,
            ))

    def select_umu(self):
        version = self.umu_versions.currentData()
        if not self.umu_select_button.isEnabled() or self.removal_blocked():
            return
        if not self.confirm(f"Use UMU {version} for future launches?",
                            f"Использовать UMU {version} для следующих запусков?"):
            return
        if self.busy or self.close_when_done or self.removal_blocked():
            return
        try:
            umu.select_version(version)
        except (OSError, ValueError) as error:
            self.fail(str(error))
        else:
            self.populate_umu()
            self.status.setText(self.tr_text("UMU selection saved", "Выбор UMU сохранён"))

    def start(self, operation, task):
        if self.busy or self.close_when_done:
            return
        self.operation = operation
        self.refresh_after = False
        self.status.setText(self.tr_text("Working…", "Выполняется…"))
        self.progress_bar.setRange(0, 100 if operation in ("install", "umu-install") else 0)
        self.progress_bar.setValue(0)
        self.thread = ProtonTask(task, self)
        self.thread.succeeded.connect(self.accept)
        self.thread.failed.connect(self.fail)
        self.thread.progress.connect(self.progress_bar.setValue)
        self.thread.finished.connect(self.finished)
        self.controls()
        self.thread.start()

    def refresh(self):
        root, custom = self.root, tuple(self.custom)
        self.start("scan", lambda _cancel, _progress: discover(root, custom))

    def fetch_releases(self):
        provider = self.provider.currentData()
        self.start("releases:" + provider, lambda _cancel, _progress: (
            list_cachyos_releases() if provider == "cachyos" else list_provider(provider)
        ))

    def open_release_page(self):
        release = self.selected_release()
        if self.release_page.isEnabled() and isinstance(release, (CachyRelease, ProviderRelease)):
            QDesktopServices.openUrl(QUrl(release.page))

    def add_directory(self):
        folder = QFileDialog.getExistingDirectory(
            self, self.tr_text("Proton directory", "Каталог Proton")
        )
        if folder and Path(folder) not in self.custom:
            self.custom.append(Path(folder))
            self.settings.setValue("proton/custom", json.dumps([str(p) for p in self.custom]))
            self.settings.sync()
            self.refresh()

    def choose_default(self):
        item = self.selected_installed()
        if item is not None:
            self.settings.setValue("proton/default", str(item.path))
            self.settings.sync()
            self.populate()

    def clear_default(self):
        self.settings.remove("proton/default")
        self.settings.sync()
        self.populate()

    def confirm(self, en, ru):
        return QMessageBox.question(
            self, "Proton", self.tr_text(en, ru),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def install_selected(self):
        release = self.selected_release()
        if (not release or self.busy or self.close_when_done
                or self.provider.currentData() != self.release_source):
            return
        external = isinstance(release, (CachyRelease, ProviderRelease))
        if isinstance(release, ProviderRelease) and not release.installable:
            return
        if external and release.architecture not in self.cpu_architectures:
            self.fail(self.tr_text("CPU architecture unconfirmed", "Архитектура CPU не подтверждена"))
            return
        name = release.directory if external else release.tag
        if not self.confirm(f"Download and install {name}?", f"Скачать и установить {name}?"):
            return
        root = self.root
        operation = install
        if isinstance(release, CachyRelease):
            operation = install_cachyos
        elif isinstance(release, ProviderRelease):
            operation = install_provider
        self.start("install", lambda cancel, progress: operation(release, root, cancel, progress))

    def focus_runner(self, path):
        self.pending_selection = path

    def remove_selected(self):
        if self.busy or self.close_when_done or self.removal_blocked():
            self.fail(self.tr_text("Another game operation is active", "Выполняется другая игровая операция"))
            return
        item = self.selected_installed()
        if item is None or item.source != "managed" or str(item.path) == self.preferred():
            return
        if self.library is None:
            self.fail(self.tr_text("Library unavailable", "Библиотека недоступна"))
            return
        if self.confirm(f"Remove {item.name}?", f"Удалить {item.name}?"):
            if self.busy or self.close_when_done or self.removal_blocked():
                return
            root, preferred = self.root, self.preferred()
            library = self.library
            paths = Paths.discover()
            prefix_root = paths.data / "prefixes/games"
            receipt_root = paths.state / "installations"

            def work(_cancel, _progress):
                remove(
                    item.path, root, preferred,
                    references=lambda path: runner_references(
                        path, library.list(), prefix_root, receipt_root,
                    ),
                )

            self.start("remove", work)

    def cancel(self):
        if self.thread is not None and self.operation == "install":
            self.thread.requestInterruption()
            self.status.setText(self.tr_text("Cancelling…", "Отмена…"))

    def accept(self, data):
        if self.operation == "scan":
            self.installed = data
        elif self.operation == "umu-catalog":
            self.umu_releases = data
            self.populate_umu()
        elif self.operation == "umu-install":
            self.populate_umu()
        elif self.operation.startswith("releases:"):
            self.release_source = self.operation.split(":", 1)[1]
            self.releases = data
        else:
            self.refresh_after = True
        self.status.setText(self.tr_text("Completed", "Готово"))
        self.populate()
        if self.operation == "scan":
            self.populate_umu()
        if self.operation == "scan" and self.pending_selection is not None:
            path, self.pending_selection = self.pending_selection, None
            for index, item in enumerate(self.installed):
                if item.path == path and item.source == "managed":
                    self.installed_list.setCurrentRow(index)
                    self.details_toggle.setChecked(True)
                    break
            else:
                self.installed_list.setCurrentRow(-1)
                self.fail(self.tr_text("Selected version is no longer available", "Выбранная версия недоступна"))

    def fail(self, error):
        self.status.setText(self.tr_text("Operation stopped: ", "Операция остановлена: ") + error)

    def finished(self):
        self.thread.deleteLater()
        self.thread = None
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.controls()
        if self.close_when_done:
            QTimer.singleShot(0, self.window().close)
        elif self.refresh_after:
            QTimer.singleShot(0, self.refresh)

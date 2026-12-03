"""Foreground-only Qt controller navigation, using existing widget handlers."""
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QApplication, QDialog, QScrollArea

from gameunfold.input.controller import ButtonGate, ControllerUnavailable, SDLController
from gameunfold.ui.keyboard import ScreenKeyboard

DIRECTIONS = {
    "dpup": Qt.Key.Key_Up, "dpdown": Qt.Key.Key_Down,
    "dpleft": Qt.Key.Key_Left, "dpright": Qt.Key.Key_Right,
}


class ControllerNavigation(QObject):
    def __init__(self, window, status_changed, factory=SDLController):
        super().__init__(window)
        self.window = window
        self.factory = factory
        self.status_changed = status_changed
        self.backend = None
        self.status = "disabled"
        self.gate = ButtonGate()
        self.context = None
        self.modal_focus_ready = False
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.poll)

    def set_status(self, status):
        if self.status != status:
            self.status = status
            self.status_changed(status)

    def start(self):
        if self.backend is not None:
            return
        try:
            self.backend = self.factory()
        except (ControllerUnavailable, OSError):
            self.set_status("unavailable")
            return
        self.gate.reset()
        self.context = None
        self.set_status("waiting")
        self.timer.start()

    def stop(self):
        self.timer.stop()
        if self.backend is not None:
            self.backend.close()
            self.backend = None
        self.gate.reset()
        self.context = None
        self.modal_focus_ready = False
        self.set_status("disabled")

    def active_target(self):
        if QApplication.activePopupWidget() is not None:
            return None
        active = QApplication.activeWindow()
        if active is self.window:
            return active
        if not isinstance(active, QDialog):
            return None
        parent = active.parentWidget()
        while parent is not None:
            if parent is self.window:
                return active
            parent = parent.parentWidget()
        return None

    def poll(self):
        if self.backend is None:
            return
        buttons = self.backend.read()
        self.set_status("waiting" if buttons is None else "connected")
        target = self.active_target()
        if target is not self.context:
            self.context = target
            self.gate.reset()
            self.modal_focus_ready = False
        if target is None or (
            self.window.launch.busy and self.window.launch.operation == "launch"
        ):
            self.gate.reset()
            self.modal_focus_ready = False
            return
        command = self.gate.update(buttons)
        if command:
            self.dispatch(target, command)

    @staticmethod
    def focus_step(target, forward):
        before = QApplication.focusWidget()
        target.focusNextPrevChild(forward)
        after = QApplication.focusWidget()
        return after is not None and after is not before and after.window() is target

    @staticmethod
    def key(widget, key):
        QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
        QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyRelease, key, Qt.KeyboardModifier.NoModifier))

    def dispatch(self, target, command):
        # Never dispatch to another window, a popup, or a running game.
        if target is not self.active_target():
            return
        focus = QApplication.focusWidget()
        if focus is None or focus.window() is not target:
            return
        modal = isinstance(target, QDialog)
        if command in ("leftshoulder", "rightshoulder"):
            moved = self.focus_step(target, command == "rightshoulder")
            if modal and moved:
                self.modal_focus_ready = True
            return
        if command in DIRECTIONS:
            if isinstance(focus, QAbstractItemView):
                self.key(focus, DIRECTIONS[command])
            else:
                moved = self.focus_step(target, command in ("dpdown", "dpright"))
                if modal and moved:
                    self.modal_focus_ready = True
            return
        if command == "b":
            if modal:
                target.reject()
            elif self.window.current_page() == "library" and (
                self.window.library.views.currentWidget() is not self.window.library.browse_page
            ):
                self.window.library.close_game_page()
            else:
                self.window.show_page("home")
                self.window.nav.setFocus()
            return
        if command == "x":
            self.window.keyboard_access.open_for(focus)
            return
        if command != "a":
            return
        if isinstance(target, ScreenKeyboard) and focus in target.key_buttons:
            # Draft edits are harmless; Enter still uses the modal guard.
            if focus.isEnabled() and focus.isVisible():
                focus.click()
            return
        if modal and not self.modal_focus_ready:
            # The press opening a dialog cannot also accept it; require deliberate focus movement.
            return
        if isinstance(focus, QAbstractButton) and focus.isEnabled() and focus.isVisible():
            if modal:
                self.modal_focus_ready = False
            focus.click()
        elif not modal and focus is self.window.library.list:
            if focus.currentItem() is not None:
                self.window.library.open_game_page()
        elif not modal and focus in (self.window.home.recent, self.window.home.favorites):
            item = focus.currentItem()
            if item is not None:
                self.window.home.activate(item)
        elif not modal and focus is self.window.nav:
            page = self.window.stack.currentWidget()
            child = page.nextInFocusChain()
            while child is not page:
                if (page.isAncestorOf(child) and child.isVisible() and child.isEnabled()
                        and child.focusPolicy() & Qt.FocusPolicy.TabFocus
                        and not isinstance(child, QScrollArea)):
                    child.setFocus(Qt.FocusReason.OtherFocusReason)
                    break
                child = child.nextInFocusChain()

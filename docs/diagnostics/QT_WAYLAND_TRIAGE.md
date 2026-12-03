
# GU-039.05c — Qt Wayland text input triage

Owner observed repeated QWaylandTextInputv3::disableSurface warnings with functioning desktop GUI during main-PC testing. The Qt source emits this warning when the surface requested for disable differs from its tracked input surface. This is a focus/protocol symptom, not proof that GameUnfold's custom keyboard is responsible. Similar messages reported independently in Qt applications. References: https://codebrowser.dev/qt6/qtbase/src/plugins/platforms/wayland/qwaylandtextinputv3.cpp.html ; https://github.com/Slicer/Slicer/issues/8980 . Reviewed 2026-11-29; codebrowser snapshot may differ from installed Qt version.

Source review: KeyboardAccess installs its global event filter only when the optional screen keyboard is enabled (including handheld); adds actions on focus/palette change, opens local QDialog and restores focus on close. Controller navigation only dispatches to the active application window. No evidence yet linking either to the observed warning. No change to input behavior, log filtering, system environment, compositor, IME or forced X11.

## Minimal isolation procedure

Close GameUnfold and games. From repository root, use existing virtual environment, no sudo. Record compositor/desktop, actual Qt version and PySide version. On CachyOS, test from the real desktop session rather than SSH.

```sh
env QT_QPA_PLATFORM=wayland .venv/bin/python docs/diagnostics/qt-wayland-focus.py 2>&1 | tee /tmp/gu-qt-wayland-probe.log
```

In the probe: click both fields, type dummy text, open/close combo popup and text dialog, Alt+Tab to another window and back. Close it. It has no GameUnfold imports and never reads the application database or executes games. It logs widget class transitions, Qt version/platform and normal Qt messages, not typed text. Record whether the warning appears and what action precedes it. Do not use secrets or report full process environment.

Then run same probe with XWayland if available:

```sh
env QT_QPA_PLATFORM=xcb .venv/bin/python docs/diagnostics/qt-wayland-focus.py 2>&1 | tee /tmp/gu-qt-xcb-probe.log
```

This is a comparator, not a permanent backend switch; absence on xcb alone does not establish a GameUnfold fix. If the backend fails to initialize, report BLOCKED rather than installing packages or changing session.

Only if needed, compare the actual app with the same Qt and platform. Close all existing GameUnfold processes, back up data if using existing profile; use a separate temporary profile for input-only tests if preferred. Compare ordinary desktop (keyboard/controller disabled), then enable the optional keyboard, open/close input dialogs and reproduce focus changes. Never launch games purely to reproduce the input warning. Capture only selected matching warning lines and actions, not private inputs or whole game logs.

```sh
env QT_QPA_PLATFORM=wayland .venv/bin/python -m gameunfold 2>&1 | tee /tmp/gu-qt-wayland-app.log
```

## Interpretation

- Qt-only reproduction on Wayland: upstream Qt/compositor/IME interaction is sufficient to reproduce the symptom; compare exact versions and report upstream if appropriate. It does not exclude additional GameUnfold-specific issues.
- Only GameUnfold reproduces: narrow to actions, optional keyboard/controller and dialog focus lifetime. Add minimal regression before modifying production behavior.
- No reproduction: leave observed issue as intermittent; do not declare fixed.
- User-visible input failure, crash or lost focus: record separately with exact steps and prioritize over log volume.

Existing offscreen and Xvfb CI do not exercise native Wayland text-input-v3. Manual physical reproduction remains pending; the probe is an investigation aid, not a passing automated test.

## Owner reproduction — 2026-11-29
Main CachyOS/RTX 5070 desktop: owner screenshot of the standalone Qt-only probe shows repeated QWaylandTextInputv3::disableSurface and enableSurface warnings during widget focus changes (QLineEdit, QPushButton, QComboBox, QListView and no focus). Both text fields contain dummy text and combo selection changed. No GameUnfold imports or game launch are needed to reproduce. This establishes independent Qt/Wayland session reproduction, not a precise upstream root cause; exact Qt/PySide/compositor versions and XCB comparison not supplied. No user-visible failure reported. Triage complete; warning remains upstream/session investigation, no application focus changes, forced backend or warning filtering. Reopen if input failure or app-specific reproduction emerges. No CI rerun required.

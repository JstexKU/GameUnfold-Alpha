# GameUnfold themes

Open Settings to choose System, GameUnfold Dark/Light, Olive / Sand,
Midnight Blue, Amethyst, Graphite or Warm Paper. System uses the original
Qt palette. Custom themes are local to GameUnfold, not desktop themes.

## Create and exchange

- Open Create / edit theme. Pick a source HEX color, light or dark mode,
  and generate with GameUnfold (HSL) or optional Matugen.
- From image accepts local PNG/JPEG/WebP/BMP files up to 32 MiB and
  25 million pixels; select one of up to six extracted colors.
  No wallpaper setting is changed; automatic desktop wallpaper discovery
  is not implemented.
- Edit any role, inspect the preview, and run Contrast audit.
  AA/AAA thresholds apply to the listed text pairs only; repairing a role
  may change the contrast of another pair. Apply the audit changes,
  then save the editor under a name. Cancel discards edits.
- Up to 64 named profiles are stored in settings. Existing names require
  confirmation to replace. Only named profiles can be deleted.
- Import/export uses JSON with format gameunfold-theme, integer version 1,
  name and a complete colors object. Each color is an opaque #RRGGBB.
  Files are limited to 64 KiB, duplicate JSON keys are rejected, and
  export refuses to overwrite an existing file. No commands or templates
  are loaded from imported theme documents.

## Optional Matugen

If present on PATH, Matugen can generate from a seed color. The adapter
uses isolated temporary configuration, dry-run and mode-first JSON;
unsupported versions or failures leave the existing palette unchanged.
Missing roles are supplied by the built-in generator. Real Matugen
execution needs validation on the target desktop.

## Rendering scope

Qt palette roles control widgets. Explicit semantic roles additionally
style navigation hover, launch/download status messages, download
summary and launch log foreground/background/selection. ANSI 0–15
colors are stored and editable; interpreting ANSI escape sequences in
logs is not implemented. Native dialogs and desktop-dependent widget
styles can differ. Offscreen tests do not replace visual validation on
KDE/GNOME or Wayland/X11.

Run `QT_QPA_PLATFORM=offscreen .venv/bin/pytest tests/test_ui.py`
and `.venv/bin/ruff check .`.

GU-UX-003.01 adds shared palette-based card surfaces and section headings,
reduces secondary button border contrast, and preserves explicit hover,
pressed, disabled and keyboard focus states. It does not change stored theme
formats or preset colors. Native contrast and visual layout require desktop
inspection; the existing color-pair audit does not certify control contrast.

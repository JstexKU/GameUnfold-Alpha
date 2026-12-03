# GU-UX-001 — navigation and information architecture

## Implementation checklist

| Slice | Scope |
| --- | --- |
| UX-01–02 | Audit and grouped navigation with stable page IDs |
| UX-03 | Local home dashboard and game shortcuts |
| UX-04–05 | Library browse and game detail pages |
| UX-06 | Download summary and explicit installation review |
| UX-07 | Storage shares, filesystem indicators and isolated cleanup review |
| UX-08 | Technical tools hub |
| UX-09 | Common Qt styling and palette support |
| GU-UX-009.1 | Theme editor, named profiles, JSON, seed/image generation, optional Matugen, contrast audit |
| UX-10 | Cross-page regression and documentation |

CI 45891806772 passed for the implementation preceding UX-10. Final regression commit requires its own CI. No version bump or release is implied.

## Manual acceptance on a Linux desktop

1. Start with a disposable library and switch English/Russian and system/dark/light/custom themes.
2. Open a favorite game from Home with an existing library filter. Confirm correct game identity and detail actions.
3. Review downloads and installation analysis without executing an untrusted file.
4. Scan storage explicitly. Confirm deletion is disabled without eligible reviewed items; cancel confirmation.
5. Open technical tools and verify their separate refresh actions.
6. Check narrow and wide windows, font scaling, keyboard focus, dialogs and long translated labels on KDE/GNOME and Wayland/X11.
7. Create, export, import and delete a disposable named theme. Check Matugen only if installed; no desktop settings should be modified.
8. Check actual supervised launch and shutdown using a trusted test game.

Physical desktop checks remain open. ANSI escape interpretation and automatic wallpaper discovery are not implemented. See docs/THEMES.md.

Next: GU-UX-002 guided installation and launch.

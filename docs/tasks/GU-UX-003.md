# GU-UX-003 — Friendly launcher UX/UI 2.0

## Goal

Game-first, progressively disclosed interface based on the user's desktop screenshots. Preserve existing features, data, permissions, confirmation dialogs, theme profiles and guarded launch paths. No new background probes or system mutations for presentation changes. GU-035 remains reserved for Arch/CachyOS packaging.

| Slice | Scope | State |
| --- | --- | --- |
| .01 | Shared design system; Tools card pilot | CI passed 45963725286 |
| .02 | Simplified navigation and advanced access | CI passed 45964103751 |
| .03 | Game-first dashboard, tighter shelves | CI passed 45964917355 |
| .04 | Library and game detail actions | CI passed 45966745402 |
| .05 | Add/install game guided workflow | CI passed 45968101029 |
| .06 | Steam import experience | CI passed 45968547886 |
| .07 | Download states and actions | CI passed 45968995519 |
| .08 | Storage summary and detailed review | CI passed 45969413095 |
| .09 | Proton manager readable versions and source | CI passed 45969857370 |
| .10 | Prefix management and grouped operations | CI passed 45970281783 |
| .11 | Hardware and monitoring; verify NVIDIA VRAM fallback | CI passed 45971214240; real NVIDIA verification pending |
| .12 | Diagnostics and graphics; remove obsolete launch notice | CI passed 45971839741 |
| .13 | Launch monitor and advanced options | CI passed 45973277578 |
| .14 | Categorized settings and theme editor | CI passed 45975413782 |
| .15 | Cross-page UX/accessibility and physical desktop audit | CI passed 45976191806; physical review pending |

## .01 — Foundation

Use existing Qt palette roles instead of fixed colors. Reduce secondary control and card outlines, retain keyboard focus and primary/disabled/hover/pressed states. Add shared section heading and tool card selectors. Tools pilot presents four existing destinations as titled, described scrollable cards, with localized explicit action labels. No additional probes or changed navigation. Existing test covers route dispatch and no-probe opening; add test for cards, localization and style application across system, graphite and paper themes. CI and real desktop contrast/appearance pending.

## Acceptance

Each slice preserves existing regressions and adds targeted tests; inspect actual CI via Actions REST API. Physical layout, keyboard navigation, light/dark/custom theme contrast and real game behavior need desktop verification before calling the UX complete.

## .02 — Navigation

Default to six primary sidebar routes: Home, Library, Downloads, Storage, Tools and Settings. Steam and Installations remain reachable via existing home and Add game routes; Proton and Prefixes join the Tools hub. All page IDs and navigation rows are retained, and a hidden route is temporarily visible while active. The sidebar toggle restores the full grouped menu and persists ui/advanced_navigation. Mode/language changes preserve the active page and do not trigger probes. Extend the existing Tools routing test for six destinations and add mode persistence/visibility regressions. Physical navigation and keyboard review pending.

## .03 — Dashboard

Reduce visible shortcuts to Library, Installations, Steam and a More actions menu containing Downloads, Proton and Diagnostics. Keep all routes. Move Proton/UMU readiness and existing hardware, GPU and storage snapshots into a collapsed-by-default system details area; retain visible notices for active launch, monitor/hardware/storage errors and low space across all observed filesystems. Expand/collapse only changes presentation, not scan or launch behavior. Reduce shelf height and spacing, use actionable empty messages and a consistent game glyph. Preserve existing local/Steam counts and guarded recent-game launch. Add regression for disclosure, hidden-data updates, warning visibility, localization and action routing; update existing layout test to cover the four visible controls. CI and desktop review pending.

### .03.1 — Compact shelf regression expectations

CI 45964540769: 692 passed, 1 failed, 8 skipped per Python version; desktop smoke 37 passed, 1 failed; all four native jobs and Ruff passed. The same existing test retained pre-redesign shelf dimensions (52/180/206). Update its exact expectations to the intentional new dimensions (36/164/184), preserving cover, title, view mode and viewport rendering assertions. No production code or CI configuration changes. Verification pending.

### .03.1 — Verification

CI 45964917355 passed all seven jobs.

## .04a — Library browse simplification

Keep the unified Add game entry, direct EXE/folder import in an Import options menu, and refresh in the header. Menu actions delegate to the existing guarded buttons and follow idle state. Move local properties to existing game management actions; keep Play, Favorite, Details and More tools visible. Replace browse technical path text with a short title/play-time or Steam summary; retain missing EXE and active-launch notices and full technical data in detail management. Existing source-specific actions and detail identity unchanged. Add routing, localization, missing executable and path-disclosure regression. Further detail-page simplification follows separately. CI and desktop validation pending.

## .04b — Game detail disclosure

CI 45965519394 passed for .04a. Local detail opens with overview, recorded play time, Play and Favorite; settings toggle reveals existing compatibility, performance and management tabs. Collapse returns to overview, reopening resets disclosure, translation preserves current disclosure. Missing executable and active launch notices remain visible. Steam detail keeps Play and source visible; installation paths, AppID and reference removal are behind a separate disclosure. All existing guarded action handlers and detail identities are retained. Add regression for toggle, localization, missing executable and Steam disclosure; update exact source labels in existing audit. No launch, database or Steam integration changes. CI and physical review pending.

### .04b.1 — Steam fixture correction

CI 45966196679: both Python jobs reported 694 passed, 1 failed, 8 skipped; desktop smoke and all native jobs passed. New detail-disclosure regression used an incomplete Steam fixture without steamapps, a manifest or an installation directory. Create a temporary standard library with a valid manifest and discover it through scan_steam before adding the reference. Keep production revalidation and all disclosure assertions intact. Verification pending.

### .04b.1 — Verification

CI 45966745402 completed successfully.

## .05a — Friendly Add game source wizard

Keep the existing two-step review and all six route IDs. Group source choices by user intent: existing game, installation, other sources. Add a prominent file detection option, task-based review headings and destination-specific action labels. Correct literal newline rendering in detected file review, clear stale source review when returning, and retain explicit confirmation boundaries. Use a scrollable source page for small windows. Existing route handlers, classifiers and installation safety checks remain unchanged. Add regression covering all six choices, review/back, actual ZIP signature, localization and no execution. CI and desktop review pending; installation page improvements follow in .05b.

## .05b — Installation page

CI 45967261252 passed .05a. Present source selection, then result summary and available next actions. Hide empty history and unavailable install/import controls; show cancellation during work. Keep detailed analysis, installation records, installed-game search and logs in a collapsed tools panel. Preserve visible install status and progress; surface extraction/scan progress and errors in the summary, expanding details on errors. Keep existing operation handlers and confirmation boundaries. Add Qt regression for empty state, actual classified archive, report disclosure, translation and failure visibility. CI and desktop inspection pending.

### .05b.1 — Import ordering correction

CI 45967730120: both Python suites passed 697 tests with 8 skipped; desktop smoke and all four native jobs passed. Both Python jobs failed only Ruff I001 in analysis.py. Apply the exact import ordering suggested by Ruff. No functional changes or test modifications. Repeat CI pending.

### .05b.1 — Verification

CI 45968101029 completed successfully.

## .06 — Steam discovery experience

Default to game names and added status; technical toggle reveals existing AppID and path columns, custom folders, service filter and detailed warnings. Concise found/added counts, visible warning count and helpful empty/selection states. Keep search by AppID, selection identity, explicit scan, guarded import confirmation and read-only discovery. Add direct navigation to the main library. No changes to discovery heuristics, metadata, storage or launch. Regression uses a valid temporary Steam library and verifies disclosure, warning, import, translation and navigation. CI and physical review pending.

## .07 — Download presentation

CI 45968547886 passed .06. Keep name, state, progress, size, download speed and ETA visible; upload and peer statistics join the existing details/tools toggle. Hide empty table. Present contextual pause/resume, verify and review actions while retaining all original context-menu commands. Use the engine's analysis_ready flag, not displayed percent, for installation eligibility. Cached 100% is explicitly pending verification; complete but unverified is not labelled ready. Selected-task hints explain verification, errors, metadata and pause. Use adaptive byte units and localized hour/minute ETA. No changes to torrent engine, transfer policies or analysis dispatch. Regression exercises cached, checking, verified and downloading states, routing and language. CI and desktop review pending.

## .08 — Storage overview

CI 45968995519 passed .07. Show up to three observed filesystems ordered by lowest available fraction, available versus total capacity, actual used-block bar and count below 10% available. Preserve full filesystem list and paths in technical tabs; hide file count and allocated-block columns of category overview until expanded. Category shares explicitly remain shares of observed blocks, not whole disk capacity. Keep cleanup review available directly and separately confirmed, with eligible cache file size labelled not guaranteed reclaimed space. Hide unpopulated tables before scan; retain prior report after failure. No scanner, cleanup, storage attribution or maintenance changes. Add regression for capacity semantics, overflow, disclosure, localization and retained report. CI and desktop review pending.

## .09 — Proton manager

CI 45969413095 passed .08. Show readable installed version/source labels and default marker, release tag/architecture/size instead of archive filenames; full paths and custom/default-clear/removal tools behind disclosure. Keep storage cleanup navigation revealing management tools. Empty lists and progress hidden when unused; selected-release hints explain CPU compatibility, existing folders and catalog-only releases. Switching provider requires fetching that provider before installation or release-page navigation, preventing stale catalog actions; explicit confirmation and existing installation/removal guards remain. Add Qt regression for default, disclosure, provider mismatch, architecture and catalog-only behavior. No provider, discovery or installation backend changes. CI and desktop review pending.

## .10 — Game environments and saves

CI 45969857370 passed .09. Present selected game environment state and availability of full environment backups separately from save-location and save-backup tools. Hide empty list, absent-game save controls and idle cancellation. Group full environment snapshots, restore, storage, size, extra executable and dependency tools under reversible disclosure. Keep unavailable environment errors visible even while technical paths are hidden. Reuse existing state checks and operation handlers, no new filesystem probes or mutation logic. Add regression for empty state, first launch, initialized environment, backup, translation, disclosure and unchanged files. CI and desktop review pending.

## .11 — Hardware overview and NVIDIA VRAM fallback

CI 45970281783 passed .10. Background ProbeThread enriches snapshots only when NVIDIA VRAM is missing; reuse existing bounded diagnostics query and PCI normalization, match exactly one reading per PCI device, retain kernel values and unknowns for failures/ambiguity. No new subprocess in synchronous discover or periodic idle monitoring. Hardware page presents CPU/RAM/GPU cards, expandable full report and visible last-snapshot errors; existing launch monitor signal supplies whole-device metrics, explicitly labelled not game-only. Add regression for PCI normalization, multi-GPU mapping, kernel precedence, duplicate readings, timeout/no-query and hardware UI disclosure. Real RTX 5070 verification and CI pending.

### .11.1 — Import formatting correction

CI 45970821182: both Python suites passed 705 tests with 8 skipped; desktop smoke and all four native jobs passed. Both Python jobs failed only Ruff I001 in hardware.py. Apply the multiline import formatting suggested by Ruff. No functional or test changes. Repeat CI and real NVIDIA verification pending.

## .12 — Diagnostics and graphics

CI 45971214240 passed .11. Diagnostics shows concise Vulkan/OpenGL/NVIDIA check status, detected devices, 32-bit library count and UMU availability, with optional tools and compatibility caveats; retain complete report and copy action. Graphics shows selected GPU and existing plan reason, hides raw environment report and developer scenarios by default, disambiguates duplicate GPU names by PCI. Closing developer mode returns to real settings without persisting simulated choices. Replace obsolete launch-not-implemented notice with accurate preview/monitoring explanation. No backend or launch policy changes. Add regression for simulation isolation, disclosure, localization and diagnostics summary/copy/error. CI and desktop review pending.

## .13 — Launch monitor

CI 45971839741 passed .12. Keep EXE and Proton selection, launch confirmation, readiness and session status visible. Group advanced options under disclosure but display checked option names even while collapsed; retain isolation coupling and safety notes. Keep compact GPU evidence/whole-device metrics and diagnosis outcome visible; place raw logs, paths and detailed GPU evidence in a reversible panel. Hide inactive stop, unavailable diagnosis/report buttons. Correct scan status when default Proton was restored; distinguish process exit zero from verified gameplay, and nonzero exit from success. No launch execution, preflight, backup, monitor sampling, diagnosis or confirmation changes. Add regression for readiness, isolation, disclosure, GPU evidence, exit and localization. CI and desktop review pending.

## .14 — Categorized settings

CI 45973277578 passed .13. Settings uses a scrollable General and Appearance layout; language, theme and advanced menu remain direct controls. Synchronize advanced-menu checkbox with the existing sidebar toggle and settings key. Group existing editor and theme JSON import/export/delete under custom theme disclosure, and palette inspector under developer disclosure. Hide deletion for built-in themes. Preserve existing editor, wallpaper generation, palette audit, theme collection, localization, persistence and confirmation paths. Disclosure is session-only. Add regression for both navigation controls, named theme preservation, translation and restart. CI and physical review pending.

## .15 — Cross-page audit and compact window access

CI 45975413782 passed .14. Source review found ten technical pages whose top-level layouts lacked an outer scroll area, unnamed search/list/report controls and a launch result overwritten by a navigation-triggered Proton scan. Add shared scrollable layouts while preserving page identities, original action handlers and nested list/table scrolling; existing dashboard, library, settings and Tools layouts remain unchanged. Label buddies and localized accessible names for principal non-button controls, explicit navigation focus and checked-button styling. Preserve the last launch/diagnosis result during Proton discovery. Add offscreen cross-page matrix for all 14 destinations, EN/RU, system/graphite/paper palettes, two requested window sizes, keyboard navigation, access names and no probe on synthetic navigation; separate compact expanded launch scroll and result test. These are structural/render smoke checks, not pixel or assistive-technology certification. CI pending.

### Physical acceptance checklist (not executed)

- Real CachyOS/KDE session: visit all 14 pages in normal and advanced menus; inspect at 1050x680 and smaller usable sizes, including long Russian labels, scrolling and keyboard focus.
- System, Graphite and Warm Paper: check text, contrast, hover/pressed/disabled/focus and custom theme editing; verify controls remain reachable after opening disclosure panels.
- RTX 5070: refresh Hardware, compare VRAM against nvidia-smi by PCI, verify same value on Home and distinguish device-wide GPU telemetry from game evidence.
- Test local and Steam games, installation/import, completed download verification, safe storage review and prefix save backup with disposable data; do not delete user games or saves.
- Record screenshots and issues; Deck-specific scaling, controller navigation and complete small-screen reflow remain GU-033.

Do not mark physical review complete from CI alone.

### Automated acceptance and preview

CI 45976191806 passed all seven jobs. Actual Qt screenshots of 14 pages plus the game detail were generated in separate preview branch gu-ux-render-00315, artifact 15188230269, workflow 45976910676, using disposable fixtures and Graphite at 1280x800. Physical KDE and real NVIDIA acceptance remain pending. Proceed to GU-033 without treating preview as hardware certification.

## .16 — Compact navigation and brand polish

User feedback on real GU-033 preview: navigation glyphs left-aligned in compact mode and text GU unrefined. Center decorations using a compact-only delegate; keep Qt item selection, focus, route and accessibility semantics. Use scalable transparent GU monogram based on latest supplied reference and box/gamepad primary icon based on prior reference. Full header retains wordmark and small main icon; compact header shows only monogram. Share icon between wheel assets and Arch package. Add two sidebar closeups to CI preview, regression for 64px compact width, centered row geometry, SVG loading, themes and full-mode restoration. The SVG is a clean vector interpretation, not pixel-exact reproduction of supplied JPEGs. Physical visual review and CI pending.

## .16.1 — Compact icon rendering regression

Linux CI 46000802618 and dependency audit 46000802605 passed .16. Actual preview artifact 15197748277 nevertheless showed blank compact icons, so visual acceptance failed. Copy the model QIcon independently of the mutable style option before clearing decoration; preserve painter state across native item background drawing. Add a pixel comparison of actual selected and unselected glyphs against the same rows without an icon, in Graphite and Paper. No changes to the approved branding or route dispatch. Repeat CI and real preview pending.

## .16.2 — Unified GU monogram

CI 46001567409 passed .16.1 and preview 15197624725 confirmed the compact glyph fix. User prefers the GU monogram to the box/controller illustration. Retain the exact existing GU paths and gradient colors; use a transparent monogram in both sidebar layouts and a centered monogram on a dark rounded square for the window/desktop icon. Keep the GameUnfold wordmark in full mode. No changes to centered navigation or route behavior. The square icon shares the same four paths, checked by regression. Repeat CI and visual review pending.

CI 46002682084 passed .16.2. Updated preview artifact 15198313358 is available; physical review remains pending.

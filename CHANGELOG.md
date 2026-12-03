# Changelog

## 0.1.0a1 (target v0.1.0-alpha.1; unreleased)
- First Alpha preparation; feature freeze and Arch/CachyOS priority.
- Local and Steam library, managed Proton/UMU, torrent manager, installer and archive workflows, graphics/performance tools and persistent prefixes.
- Private profile backup, staged recovery, closed-profile restore and game-path repair (GU-042/043).
- GPL-3.0-only own-code licensing; separate third-party rights, native dependency security, production signing and physical acceptance remain open.
- Other binary formats and Offline Base deferred; no public package approved.

## 0.0.30 (unreleased development preview)
- GU-035.05: exact development artifact inventory, source manifest, full SHA-256 and install/upgrade/remove guide; native and Linux CI pending. GU-035.04.1 passed 46008039626.
- GU-035.04.1: correct preview import ordering after native package and all functional tests passed; repeat Linux CI pending.
- GU-035.04: localized feature prerequisite diagnostics and package hints; native staged readiness checks. CI pending. GU-035.03.1 native lifecycle passed 46007050681.
- GU-035.03.1: handle empty pacman query status and independently verify absence of local package records. CI pending.
- GU-035.03: isolated pacman install, package-release upgrade, removal and reinstall with XDG/game data preservation; CI pending. GU-035.02 native build passed 46003859874.
- GU-035.02.1: validate distro Python package paths independently of test venv; document missing native build prerequisites. CI pending.
- GU-035.02: native makepkg CI build, package ownership/metadata/desktop and staged import validation, development artifact and SHA-256 manifest. CI pending.
- GU-UX-003.16.2: unify branding around the GU monogram; remove box/controller illustration from the application icon and full sidebar. CI pending.
- GU-UX-003.16.1: correct compact glyph rendering and compare actual painted pixels in regression tests. CI pending.
- GU-UX-003.16: centered compact navigation, user-reference GU monogram and shared box/gamepad application icon, sidebar preview. CI pending.
- GU-035.01: development Arch source recipe, required UMU/libtorrent/Qt dependencies, desktop entry and handheld action, snapshot integrity regression. CI pending; public license and native build pending.
- GU-033.07.1: correct C408 and B023 in the preview fixture and integrated keyboard regression; repeat CI pending.
- GU-033.07: integrated handheld UI/input regression and reproducible X11 preview artifact; CI and physical acceptance pending.
- GU-033.06: explicit handheld session, reversible fullscreen and guarded return after observed local game exit. CI pending.
- GU-033.05.2: mobile-inspired keyboard, dual symbol pages, central space, visible Backspace and Enter accepting draft only. CI pending.
- GU-033.05.1: labelled Backspace, wide centered space bar, forward Delete, explicit cursor movement and Ruff SIM102 correction. CI pending.
- GU-033.05: optional English/Russian on-screen keyboard, field action/F8/controller X, explicit draft apply or cancel. CI pending.
- GU-033.04: opt-in SDL2 controller navigation, neutral-edge input and guarded dialog activation. CI pending; physical gamepad testing pending.
- GU-033.03: optional touch density, larger controls and compact scrollable add-game/game-properties dialogs. CI pending.
- GU-033.02: responsive library filters/actions, compact game posters and detail covers, adaptive dashboard shelves. CI pending.
- GU-033.01: responsive compact sidebar and persistent automatic/full/compact layout choice. CI pending.
- GU-UX-003.15: shared technical page scrolling, accessible control labels, focus styling, preserved launch results and cross-page audit tests. CI and physical review pending.
- GU-UX-003.14: categorized settings, synchronized navigation preference, custom theme and developer disclosure. CI pending.
- GU-UX-003.13: launch readiness, advanced option and log disclosure, visible GPU/diagnosis summaries and correct restored-Proton status. CI pending.
- GU-UX-003.12: concise diagnostics, copyable full report, GPU selection summary and isolated developer disclosure; remove obsolete launch notice. CI pending.
- GU-UX-003.11: hardware cards, existing launch GPU telemetry and PCI-matched NVIDIA VRAM fallback in background snapshots. CI and physical NVIDIA verification pending.
- GU-UX-003.10: game environment state and separate save tools, grouped prefix maintenance and backup disclosure. CI pending.
- GU-UX-003.09: readable Proton sources and releases, default marker, contextual compatibility hints and management disclosure. CI pending.
- GU-UX-003.08: available-space overview, low-space notices, technical disclosure and explicit cleanup estimate semantics. CI pending.
- GU-UX-003.07: contextual download actions, verified readiness distinction, readable speed/ETA and technical statistics disclosure. CI pending.
- GU-UX-003.06: friendly Steam discovery list, added status, technical disclosure and library shortcut. CI pending.
- GU-UX-003.05b: guided installation page, available next actions, concise scan summary and collapsible full report/tools. CI pending.
- GU-UX-003.05a: task-oriented Add game wizard, grouped sources, clearer review and corrected detected path formatting. CI pending.
- GU-UX-003.04b: game overview first, expandable settings and Steam management details; visible launch warnings. CI pending.
- GU-UX-003.04a: simplified library header and import options, concise selected-game summary, technical paths retained in detail management. CI pending.
- GU-UX-003.03: compact game-first dashboard, secondary action menu and collapsible system details with visible warnings. CI pending.
- GU-UX-003.02: six primary sidebar destinations, persistent expanded-menu toggle, temporary active secondary entries and Proton/Prefix tool cards. Existing routes retained; CI pending.
- GU-UX-003.01: softer palette-aware surfaces and buttons, shared section headings, and compact scrollable tool cards; existing theme profiles and routes retained. CI pending.
- Explicit orphan cache cleanup GUI with confirmation, background execution, cancellation between files, per-file revalidation and rescan; blocks open torrent sessions.
- Storage review opens the existing Proton manager at the selected managed version; guard launch and installation against concurrent removal.
- CI optimization: six dedicated executors on the same trusted host, persistent Python 3.12, pip cache, temporary cleanup and test duration profiling.
- Final functional CI run 45883287122 (eee2c7a): six jobs passed; 544 passed and 8 skipped per Python version, including cross-process runner lock regression. Physical validation remains open.
- Advisory cleanup review for unreferenced managed runners, old orphan download cache and stale installation staging; staging remains review-only.
- Read-only storage overview with category, path and filesystem tables; cancellable worker and coordinated shutdown.
- Unified Proton provider selection, current architecture-suffixed GE releases, verified UMU-Proton installer and read-only experimental Proton-EM catalog.
- Verified CachyOS SLR installation with XZ extraction and CPU architecture gating.
- System Proton discovery including CachyOS; official read-only CachyOS SLR release catalog; application storage target aggregation.
- Read-only storage inventory core, bounded no-follow scan, file inode deduplication, logical/allocated sizes, filesystem capacity and approximate registered game roots.

## 0.0.29 (unreleased development preview)
- Final functional tests passed; test-only Ruff fix and version metadata CI pending.
- Final audit: verified retention floor, cancellable history, bounded manifest handling, launch duration correction and lifecycle/archived restore regression tests.
- Explicit reviewed non-destructive retention, protected manual/safety/legacy snapshots, archived-copy restore access.
- Opt-in automatic before/after save snapshots, verified unchanged-content skipping and multiple locations.
- Explicit verified single-directory restore with mandatory safety backup, atomic Linux exchange and retained original.
- Manual save backup and history/verification UI, cancellation and malformed manifest summary handling.
- Bounded heuristic prefix save discovery and explicit per-game location configuration, with no file deletion.
- Explicit save-directory snapshot core with bounded traversal, SHA-256 manifest and atomic publication; restore and UI pending.

## 0.0.28 (unreleased development preview)
- Correct SQLite URI attachment for manual edits; tolerate invalid provider cache rows and preserve independent cover mapping; offline card regression.
- Per-game manual metadata overrides, offline card details and guarded local saves.
- Opt-in Steam header cover download, bounded raster normalization and atomic offline thumbnail cache; manual cover priority in grid/list.
- Explicit title search, candidate details preview, guarded shared AppID association and offline viewer.
- Opt-in Steam AppID metadata provider, bounded plain-text parser and independent offline cache. UI and image retrieval pending.

## 0.0.27 (unreleased development preview)
- Final hardening: missing-trigger guard, conditional journal update, bounded lock wait and preservation regressions.
- Guarded rollback core and per-setting revision tokens; preserve previous raw values and block intervening manual edits. History status, read-only preview, explicit confirmation and previous runner identity checks implemented; final code CI passed.

## 0.0.26 (unreleased development preview)
- Final hardening: complete file identity verification, repeated transaction-time checks, explicit game-specific confirmation and preview-to-apply regressions.
- Explicit application after revalidation; atomic same-store previous-value journal and read-only change history.
- Validate current baseline and candidate against recorded evidence; show read-only preview of the exact setting change.
- Read-only repeatability summary from retained comparisons; require three independent pairs and no conflicting eligible evidence.
- Conservative retest suggestions from new paired benchmarks, local CPU/GPU load hints, no automatic configuration changes.

## 0.0.25 (unreleased)
- CI: target the dedicated CachyOS runner on trusted branch pushes; use isolated Python environments, explicit native tool checks and no privileged package installation. Restore the Python 3.12 matrix with a job-local managed interpreter; both versions passed.
- Audit follow-up: verify the actual SQLite unique prefix index columns and reject partial or composite substitutes; record independent subset testing and complete stage branch ancestry review.
- Audit follow-up: pin CI action revisions and runner image, constrain baseline test tools, add dependency audit workflow and document staged branch integration and current security limitations.
- Audit follow-up: bounded SHA-256 evidence for game EXE and Proton/Wine entry files, kernel GPU module evidence, conservative benchmark guards, and read-only log storage inventory.
- Audit follow-up: persist interrupted prefix-restore intent and recover the original live tree, validate library schema and migration integrity, and close telemetry database connections on initialization errors.
- Audit follow-up: revalidate executable/runner file identities before and after preparation, omit arguments from the launch header, filter common inherited credentials, and guard removal using unregistered prefixes and installation receipts.
- Audit follow-up: protect managed Proton referenced by library games and their known prefix snapshots, preflight prefix copies, and reject irregular or unknown benchmark sample spacing.
- Explicit paired comparison of saved game launches and individual MangoHud CSV recordings.
- Recorded context and sample quality guards, scene attestation, metric deltas and cap/settings warnings.
- Local saved comparison snapshots and history; no automatic configuration changes.

## 0.0.24 (unreleased)
- Bounded native MangoHud CSV ingestion, per-recording sample statistics and independent metric plots.
- Local per-game session history with launch configuration and explicit missing/invalid recording status.
- No uploads, changes to game settings or automated benchmarking.

## 0.0.23 (unreleased)
- Per-game optional MangoHud metrics, position and font size with explicit save.
- Opt-in local recording configuration and isolated per-launch log directory; no automatic uploads in generated settings.
- Read-only GameMode status query and tool availability diagnostics; overlay-aware local compatibility signatures.

## 0.0.22 (unreleased)
- Six per-game performance policies: custom, automatic, performance, balanced, power saving and compatibility.
- Optional process-only MangoHud FPS limiter; preserve manual defaults and check required tools.
- Persist profiles in compatibility sidecar and distinguish limiter-specific launch observations.

## 0.0.21 (unreleased)
- Guided dependency review from a game's managed primary launch log and bounded detailed Proton logs.
- Fixed component allowlist and exact DLL-to-verb mappings, Winetricks history hints, manual .NET Framework 4.8 option.
- Mandatory backup before component execution; prevent implicit prefix creation or runner migration.

## 0.0.20 (unreleased)
- Explainable installed Proton ranking using matching local launch observations, explicit verdicts and current/default fallback.
- GPU selection guard and confirmation-only per-game runner update with stale configuration protection.
- No automatic runner downloads, launches, prefix changes or cross-game inference from ProtonDB summaries.

## 0.0.19 (unreleased)
- Explicit Steam AppID mapping, optional ProtonDB summary retrieval and timestamped offline cache.
- Local launch observations and manual compatibility verdicts, separate from community ratings.
- No automatic selection of Proton or changes to game settings.

## 0.0.18 (unreleased)
- Explainable Windows EXE ranking with Unity, Unreal, Godot and GameMaker layout hints and helper exclusions.
- Reopen completed installation receipts and explicitly import selected game into library with original prefix identity, storage and Proton.
- Transactional duplicate protection; no automatic launch, file move or database migration.

## 0.0.17 (unreleased)
- Explicit interactive EXE/MSI installation from analyzed plans, installed Proton and storage selection.
- Fresh permanent-prefix layout and UUID, source revalidation, managed lock, cancellation, live logs, private installation receipts and diagnostic JSON.
- Read-only post-install analysis of ordinary C: directories; no automatic game launch or library import.

## 0.0.16 (unreleased)
- Installer technology evidence independent of EXE filename (bounded Inno/NSIS markers), MSI root CLSID, heuristic InstallShield/GOG/SFX.
- Preliminary localized plans with installer architecture, associated files, possible BIN gaps and explicit unknown completeness.
- Native installer smoke assertions for actual and renamed Inno, NSIS and MSI.

## 0.0.15 (unreleased)
- Optional system libarchive extraction with bounded preflight, new private output folder, progress, cancellation, password input and ordered volumes.
- ZIP, RAR/RAR5, 7z, ISO9660 subject to native format capabilities; automatic post-extraction analysis.

## 0.0.14 (unreleased)
- Read-only signature scanner and background analysis page, automatic analysis of complete torrents and manual folder scan.
- Conservative recommendations, Windows executable candidates, installer/archive/ISO/ELF recognition and auxiliary/dependency classification.
- Cached 100% paused downloads explicitly marked as awaiting verification.

## 0.0.13 (unreleased)
- Persistent download preferences, priority queue, global bandwidth caps and file selection.
- Private resume cache including magnet metadata and preliminary progress; explicit checks remain available.
- Readable new download directories, progress bars, volume and context menu, auto-connect without auto-start.
- Modern libtorrent layout/list_files APIs when available; older 2.0 fallback.

## 0.0.12 (unreleased)
- Optional libtorrent 2.x downloads, local torrent and magnet import, explicit pause/resume, piece checking and record-only removal.
- Persistent source records, isolated download directories, progress/rates/peers/seeds/ETA and native offline test.
- No database schema changes, fast-resume cache or automatic execution.

## 0.0.11 (unreleased)
- Rule-based launch diagnosis, local log import, localized guidance, private JSON reports and explicit next-launch Proton logging.
- Distinguishes stop requests, launch failure, exit zero and unknown status; no automatic repair.

## 0.0.10 (unreleased)
- Background GPU monitoring, process-scoped NVIDIA and DRM evidence, optional device-wide metrics and session peaks.
- Private JSON report with recent samples and explicit inconclusive/multiple/other GPU observations.

## 0.0.9 (unreleased)
- Library grid/list, local covers, search, favorites, sorting, UMU session timing and latest log.
- Per-game Proton dropdown, GPU override and argument vector; quick access to EXE folder and prefix.
- Database schema 4 preserves existing entries and stable prefix keys.

## 0.0.8 (unreleased)
- Stable per-game prefix UUID, SQLite schema 3, non-destructive legacy prefix copy and automatic snapshots on runner-path changes.
- Prefix management page: storage before initialization, size, open directory, backup/restore, additional EXE and limited Winetricks via UMU.
- Existing initialized prefixes are not relocated; no external files are included in snapshots.

## 0.0.7 (unreleased)
- Local Windows game records, bounded EXE folder scan, title/runner/wrapper settings, duplicate detection, launch from library and record-only removal.
- SQLite migration to schema 2 preserves old records; reuse existing EXE/runner test prefixes.
- Disable UMU debug by default and restrict new launch log permissions to owner.

## 0.0.6 (unreleased)
- Explicit local Windows EXE launch through UMU, test prefixes, GPU preference, optional GameMode and Vulkan MangoHud.
- Background supervised process, log tail, exit code and managed-runner lock.

## 0.0.5 (unreleased)
- Local Proton discovery, custom folders, official GE-Proton release catalog and background verified installation with cancellation.
- Default runner preference and confirmed removal of managed non-default versions.
- Archive safety and checksum regression tests. No game execution yet.

## 0.0.4 (unreleased)
- GPU selection and per-process PRIME environment preview, saved preference, eight isolated simulation scenarios, JSON report copy.
- Exact selection of multiple NVIDIA GPUs is blocked pending provider mapping.

## 0.0.3 (unreleased)
- Read-only diagnostics for NVIDIA driver and VRAM, Vulkan, OpenGL/GLX, 32-bit ELF presence and optional game tools.
- GU-002 module logger lint correction.

## 0.0.2 (unreleased)
- Read-only hardware page; CPU, RAM, OS, PCI GPUs and asynchronous refresh.
- Conservative GPU classification; no launch or GPU switching yet.

## 0.0.1 (unreleased)
- Initial Qt navigation, English/Russian, themes, XDG storage, database schema and tests.
- No gaming or download features yet. Verification pending.

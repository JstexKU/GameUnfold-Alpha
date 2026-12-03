# Testing
Install with `pip install -e '.[dev]'`. Run `QT_QPA_PLATFORM=offscreen pytest` and `ruff check .`.
Manual: run gameunfold; navigate pages, change theme/language, resize and restart.
Test Wayland and X11 separately. No actual GPU/Proton test is claimed for GU-001.

GU-002: open Hardware, compare CPU/RAM and GPU PCI addresses with lscpu, free -h and lspci -Dnnk. Refresh and switch languages; close during a refresh. Unknown GPU type or VRAM is allowed if evidence is unavailable.

GU-003: open Diagnostics and compare with nvidia-smi, vulkaninfo --summary and glxinfo -B. Missing tools are allowed; check refresh, language and close while scanning. Run pytest and Ruff. ELF32 presence is not a compatibility test.

GU-004: open Graphics, confirm single real GPU with no offload variables. Switch through all synthetic scenarios, ensure simulation is labeled, copy JSON, switch back to real, verify preference persistence after restart. Actual hybrid rendering cannot be verified by simulation. Run pytest and Ruff.

GU-005: open Proton, refresh, inspect existing versions, check official releases, install a chosen release, verify the default persists after restart. Test cancellation and protected removal only on a disposable managed version. Offline tests use synthetic archives and mocked network; real download/extraction needs separate verification.

GU-006: run pytest and Ruff. Open Test launch, verify missing UMU behavior, install UMU manually if desired, refresh, choose trusted portable EXE and GE-Proton, launch without optional wrappers, close normally and inspect exit code/log. Test stop on a disposable session; real Windows execution is not simulated by unit tests.

GU-007: import an existing EXE, launch it from Library using default Proton, reopen app, edit the title, try duplicate import, scan a folder and choose an EXE, remove only the entry and confirm files remain. Test an unavailable EXE or runner. Run pytest and Ruff. Older schema is migrated without removing records; previous app versions cannot open schema 2.

GU-008: close all games, first launch an existing library game with the same EXE/Proton as before, verify the game state and prefix path, confirm original test directory remains. Create a manual snapshot, change Proton, verify identical persistent prefix and automatic snapshot, restore the previous copy and select the matching Proton before relaunch. Use a disposable game for Winetricks and auxiliary EXE tests. Choose alternate storage only before first persistent launch. Backups do not include external saves. Run pytest and Ruff.

GU-009: verify existing games/prefixes remain, grid/list, search, favorites, local cover assignment and fallback if image is missing, Proton/GPU dropdowns and argument persistence. Launch a trusted game, close normally, check UMU duration and latest log; auxiliary EXE/Winetricks must not increment main-game timing. Check quick links. GU-008 real size comparison is still pending.

GU-010: run pytest and Ruff. Launch a trusted game (e.g. Bannerlord), remain in game for at least 30 seconds, return to the Test launch page and observe current metrics, expected PCI and process evidence. Compare nvidia-smi and nvidia-smi pmon -c 1 -s u while game is active. Exit normally and inspect JSON report beside the log. If evidence is absent or several GPUs appear, do not mark renderer as confirmed. Verify short launches and absent tools do not prevent game execution. Physical AMD/Intel and hybrid hardware remain pending.

GU-011: run pytest and Ruff. In Test launch choose Analyze log file and select tests/fixtures/launch_failure.log; expect failure, missing vcruntime140.dll, Visual C++ and Vulkan guidance, and a JSON report. Launch a trusted game normally, exit and inspect automatic diagnosis. Optionally enable Detailed Proton log for the next run; verify the private per-launch directory and analysis. Do not induce destructive failures or install components merely to test detection. Raw logs may contain private data. GU-010 real temperature display and GU-008 actual size comparison remain pending.

GU-012: run pytest and Ruff. With compatible system libtorrent installed, native test creates its own local harmless payload and rechecks it without DHT or remote peers. For network smoke test use an official Linux distribution torrent or other authorized content, choose an empty location with space, resume, observe transfer, pause/restart and resume; progress may be unknown until recheck finishes. Confirm duplicate detection, file checking, completed pause and record-only deletion. Test magnet with an authorized hash separately. Native CI and live transfer are distinct checks.

GU-013: check pytest and Ruff, queue priorities with authorized small torrents, bandwidth caps, partial selection, pause/restart with cached progress and magnet metadata, explicit recheck, old directory retention, and record-only removal. Verify metadata caching and actual resume on both 2.0 and 2.1. Reducing concurrency does not stop running tasks. The five additional tests cover cache validation, queue/limits, selection and cached magnet metadata; fast-resume behavior on actual interrupted transfers still needs manual verification.

GU-014: test pytest/Ruff, inspect a trusted installed game folder, a known installer folder and a valid archive folder via Installations. Verify mixed-content guidance, candidate order, and auxiliary filtering. For authorized torrents, check completed tasks automatically appear in Installations; cached 100% requires native verification, partial selection must not auto-analyze. Explicit manual scan reads only; no launch or installation. Synthetic fixtures cover signatures and traversal limits.

GU-015: use authorized or self-created ZIP, RAR, 7z, ISO fixtures. Test destination selection, original preservation, password success/failure, cancellation, and post-extraction scan. Multi-volume and encrypted RAR/7z support depends on native library; test explicitly before claiming support. No root needed. Unit/native tests cover ZIP, traversal, links, cancellation, disk check and optional bsdtar/zip fixtures.

GU-016: native-installers generates real NSIS and WiX/MSI packages and reads official Inno Setup. Assert technology before and after renaming. Unit tests cover bounded markers, malformed headers, helper exclusions, possible companion gaps, unknown completeness and localized preview. InstallShield/GOG/SFX use synthetic markers only; real compatibility pending. No installer execution.

GU-017: process-based test fixture emulates UMU with a benign Python child writing disposable files, checks argv, prefix layout, private logs/receipts, failed/cancelled outcomes, changed input, missing components and MSI confirmation. Qt integration checks declined/confirmed dialog and subsequent scan. These do not run Windows software or validate actual UMU/Proton MSI behavior. Real trusted EXE/MSI install and detached child/runtime behavior remain pending; do not count exit zero as proof of success.

GU-018: synthetic engine-layout fixtures verify ranking and helper exclusion; simulated UMU process creates a disposable prefix, import tests preserve registry marker and original Proton, reject duplicate/failed/outside/symlink/helper cases, and reopen a saved installation through Qt. No actual Windows installer or game runtime validation in these tests.

GU-019: mocked HTTP response tests cover request URL, bounded/schema-checked summary, 404, cache TTL and offline preservation. SQLite cases verify explicit AppID mapping, local config/outcome records and manual verdict retention. Live endpoint compatibility and UI behavior on the user's system remain to verify. No background network requests or telemetry upload.

GU-020: ranking fixtures cover matching and mismatched GPU/EXE/arguments/wrappers, unconfirmed exit and cancellation, recent failure, unavailable runner, blocked/system GPU, atomic runner-only selection and Qt confirmation without launching. Actual game compatibility and performance comparisons remain hardware/runtime verification tasks.

GU-021: tests cover exact DLL mappings, unknown/.NET/system errors, history and symlink handling, detailed managed logs, backup contents, missing prefix/runner mismatch and invalid verbs, Qt review selection. Actual Winetricks execution with real Proton and component installer downloads remain unverified.

GU-022: test policy resolution, GPU kind, required tool errors, invalid limits, migration of existing compatibility rows, effective observation separation, isolated child process environment, exclusion of installer/Winetricks and Qt confirmation. Real MangoHud layer/limiter behavior, actual FPS, frame pacing and power measurements remain pending. Prior GU-021 CI 45766262537 passed 6/6.

GU-023: validate overlay choices, output paths, upload flags, recording visibility, sidecar persistence, effective signature, global status/timeout, subprocess environment and Qt save/cancel. Native MangoHud Vulkan layer behavior and actual CSV content/metrics, GameMode process registration still need practical validation. GU-022 CI 45767485948: 6/6; each Python job 281 passed/10 skipped.

GU-024: synthetic CSV fixtures based on upstream MangoHud logging.cpp header, versioned preamble, elapsed ns, invalid cells, row/file limits, symlinks, partial files, persistence/retention and Qt plotting. Actual MangoHud generated files, native runtime and measured game performance remain pending. GU-023 CI 45767975056 all six jobs passed.

GU-025: synthetic paired periodic CSV fixtures verify absolute/relative deltas, unknown sensors, context mismatch, scene confirmation, cap warning, failure/short/incomplete recordings, interval and duration differences, missing coverage, distinct sessions, persistence and Qt table. Actual MangoHud and real controlled game benchmark runs remain pending. GU-024 repeat CI 45768937426 passed all six jobs after pairwise Ruff correction.

GU-025 original CI 45769230904: all six jobs passed on 79ee0e29, both Python jobs 327 passed / 10 skipped. Audit follow-up adds reference checks, disk-space preflight and irregular/legacy sample-spacing regression tests; run CI on the follow-up before claiming verification. Real MangoHud data, actual UMU/Winetricks, physical hybrid graphics and external-process isolation remain pending.


Second audit follow-up: test changed executable/runner, credential filtering, launch-header argument omission, invalid markers, and unregistered prefix/receipt references. CI for d3ca0ea failed before recorded job steps (run 45775659230, attempts 1 and 2); new commit checks remain to verify. No real runtime validation claimed.


Third audit follow-up: regression cases simulate interruption between prefix renames, invalid journal, completed/live-preserving recovery, genuine v1 migration, incomplete current schema, unexpected unversioned DB and missing index. CI on a0b6337 (45778183398 and 45778176444) failed; job logs unavailable, so previous and new changes remain unverified by full CI. No physical power-loss test or automatic database repair.

Fourth audit follow-up adds fingerprint, context-change, legacy-evidence and read-only log inventory regressions. CI for 7348b00 failed (45779706121 and 45779696774); full CI remains unverified. Real driver versions, runtime and MangoHud validation remain pending.

Fifth audit follow-up: CI pins checkout/setup-python to verified action commit IDs, uses Ubuntu 24.04, preserves independent matrix results, and reports resolved packages. The baseline constraints reproduce known package versions only, not a security-approved or hash-locked build. The separate OSV dependency audit must complete before claiming results; CI failures before recorded steps remain unresolved. See docs/DEPENDENCY_AUDIT.md and docs/GIT_INTEGRATION.md.

## Sixth audit: independent local checks

Parent c45b4db5: GitHub Actions runs 45782085523, 45782076289 and 45782069064 failed; full CI remains unverified. In a separate Python 3.13.5 / pytest 9.0.2 environment, copied four source modules (database.py, paths.py, fingerprint.py and log_inventory.py) and matched their original Git blob IDs. The copied test_audit_evidence.py also matched exactly; test_storage.py was manually reproduced and its blob ID differed, so these are reproduced storage checks rather than a byte-exact run of the full repository suite. Initial 10 tests passed. Three additional SQLite cases (wrong column, partial unique index, multi-column index) failed before the fix and passed after checking the actual index columns and partial flag. Final subset: 13 passed; compileall passed for the copied modules and tests. No PySide6 available in the independent environment; no complete checkout, Qt UI, prefix/UMU or native integration tests were executed in this run. No actual user game files were used. Do not treat subset results as CI approval.

## Self-hosted CI transition (GU-025 audit)
The repository-specific CachyOS runner passed isolated smoke run 45789039336. CI now
targets its dedicated labels on explicit trusted branch pushes only, not pull requests
or external contributions. Keep the repository private; review workflow edits before
push, and do not expose the runner to untrusted jobs. No sudo, system package installs,
real game launches or hardware benchmark execution from CI. The host administrator
manages native dependencies separately. Each job uses a fresh venv in RUNNER_TEMP;
the torrent job deliberately uses the matching system Python binding. Missing tools
fail their native job explicitly. Current runner Python is 3.14; the former Ubuntu
3.12 matrix is not covered by this transition and must be restored separately before
claiming equivalent cross-version coverage. Dependency audit runs on relevant file
changes. The smoke test is not proof that the full project or native checks pass.

Self-hosted baseline: run 45790583807 (commit e2c7905, attempt 2) passed all five jobs.
Python 3.14: 356 passed, 8 skipped; Ruff passed; native torrent, archive and X11 smoke
passed. Installer detection passed 6/6 with NSIS, MSI and Inno fixtures including
renamed files; no Windows code executed. Dependency audit run 45789467853 passed
at its earlier workflow revision. Restore the 3.12 matrix via a pinned uv wheel and
managed CPython in a fresh RUNNER_TEMP directory; no host Python replacement,
sudo, shell installer or persistent PATH modification. The exact interpreter patch
version is logged. Native jobs still use system Python 3.14 (including its
ABI-matched libtorrent); these are not Ubuntu or real GPU/game runtime tests.
The new matrix must execute before claiming 3.12 coverage.

GU-026 first slice: isolated Python 3.13.5 / pytest 9.0.2 test_adaptive.py 27 passed, compileall passed for the new pure module and its tests. The additional saved/fresh comparison integration test and GUI changes require full CI. Synthetic evidence only. No real gaming performance test, automatic application or rollback has been verified.

GU-026 sync: inherit the GU-025 CachyOS workflows and database import spacing fix. Full adaptive integration and both Python matrix jobs remain pending at sync time.

CachyOS matrix run 45794008060 (GU-025, 75b4f04): all six jobs passed; Python 3.12 and 3.14 each 356 passed / 8 skipped, Ruff passed. GU-026 sync bf11c01 run 45794384316: both Python suites 384 passed / 8 skipped, all four native/desktop jobs passed; Ruff I001 in two UI modules failed both checks. Dependency audit 45794384180 passed. Correct the import spacing and rerun before claiming all jobs green. No real game execution or performance evidence.

GU-026 second slice: newest-first retained history (max 30 comparisons per game), exact recorded context and both configurations, reversed A/B normalization, three independent pairs minimum (six distinct launches), duplicates/reused launches excluded from counts; contradictory or inconclusive eligible pairs block consensus even if overlapping. Median relative gains are descriptive, not confidence estimates. History is derived from retained comparisons, not a permanent recommendation log. Read-only UI; current environment validation and safe application remain pending. New tests require CI.

GU-026 third slice: run 45797185824 passed 406 tests / 8 skipped on each Python and four native/desktop jobs; Ruff failed on an extra blank line in ui/telemetry.py, corrected here. Added read-only validation against fresh real hardware, effective profile, recording settings, parsed arguments and bounded executable/runner hashes; candidate must exactly reproduce tested evidence. GUI worker checks captured settings again before displaying a preview. No setting application or launches. New tests and manual GUI review pending; this is entry-file evidence, not a whole-runtime or live renderer guarantee.

GU-026 fourth slice: previous run 45799084558 passed all six jobs, 414 passed / 8 skipped on each Python, Ruff passed. New explicit apply path: confirm one change, repeat bounded hardware/file validation on worker, recheck global settings and file identity at commit, guard DB baseline and retained history in a short attached SQLite transaction under the existing manager lock. Only one database is written; previous raw value (including absent profile row or inherited runner) and new value recorded atomically with update. History UI reads latest 100 without pruning. No game/prefix or system changes, no launch, no actual rollback yet. External changes between stat and commit remain possible; launch checks remain required. New regression tests/GUI review pending.
Fresh comparison snapshots are normalized through JSON before comparing with retained rows; regression covers tuple/list equivalence and profile-side transaction failure.

GU-026 final audit follow-up: run 45807100306 passed 422 tests / 8 skipped on both Python versions and all four native jobs; Ruff import order in test_adaptive_apply.py failed and is corrected here. Verify both recorded canonical runner paths, complete executable/Proton/Wine identity coverage and exact candidate/baseline/context, recheck identities immediately before transaction commit. Application regression fixtures now run actual preview and repeated prepare using temporary EXE/runner files and injected hardware/tool availability rather than constructing a synthetic Prepared token. Explicit plain-text game-specific confirmation defaults to No. These are simulated runtime tests; physical gameplay and full interactive workflow remain pending. No version bump until the new CI run is reviewed.

GU-026 final code run 45808913561 (6c0ec9d): all six jobs passed, Ruff clean, Python 3.12 and 3.14 each 424 passed / 8 skipped. Native installer, archive, torrent and virtual X11 smoke passed. Version metadata raised to 0.0.26 development preview; version bump CI pending. Real controlled gameplay and interactive validation remain open; no stable release.

GU-027 first slice adds rollback core regression coverage for inherited Proton, absent profile, GameMode, changed default, manual edits away/back, missing runner, legacy rows, stale confirmation and atomic failure. New CI pending; no physical gameplay or prefix changes tested.

GU-026 version bump run 45811109836 passed six jobs, 424 passed / 8 skipped per Python, Ruff clean; dependency audit 45811109910 passed. GU-027 first slice run 45811285919: 433 passed / 8 skipped per Python, all four native jobs passed; Ruff F811 fixture shadowing corrected in second slice. Audit 45811285881 passed. New rollback status viewer, plain-text default-No confirmation, stale runner file checks and GUI regressions require CI. No physical game, save or prefix restoration tested.

GU-027 final audit: run 45814775931 passed 437 tests / 8 skipped on each Python and four native/desktop jobs. Five Ruff diagnostics (TRY004, SIM117, ISC004, RUF059, C408) fixed. Require all expected tracking trigger names before rollback, guard journal update, bound SQLite lock wait in preview/restore, add regression for missing tracking trigger, cross-game isolation, preserving unrelated settings and disposable game/prefix files. Trigger-name presence is not authentication against deliberate DB tampering; no physical prefix or real game tested. New CI pending; version remains 0.0.26 until reviewed.

GU-027 final code run 45816590938 (506be5c): all six jobs passed, Ruff clean, Python 3.12 and 3.14 each 440 passed / 8 skipped. Version metadata raised to 0.0.27; version-bump CI pending. Real controlled gameplay and prefix validation remain open.

GU-028 first slice: synthetic Steam response parsing, wrong ID/type rejection, URL allowlist, response size bounds, explicit request, persistent locale-separated cache and failure preservation tests. No live Steam request from CI; public endpoint is undocumented. New CI pending.

GU-027 version metadata run 45818104862: six jobs passed, 440 passed / 8 skipped per Python, Ruff clean; audit 45818104757 passed. GU-028 first slice Python 3.14 run 45818227678: 454 passed / 8 skipped; Ruff TRY004 fixed in second slice; other jobs pending at review time. Audit 45818227686 passed. New search parsing, explicit request, shared AppID compare-and-set and stale-link regressions added. Remote calls mocked, no live Steam service test. UI uses worker for online requests and default-No plain-text confirmation. Offline viewer reads cached current locale, no automatic network request.

GU-028 second slice run 45820297389 passed all six jobs, 462 passed / 8 skipped on Python 3.12 and 3.14; Ruff clean. Third slice adds explicit allowlisted cover retrieval, 4 MiB download bound, content-type and signature checks, bounded Qt raster decode and 360x540 thumbnail normalization in worker, atomic cache replacement, offline manual-first card display, and disposable tests. No live Steam request or visual review of actual cover assets yet; new CI pending.

GU-028 third slice run 45821751621: 472 passed / 8 skipped per Python, four native jobs passed; Ruff I001 in ui/covers.py corrected. Fourth slice adds per-game persistent manual metadata with blank-field Steam fallback, optimistic concurrency guards, batch offline cached catalog, card subtitles/details and escaped tooltips. New core/UI tests pending. No live Steam call or physical GUI review.

GU-028 fourth slice run 45823919652: Ruff clean, four native jobs passed, both Python versions 478 passed / 1 failed / 8 skipped. Failure caused by ATTACH URI with URI processing disabled on primary manual metadata connection. Enable URI mode, handle empty schema after failed first save, validate cached rows independently, preserve cover mappings when provider DB unavailable, add real Qt LibraryPage offline card regression. Final CI pending; no live Steam or physical visual validation. Version stays 0.0.27.

GU-028 final code run 45826100001 (a2ef078): 6/6 jobs passed, Ruff clean, 482 passed / 8 skipped on each Python version. Version metadata raised to 0.0.28 development preview; version-bump CI pending. Live Steam and visual verification remain open.

GU-029 first slice: disposable file snapshot, read-back integrity, changed payload, wrong game, link/special-file rejection, cancellation and overlap tests. CI pending. No real saves, restore, or automatic backup tested.

GU-028 version bump CI 45827865950: six jobs passed, 482 passed / 8 skipped per Python; Ruff clean. GU-029 first core run 45828034962 Python 3.14: 491 passed / 8 skipped, Ruff clean, installer and desktop jobs passed; other jobs in progress at review. Audit 45828034729 passed. Second slice adds bounded prefix discovery and explicit per-game location configuration, no automatic backup or restore. New tests pending. No real game saves inspected.

GU-029 second slice run 45830601909: 494 passed / 8 skipped on each Python, four native jobs passed; Ruff C401 corrected. Third slice adds explicit single-directory backup and history/verification GUI, cancellable worker under manager lock, bounded recent manifest summaries and corrupt-manifest display. New tests pending. No live saves, restore or deletion tested.

GU-029 third slice run 45832671359: 497 passed / 8 skipped on each Python, all four native jobs passed; Ruff I001 corrected. Fourth slice implements exact restore preview, current-state hash/identity checks, mandatory verified safety backup, staged read-back, Linux atomic directory exchange and retention of original directory, with explicit default-No UI. Regression tests exercise actual exchange in disposable directories, stale preview, wrong source, corruption, failure and interruption after exchange. New CI pending; no real saves or power-loss test. Filesystem must support renameat2 exchange; no destructive fallback.

GU-029 restore run 45834501120: all six jobs passed, 502 passed / 8 skipped per Python, Ruff clean. Automatic backup slice adds default-off per-game policy, multi-directory verified deduplication, before-launch hook under manager lock, after-exit callback under same lock only on successful uncancelled process exit and absent process group, separate result notice. New policy/dedup tests pending. Actual UMU lifecycle and escaped/detached writers remain unverified; no automatic pruning.

GU-029 automation run 45837608512: 504 passed / 8 skipped per Python; four native jobs passed, Ruff SIM102 twice and I001 fixed. Retention is deliberately non-destructive: per-game target 0 (unlimited) or 1–50 active automatic snapshots per source, explicit reviewed archival by no-replace rename; no automatic deletion or disk-space recovery. Manual/safety/legacy/corrupt copies and original directories are protected. Archived snapshots retain verify/restore access. Review limited to recent 100 entries; partial archival can occur on interruption, no data deleted. New CI pending. Actual UMU lifecycle and real saves remain unverified.

GU-029 retention run 45842093119: six jobs passed, Ruff clean, 507 passed / 8 skipped per Python. Final hardening verifies retained automatic copies before counting them; handles recursive malformed manifests, cancellable snapshot enumeration and numeric timestamp order; excludes after-exit backup time from recorded game duration, routes notices through a receiver method. Added actual controlled subprocess lifecycle under manager lock, before failure and nonzero exit regressions, archived restore, corrupt newest retention and cancellation. Final CI pending. No live UMU/real saves, no power-loss or arbitrary external-writer guarantee, no disk reclamation.

GU-029 final functional run 45845701173 (e0a8015): both Python versions 513 passed / 8 skipped; all four native jobs passed. Ruff ISC004 in the new controlled-process test corrected without changing the test command. Version raised to 0.0.29 unreleased development preview; full CI on this commit pending. Actual UMU/Wine detached writers, real saves, exact filesystem metadata and sudden power loss remain unverified. Retention archives without reclaiming disk space; no automatic deletion.

GU-029 version 0.0.29 run 45848728896: all six jobs passed, Ruff clean, 513 passed / 8 skipped per Python. Dependency audit 45848728811 passed. Live UMU and real saves remain open. GU-030 first slice is read-only bounded inventory of directories with per-file logical/allocated bytes, global inode deduplication, no-follow traversal, cancellation and filesystem capacity. Registered prefix/live, prefix backups, save backup root and approximate EXE parent targets. New CI pending; not exact physical disk use or reclaimable space, no deletion.

GU-030 second slice: initial CI 45853462821 still in progress when reviewed; new changes require new CI. Installed Proton discovery adds system Steam compatibilitytools directories (CachyOS SLR/native and other valid tools), protected from managed removal. Official CachyOS stable SLR catalog uses fixed GitHub API and requires exact release asset URLs, SHA-256 digest and SHA-512 checksum asset; x86_64 and v3 shown, no nightly/ARM/native downloads. Catalog is read-only with official release-page link, no installation or CPU selection yet. Storage target aggregation adds Proton, validated download folders, managed runner storage, download cache/state, logs, app cache and remaining prefixes; no automatic deletion. Real CachyOS archive extraction/UMU not tested.

GU-030 catalog CI 45854232203: 521 passed / 8 skipped per Python, all four native jobs passed; Ruff TRY004 corrected for external JSON. Third slice implements direct installation of official stable CachyOS SLR x86_64/x86_64_v3, exact archive/root/URL metadata, SHA-256 plus SHA-512, confined XZ extraction and conservative all-CPU flags check, under manager lock. GE installation keeps existing gzip path. No system installation or execution. Tests use synthetic XZ archives, not live multi-hundred-MiB releases. Real CachyOS archive and UMU validation remain open. Native, nightly, v4 and additional providers not enabled. New CI pending.

GU-030 CachyOS installer run 45856666974: six jobs passed, Ruff clean, 525 passed / 8 skipped per Python. Fourth slice: unified provider selector; stable UMU-Proton and modern GE x86_64 architecture-suffixed assets, exact provider URLs, SHA-256 and SHA-512 verification, confined gzip extraction allowing only exact tag or asset stem root. Older GE installation retained. Proton-EM official repository catalog only, no installation (experimental build validation pending). Actual provider archives/UMU execution not tested. New CI pending; storage UI remains next.

GU-030 provider run 45860969630: 530 passed / 8 skipped per Python, four native jobs passed; Ruff RUF100 fixed. Fifth slice replaces Storage placeholder with read-only report collection, explicit cancellable background scan, category/path/filesystem tables, Russian/English rendering, incomplete/source warnings, prior report retained on failure and coordinated close. Library queried read-only without initialization. Real Qt worker smoke test added. No cleanup, no actual disk reclamation, no live provider game test. New CI pending.

GU-030 storage UI run 45864812477: 531 passed / 8 skipped on both Python versions, four native jobs passed, Ruff import order corrected. Sixth slice adds advisory cleanup review, current default runner protection and existing library/live-prefix/snapshot/receipt references, unknown status on incomplete reference checks, old orphan download cache entries (seven days, only recognized single-link regular files), and old installation staging directories for manual inspection only. No deletion or claim of reclaimable bytes. Read-only scan is not locked against external changes; any future action must revalidate under lock. New CI pending.

GU-030 cleanup review CI 45867408019: 534 passed / 8 skipped on both Python versions; all four native jobs passed. Both checks jobs failed only Ruff RUF009 (dataclass Review default). Fixed via field(default_factory=Review), no lint suppression. Full CI on correction pending; no cleanup execution or new features in this commit.


GU-UX-001: UX-01–09 and extended personalization implementation verified through CI 45891806772 (six jobs successful). UX-10 adds a cross-page regression covering favorite game routing by identity, filter clearing, language and named-theme changes, idle storage/download guards, tools/home routing and stale detail action rejection. New CI pending. Physical desktop sizing, real game launches, real Matugen, automatic wallpaper discovery and ANSI escape interpretation are not certified by these tests.


GU-UX-002: INSTALL-01–09 verified by CI 45898195866 (six jobs successful). INSTALL-10 adds a disposable synthetic PE/Godot ZIP workflow from signature detection through explicit extraction, worker rescan, cancelled and confirmed import, and blocked launch without prefix creation. Modal input is controlled in tests; full-suite CI has a five-minute step limit and a 60-second faulthandler traceback. Final CI pending. Real Windows installer execution, runtime downloads, physical desktop usability and game-specific compatibility remain manual validation items.

GU-031 security regression baseline: CI 45910105984 on 68fd7b6 passed 6/6 jobs. Python 3.12: 640 passed / 8 skipped; Python 3.14: 636 passed / 12 skipped. All four native Bubblewrap tests passed on 3.12, skipped on 3.14 because mounting /proc returned Operation not permitted. Eight libtorrent tests are skipped in isolated Python environments but covered by the native-torrent job. GU-031.06a adds a mandatory native-isolation job (GU_REQUIRE_PID_NAMESPACE=1), and reruns the Python OSV audit with job-local temporary files. Both gates pending. Do not infer real UMU, graphical compatibility or full sandbox security from fixture tests.

GU-032 Steam integration baseline: CI 45951309114 passed 7/7, 671 passed / 8 skipped on both Python versions, desktop-smoke 32/32. Real detached Qt process and missing executable tests passed. Final combined workflow test uses a disposable installed-app manifest, actual UI scan/import, actual detached fake client, stale manifest rejection and reference-only removal while preserving existing local library data and Steam fixture files. Final CI pending. No actual Steam client, live game, login/license, real Flatpak sandbox or physical Steam Deck was tested. Manual release checklist in docs/tasks/GU-032.md.


GU-038.04b: native lifecycle 46247111863 at 1fff352 passed cold Steam Runtime 4 install, real PE, network-isolated warm PE, real child cancellation, recovery and selected file digest preservation. GU-038.05: see docs/ACCEPTANCE.md for per-format evidence and outstanding GU-039 gates. Final Linux regression pending; unchanged package formats and focused lifecycle are not rerun just for documentation/CI filter changes.

GU-038.05 closed by combined evidence: 46247508945 both Python suites 817 passed / 8 skipped, all native/desktop jobs passed after targeted retry; 46248229282 full checkout Ruff passed at corrected revision. GU-039.01 adds dedicated real provider matrix, independent from previous successful packaging and runtime checks.

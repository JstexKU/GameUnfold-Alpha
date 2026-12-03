# Known limitations and open acceptance

Updated after GU-038.04b acceptance at 1fff352; historical baseline 9afaaac2af2245e40e9c49452b824bd9b46dad7f:

- Offline Base automated networkless transaction, signature/tamper rejection and archive acceptance passed 46126412987 with CI-only signing key. Owner-downloadable full archive, trusted release signature, physical install and redistribution remain open. Host graphics compatibility is conditional.
- DEB/RPM managed UMU GUI and exact native payload Windows execution passed; actual target-distro Windows execution is blocked in rootless CI by nested proc mounts. Installed distro-native libtorrent passed in GU-039.03a (RPM 46249921887, DEB 46252270770); physical acceptance remains open.
- Wine is not a security sandbox. Bubblewrap modes retain host services and may expose host files/devices; see GU-031.
- Per-game variables are compatibility allowlisted, not a general secret store. Exact output values are filtered from captured logs; independent or encoded game output may leak. Detailed Proton logs are unavailable with active custom variables.
- Native library, driver and external runtime coverage is not equivalent to Python dependency audit coverage.
- Physical hybrid GPU, Steam Deck, ARM64 and arbitrary game compatibility are not certified by fixture CI. Real managed UMU/GE-Proton fixture execution passed; real CachyOS/UMU-Proton provider acquisition passed 46248864080, but actual graphics and arbitrary releases remain open.
- Public redistribution is blocked on licensing and release signing decisions.

Historical UX symptoms are tracked as unverified audit leads in GU-UX-004, not confirmed current defects. See BACKLOG.md and ACCEPTANCE.md for evidence and next actions.

- AppImage real native extract-and-run passed; FUSE and physical target-distro execution remain open.
- Runtime update disable is not offline mode. Warm offline native launch and cancellation passed, but runtime repair and full runtime rollback are not certified; first-download interruption/retry passed the specific GU-039.02 fixture. UMU owns shared runtime data; GameUnfold does not delete it.
- Offline ProtonFixes may log optional network failures; one successful Windows fixture does not guarantee offline support for every game.

- GU-039.01 logs recorded UMU-Proton amdxcffx64.dll copy and CachyOS FSR4 warnings. Both real Windows marker tests passed; graphics/upscaling behavior is unverified.

- GU-039.02 initial transfer cancellation/recovery passed 46249521289. This closes the tested interruption scenario, not byte-range resume, arbitrary update rollback or complete runtime repair.

- GU-039.04d passed actual Windows per-game environment and Bubblewrap PID isolation (46267860580). Live console forwarding absent; redaction verified via replay of actual PE report, not a live Windows console. Independent game logs remain outside guarantee.
- Physical checklist and artifact revision/availability constraints: [PHYSICAL_ACCEPTANCE.md](PHYSICAL_ACCEPTANCE.md). No new physical pass.

- GU-039.06 reconciled 2026-11-29. Combined CI evidence does not certify a single release candidate. GU-039.05 remains open; GU-040 preparation only. Licensing, advisory status, native inventory, trusted signatures and candidate provenance remain release gates.

- GU-040.01 preliminary [license inventory](LICENSE_INVENTORY.md) delivered. Project license, Qt module/embedded wheel terms, exact native payloads, Flatpak UMU GPL obligations, full Offline Base redistribution and corresponding source/notice delivery remain unresolved. No license or publication authorization inferred.

- GU-040.02: official CVE-2026-116337 Qt advisory requires a verified patch; public PySide6 6.12.1 wheel not confirmed on 2026-11-29. Release remains blocked; exact installed/declared dependency audit started, independent native and embedded artifact review pending.

- GU-040.02 OSV identified stale Flatpak build-tool pins (46277353319); corrected versions pending affected packaging/audit validation. Embedded Qt 6.12.0 still blocked by independent advisory gate; do not rerun unchanged for green status.

- GU-040.03a–e preliminary provenance inventories passed/reconciled; see [PROVENANCE_EVIDENCE.md](PROVENANCE_EVIDENCE.md). Same application source tree across evidence but differing exact revisions; no candidate reproducibility or complete native/transitive SBOM, license/security clearance or full Offline Base distribution. All remain release gates.

- GU-040.04 preliminary signing design and disposable verification fixtures passed: manifest 46282595033, DEB/RPM 46282913244, AppImage/Flatpak 46284329615; historical Arch/Offline Base 46126412987. See [SIGNING_POLICY.md](SIGNING_POLICY.md). No production signing identity, same-SHA signed release, RPM repository metadata test, or owner approval. Physical, licensing and security blockers unchanged.

- GU-040.06 NO-GO recorded in [RELEASE_READINESS.md](RELEASE_READINESS.md). PyPI still shows PySide6 6.12.0 highest release on review; no patched 6.12.1 wheel verified. New upstream CVE-2026-123706 (VectorImage, specific embedded GPU conditions) needs exact module/payload review; no demonstrated reachability. Native, legal, signing and physical gates unchanged.

- Physical main-PC report: initial GameMode CPU/GPU configuration issues, CPU activation/restoration verified after owner configuration, GPU optimizations intentionally disabled. Custom MangoHud works in Bannerlord; original empty default HUD cause unknown. Repeated QtWaylandTextInputv3 warnings observed with working GUI. These are diagnostic/audit leads, not confirmed launcher defects. See PHYSICAL_ACCEPTANCE.md section 8.

- GU-039.05a: GameMode read-only hints for session group, CPU0 governor and available modes, system GPU opt-in/DRM card selection and legacy gpu_vendor option. No complete effective daemon config or Polkit test, no host changes; Flatpak skips host inspection. CI pending.

- GU-039.05a Linux 46292954544 functional results passed; two earlier evidence-script lint issues corrected without changing application code. Arch 46292954558 live UMU download timed out after package build/isolated install; retry only failed job. CI evidence reconciliation pending.

- GU-039.05a combined CI passed. GU-039.05b: visible default HUD passes explicit built-in configuration (no global config inheritance); user-custom HUD and hidden limiter unchanged. This is a deterministic default, not proof of the cause of the initial empty HUD. Physical recheck pending. Upstream configuration reference https://github.com/flightlessmango/MangoHud/blob/master/README.md .

- GU-039.05c: upstream Qt disableSurface warning corresponds to tracked/requested surface mismatch; source review does not establish application fault. [Qt Wayland triage](diagnostics/QT_WAYLAND_TRIAGE.md) and independent Qt-only focus probe prepared; native reproduction pending. No warning suppression or forced backend.

- GU-039.05c: owner screenshot confirms identical disableSurface/enableSurface warnings in standalone Qt-only probe on native Wayland; text fields and combo functional. Independent reproduction confirmed, precise upstream root cause and XCB comparison unknown. Triage complete; no production change or suppression. Continue GU-040.06a; physical basic HUD recheck remains open.

## Alpha checkpoint — 2026-12-01

The 0.1.0a1 candidate at e51e400 passed native Arch CI, Python OSV scan and Qt 6.12.1 version gate, exact package/source review and disposable signing rehearsal. Historical embedded Qt 6.12.0 statements above are not current candidate results. Native transitive and external runtime security, source/rights clearance, production signature and physical acceptance remain open. See [Alpha testing](ALPHA_TESTING.md) and [owner acceptance](ALPHA_OWNER_ACCEPTANCE.md).

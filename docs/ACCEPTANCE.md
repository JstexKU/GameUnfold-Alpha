# Acceptance matrix

Automated green CI is not physical certification. Record machine, distro, GPU/driver, source SHA, package format, Proton/UMU version, scenario, result and evidence for each actual run. Never mark a machine passed without evidence.

| Platform | Intended coverage | Evidence / state |
| --- | --- | --- |
| GIGARCH Ryzen 5 5600 / RTX 5070 / 32 GB | Modern NVIDIA, Vulkan, game launch and performance | Pending consolidated acceptance |
| MSI Ryzen 5 2600 / RTX 3060 Ti / 16 GB | Self-hosted CI, real desktop and game launch | CI confirmed; physical game matrix pending |
| ARCHXEON Xeon E3-1230 v3 / GTX 1060 / 8 GB | Older GPU and constrained resources | Pending |
| MaiBook M Ryzen 5 PRO 4650U / AMD iGPU / 16 GB | AMD graphics, mobile UI | Owner reported install, Proton download, Steam scan, torrent download and local launch; versions/evidence not fully recorded |
| Orange Pi 3B RK3566 ARM64 | Experimental architecture feasibility | Not supported/release-certified |
| Older PCs | Minimum requirements | Pending |
| Steam Deck (when available) | SteamOS desktop/game mode, controller, scaling | Physical acceptance pending |
| Hybrid GPU machine (when available) | Actual adapter selection and rendering | Pending |

## Scenario gates

- Installation, reinstall, uninstall, distinct-version upgrade, SQLite migrations, XDG data preservation and rollback.
- Arch compact and Offline Base; Ubuntu 24.04 DEB, Fedora 44 RPM; AppImage and Flatpak.
- Offline Base: clean network-disabled dependency resolution and GUI startup, signature/tamper rejection, no driver replacement.
- Steam discovery/artwork, local import, torrent restart/resume, representative archive/ISO and EXE/MSI installer workflows.
- GE-Proton, Proton-CachyOS, UMU-Proton actual acquisition, cancellation, execution and safe removal; Proton-EM only after evaluation.
- Per-game environment: child inheritance, disabled entries, trust changes, installer separation, actual Bubblewrap and backup/import.
- Graphics, audio, GameMode, MangoHud, save backup/restore, logs, storage cleanup, controller and localized themes.
- Security and release gates: current dependency audit, provenance, known limitations, licensing/signing.

## GU-038 automated evidence (recorded revisions)

| Scope | Passing run | Limits |
| --- | --- | --- |
| Native managed UMU, actual EXE/NSIS/MSI, corefonts, adoption and launch | [46245729688](https://github.com/JstexKU/GameUnfold/actions/runs/46245729688) | Fixtures, not arbitrary games/installers or hardware certification |
| Pacman-installed Arch payload | [46245729647](https://github.com/JstexKU/GameUnfold/actions/runs/46245729647) | Disposable root, not clean physical OS |
| Ubuntu DEB | [46202600558](https://github.com/JstexKU/GameUnfold/actions/runs/46202600558) | Installed GUI/lifecycle; Windows on native extracted payload, nested proc blocked |
| Fedora RPM | [46204956365](https://github.com/JstexKU/GameUnfold/actions/runs/46204956365) | Installed GUI/lifecycle; Windows on native extracted payload, nested proc blocked |
| AppImage | [46207649865](https://github.com/JstexKU/GameUnfold/actions/runs/46207649865) | Offline target smoke and native real UMU/PE via extract-and-run; no physical FUSE |
| Flatpak | [46207649798](https://github.com/JstexKU/GameUnfold/actions/runs/46207649798) | Bundled runtime path, not physical GameMode/GPU |
| Native Runtime lifecycle | [46247111863](https://github.com/JstexKU/GameUnfold/actions/runs/46247111863) | Cold install, warm offline, cancellation/recovery, selected file digests; no first-download interruption |

These results belong to the respective source revisions, not a single final release artifact. GU-039 must record actual machine, driver, game and version evidence separately, including real provider acquisition, distinct-version migration and cold-download cancellation. Stage-closing combined evidence: Linux 46247508945 (817 passed / 8 skipped per Python, native-managed-umu retry job 141299916323 passed) plus corrected full-checkout Ruff 46248229282. Old Linux run remains failed for the superseded lint diagnostic; no claim of a single green final revision. GU-039 in progress.

GU-039.01: [46248864080](https://github.com/JstexKU/GameUnfold/actions/runs/46248864080) both stable x86_64 providers passed live catalogs, actual download cancellation, checksum-verified installation, native Windows fixture and guarded removal. Physical graphics and arbitrary games remain open. .02 first-download interruption CI pending.

GU-039.02: [46249521289](https://github.com/JstexKU/GameUnfold/actions/runs/46249521289) actual cold Steam Runtime 4 transfer interrupted after 64 KiB, upstream retry verified and Windows PE executed in same state. Byte-range resume not certified. .03a installed native torrent on Ubuntu/Fedora pending.

GU-039.03 automated acceptance: installed native torrent RPM [46249921887](https://github.com/JstexKU/GameUnfold/actions/runs/46249921887) (RPM job only), corrected DEB [46252270770](https://github.com/JstexKU/GameUnfold/actions/runs/46252270770); historical wheel upgrade [46253183107](https://github.com/JstexKU/GameUnfold/actions/runs/46253183107); distinct DEB/RPM source revision upgrade [46253648388](https://github.com/JstexKU/GameUnfold/actions/runs/46253648388); historical SQLite schema 1/2/3 to 4 and rollback [46254547649](https://github.com/JstexKU/GameUnfold/actions/runs/46254547649). Prior status lines are historical. Physical upgrade and power-loss behavior remain unverified. .04 real GameMode service probe pending.

GU-039.04a: [46255668823](https://github.com/JstexKU/GameUnfold/actions/runs/46255668823) actual GameMode registration and release with private D-Bus and synthetic UMU endpoint. Physical performance and real Windows+GameMode remain open. Native MangoHud software-rendering probe pending.

GU-039.04b: [46258567411](https://github.com/JstexKU/GameUnfold/actions/runs/46258567411) actual MangoHud Vulkan layer, FPS cap, CSV recording and hidden HUD under software rendering. Physical GPU/Windows still open. .04c live Steam Store and CDN probe pending.

GU-039.04c live Store/CDN: [46264572670](https://github.com/JstexKU/GameUnfold/actions/runs/46264572670) passed both metadata languages, actual portrait CDN fallback and cancellation. Bulk missing-cover feature CI pending.

GU-039.04c bulk: [46266290579](https://github.com/JstexKU/GameUnfold/actions/runs/46266290579) 25 targeted tests per Python version and full-tree Ruff; earlier Linux 46265073287 820 passed/8 skipped per version with corrected failure; six native/desktop jobs and Arch 46265073249 passed. Combined evidence. Physical UI pending. .04d actual Windows environment probe pending.

GU-039.04d: [46267860580](https://github.com/JstexKU/GameUnfold/actions/runs/46267860580) both real Windows PE environment markers, independent games, disabled entries absent, actual Bubblewrap PID namespace and ordinary library backup exclusion. Windows console not forwarded; actual PE report replay through production BoundedLog proved redaction, not live Windows console. GU-039.01–04 automated scope complete by combined evidence; [GU-039.05 physical acceptance](PHYSICAL_ACCEPTANCE.md) prepared, physical execution pending.

## GU-039.06 final evidence register (2026-11-29)

Rechecked 14 workflow records and job conclusions via GitHub API. This supersedes historical pending-status statements above. No reruns or new hardware observations.

| Gate | Actions run | Source | Verified scope | Remaining limit |
| --- | --- | --- | --- | --- |
| .01 | [46248864080](https://github.com/JstexKU/GameUnfold/actions/runs/46248864080) | `05c4887` | Both provider jobs passed | Physical GPU/real games |
| .02 | [46249521289](https://github.com/JstexKU/GameUnfold/actions/runs/46249521289) | `b3b5909` | Initial download cancellation and retry | Byte-range resume, arbitrary repair |
| .03a RPM | [46249921887](https://github.com/JstexKU/GameUnfold/actions/runs/46249921887) | `7337006` | Job 141305608801 passed; workflow failed on DEB | Physical OS |
| .03a DEB | [46252270770](https://github.com/JstexKU/GameUnfold/actions/runs/46252270770) | `d00a15b` | Job 141312958341 passed | Physical OS |
| .03b wheel | [46253183107](https://github.com/JstexKU/GameUnfold/actions/runs/46253183107) | `398cf7f` | Actual 0.0.29 → 0.0.30 data upgrade and restore | Physical upgrade |
| .03b packages | [46253648388](https://github.com/JstexKU/GameUnfold/actions/runs/46253648388) | `7b4095e` | Both distinct-source DEB/RPM upgrades passed | Same application version |
| .03b schema | [46254547649](https://github.com/JstexKU/GameUnfold/actions/runs/46254547649) | `71f4634` | Historical schema 1/2/3 → 4 and rollback passed | Power loss |
| .04a | [46255668823](https://github.com/JstexKU/GameUnfold/actions/runs/46255668823) | `65aab43` | GameMode service registration and release | Physical Windows performance |
| .04b | [46258567411](https://github.com/JstexKU/GameUnfold/actions/runs/46258567411) | `5cc81c6` | MangoHud software Vulkan/FPS/CSV | Physical GPU |
| .04c live | [46264572670](https://github.com/JstexKU/GameUnfold/actions/runs/46264572670) | `0dbe7dc` | Live Store EN/RU and CDN fallback | User-specific network |
| .04c regression | [46265073287](https://github.com/JstexKU/GameUnfold/actions/runs/46265073287) | `c51e25d` | Six native/desktop jobs passed; both Python jobs failed before correction (820 passed, 8 skipped, 1 failed each) | Not a green workflow |
| .04c Arch | [46265073249](https://github.com/JstexKU/GameUnfold/actions/runs/46265073249) | `c51e25d` | Arch build passed | Earlier than corrective revision |
| .04c correction | [46266290579](https://github.com/JstexKU/GameUnfold/actions/runs/46266290579) | `b3929d1` | Both Python versions: 25 targeted tests and whole-tree Ruff passed | Not full suite on final SHA |
| .04d | [46267860580](https://github.com/JstexKU/GameUnfold/actions/runs/46267860580) | `e347ad4` | Both real Windows PE reports passed; pipe replay redaction | No forwarded Windows console |

**Disposition:** .01–.04 automated scope complete by combined evidence. .05 physical execution deferred and OPEN. .06 reconciliation complete. GU-039 as a whole is not physically accepted. No single final-revision full-suite/packaging certification. GU-040 preparation may proceed; public release remains blocked. See [GU-040 plan](tasks/GU-040.md) and [physical acceptance](PHYSICAL_ACCEPTANCE.md).

## GU-040.06 readiness review (2026-11-29)
See [RELEASE_READINESS.md](RELEASE_READINESS.md). Linux CI 46279187022 passed 8/8; src/tests/pyproject/requirements match reviewed head by Git object identity. Preliminary inventories, signature fixtures and private documentation completed; release decision NO-GO. Exact single-revision candidate, complete security/licensing, actual signatures, physical and owner approval remain open. No new physical or candidate PASS.

## GU-039.05 first physical report
Owner reports 11/12 compact checklist items PASS on main CachyOS/RTX 5070 PC; GameMode/MangoHud pending. See [physical acceptance](PHYSICAL_ACCEPTANCE.md) for exact report and unverified subscenarios. Fresh Arch package CI 46286764802 passed; actual package install not established by this report. Partial physical acceptance only.

## GU-039.05 GameMode/MangoHud follow-up
Owner screenshots confirm functional integration in Bannerlord on main RTX 5070 PC after system configuration and custom HUD settings. Compact checklist 12/12. Full comparative benchmark and remaining physical gates open; see PHYSICAL_ACCEPTANCE.md section 8.

# GameUnfold — remaining work

**RELEASED — GameUnfold v0.1.0-alpha.1.** [Public GitHub prerelease](https://github.com/JstexKU/GameUnfold-Alpha/releases/tag/v0.1.0-alpha.1). The exact Arch package passed the 11 owner checks. After publication all 31 release assets and three signatures verified through public access, and all 645 files in the tagged source tree matched the pinned inventory.

For the current Alpha support scope and limitations, see the [release notes](docs/alpha-release/ALPHA_RELEASE_NOTES.md). The entries below are historical development records retained from the exact source snapshot.

Baseline: 9afaaac2af2245e40e9c49452b824bd9b46dad7f, Linux CI 46084587243 and Arch build 46084587181 passed. This register supplements ROADMAP.md; it does not certify completion. Reconcile each reported symptom against current source and tests before changing code.

| ID | Remaining work | State |
| --- | --- | --- |
| GU-UX-004 | Launch navigation, torrent resume, Steam artwork and AppID stability, localization, themes and scaling | Automated follow-ups passed; physical UI/CDN pending |
| GU-035.06 | Physical install, signing, redistribution and obtaining the development archive for owner testing | Automated CI passed 46126412987; physical/release open |
| GU-036 | Actual Ubuntu/Fedora runtime and physical validation | Installed native libtorrent and distinct package upgrade passed; target Windows runtime/physical open |
| GU-037 | Physical AppImage/Flatpak acceptance, GameMode, graphics/controllers and release signing | Automated packaging and CI passed; physical/release open |
| GU-038 | Integrity-checked managed UMU/Proton/runtime acquisition and updates; preserve system alternatives | .01–.02a CI passed; .03 real native acquisition/GUI passed 46190600092; Windows probe and Ruff correction passed 46194183611; NSIS/corefonts passed 46196626195; real MSI installation passed 46197236263; ordinary PE MSI adoption and launch passed 46197845117; torrent/GUI/content-analysis corrections passed 46199105630; Arch installed-package UMU passed 46200189478; DEB 46202600558 and RPM 46204956365 passed; AppImage 46207649865 and Flatpak 46207649798 passed; .03 complete with target-runtime/FUSE limitations; .04a passed; .04b passed 46247111863; .05 combined regression evidence passed (Linux 46247508945 attempt 2 and Ruff 46248229282); automated scope closed |
| GU-039 | Consolidated real-world and automated acceptance, migration and recovery; actual target runtime, FUSE, cold-download cancellation, live catalog/provider and hardware gates | Automated .01–.04 passed by combined evidence; .06 reconciled; .05 partial owner physical report (12/12 compact functional checklist; comparative PHY-06 benchmarks and remaining full PHY scenarios open); see docs/PHYSICAL_ACCEPTANCE.md |
| GU-040 | Licensing, signed release artifacts, documentation and release readiness | Preparatory cycle .06e1–e9 delivered; public release NO-GO, exact candidate/security/source/notice/trust/physical/authorization gates remain open. See docs/RELEASE_REMEDIATION.md |
| GU-041 | Physical game compatibility, backup/import and sandbox limits | Actual Windows environment/Bubblewrap fixture passed 46267860580; physical open |
| GU-005/GU-030 | Proton-CachyOS and UMU-Proton physical compatibility; Proton-EM evaluation before enabling installation | Real provider fixture acceptance passed 46248864080; physical/EM open |
| GU-033 | Physical Steam Deck and controller acceptance | Automated CI previously passed; physical open |

Do not redistribute driver payloads in Offline Base or bypass package dependency/signature checks. No GitHub-hosted runners. Record new reports here with reproduction, evidence, task ID and disposition. Status vocabulary: reported, reproduced, implemented, CI passed, physically verified, release-ready. A report alone is not a confirmed defect.

Sources: existing ROADMAP.md, docs/TESTING.md, task records, and reconstructed project conversation notes. Historical chat coverage is incomplete; missing reports may be added without renumbering tasks.

- GU-UX-004 follow-up: explicit bulk network retrieval of missing covers implemented for mapped local games and Steam references; consent, cancellation, manual-artwork preservation and local-first cache lookup. CI passed 46266290579 (GU-039.04c); physical UI pending.

- Main PC follow-up: read-only GameMode diagnostics improvements, initial empty default MangoHud and repeated QtWaylandTextInputv3 warnings are audit leads; investigate before code changes. Configured custom HUD and GameMode functional integration passed.

- GU-039.05a: read-only GameMode diagnostic hints implemented in Library > Check tools. System files and CPU0 sample only; no permission changes or optimization requests; CI pending. Default MangoHud and Wayland warnings remain separate audit leads.

- GU-039.05a Linux 46292954544: all functional tests passed (827 passed/8 skipped each Python, six other jobs passed); whole-tree Ruff failed only on two earlier provenance/signature scripts. Correct explicit check=False and re.MULTILINE alias, targeted lint pending. Arch 46292954558 failed on live UMU download read timeout after build/staged install; retry failed job at original SHA, not a diagnosed application regression.

- GU-039.05a complete by combined evidence: Linux 46292954544 functional pass 827/8 per Python and six other jobs; lint 46293725423 passed, Arch 46292954558 attempt 2 passed. GU-039.05b: visible basic MangoHud now explicitly uses built-in metrics without global configuration, custom settings and hidden limiter preserved; changed observation signature for basic visible HUD. CI pending; physical empty-HUD cause not established, targeted owner recheck needed.

- GU-039.05b Linux 46294152709 attempt 2 and Arch 46294152937 passed; first UMU timeout recovered. Standard HUD physical recheck pending. GU-039.05c Qt-only manual reproduction probe and [triage](docs/diagnostics/QT_WAYLAND_TRIAGE.md) added; native Wayland cause unverified. No production focus change or warning suppression.

- GU-039.05c: owner screenshot confirms identical disableSurface/enableSurface warnings in standalone Qt-only probe on native Wayland; text fields and combo functional. Independent reproduction confirmed, precise upstream root cause and XCB comparison unknown. Triage complete; no production change or suppression. Continue GU-040.06a; physical basic HUD recheck remains open.

- GU-040.06a1: exact cached Qt wheel scope inventory and Essentials-only source GUI probe pending; no dependency/package changes yet. Next evaluate evidence and target package-specific changes. Security/licensing gates remain open.

- GU-040.06a1 passed 46297236815; .06a2 DEB/RPM staged Essentials-only dependencies, actual installed runtime checks and package size measurement implemented, targeted package CI pending. No public release or Qt advisory clearance.

- GU-040.06a2 RPM passed 46325398380 (76083955 bytes). DEB 46325398341 built 59021150 bytes but missing system Kerberos GSS-API library in installed QtNetwork smoke; added real package dependency, new DEB validation pending. No RPM rerun.

- GU-040.06a2 both formats passed: DEB 46326650619 59020964 bytes, RPM 46325398380 76083955 bytes. .06a3 AppImage reduced Essentials-only staging and stronger smoke implemented; CI pending. Flatpak unchanged.

- GU-040.06a3 AppImage passed 46328032753, 115567096 bytes (historical 152504824). .06a4 Flatpak Essentials-only pins and exact runtime smoke implemented, permissions and existing runtime tests retained. CI pending; final comparison and legal/security review open.

- GU-040.06a4 Flatpak first build failed installed QtNetwork import: missing Kerberos GSSAPI. Added pinned MIT Kerberos 1.22.3 native module and runtime/notice checks, no expanded permissions. Retry Flatpak only.

- GU-040.06a4 Flatpak passed 46330927038; .06a5 comparison completed in docs/QT_PACKAGE_SIZE_COMPARISON.md. All four optimized package workflows passed; next .06a6 remaining Qt/Kerberos license and advisory scope. Release still blocked.

- GU-040.06a6: [remaining Qt/Kerberos review](docs/QT_REMAINING_REVIEW.md) prepared, official references checked 2026-11-30. Qt 6.12.0 advisory gate remains blocked. Targeted cached wheel name/notice inventory pending; no package rebuild or license clearance.

- GU-040.06a6 exact wheel audit passed 46332401798: VectorImage and several other review modules remain. .06a7 disposable ELF dependency graph and explicit group removal trial with GUI/own keyboard smoke pending. No production pruning or release approval.

- GU-040.06a7 passed 46333778801; virtual keyboard trial removed 5126533 bytes, both GUI backends and own keyboard passed. .06a8 expands explicit tooling closure in disposable venv only; CI pending. Release remains blocked.

- GU-040.06a8 passed 46337482724: four groups removed 18778244 unpacked bytes; GUI/keyboard passed. .06a9 server-only Wayland closure trial pending; client protected, release blocked.

- GU-040.06a9 passed 46359638115: all five groups removed 21978576 unpacked bytes. .06a10 isolated headless Wayland client test pending; no host changes or production pruning.

- GU-040.06a10 six workflows passed (AppImage/RPM attempt 2); Weston absent, Wayland smoke skipped. .06a10b mandatory isolated container Wayland probe pending.

- GU-040.06a10b passed 46363853054 actual Wayland GUI and keyboard. .06a11 AppImage-only staged integration pending; release blocked.

- GU-040.06a11 AppImage passed 46364667681 after binutils correction; .06a12 DEB-only staged pruning pending.

- GU-040.06a12 run 46365831374 job 141671332527: pruning 148 files / 21978576 bytes and DEB build (53188090 bytes) passed, installed smoke failed because manifest under /usr/share/doc was absent. Likely container documentation exclusion, not confirmed. Move runtime verification manifest to /opt/gameunfold, assert archive membership and purge removal. Retry DEB only; no final acceptance yet.

- GU-040.06a12 DEB passed 46366302244 (53187788 bytes); .06a13 RPM-only staged pruning pending.

- GU-040.06a13 RPM passed 46367152898 (68247617 bytes); .06a14 Flatpak-only staged pruning pending.

- GU-040.06a14 Flatpak passed 46367966189 (57911664 bytes); .06a15 four-format comparison recorded. Automated Qt payload reduction complete. Dependency audit 46367966188 intentionally blocked by CVE-2026-116337; next verify patched Qt supply/provenance. Release NO-GO.

- GU-040.06b1 official stable Qt wheel supply review complete; patched pair unavailable, gate remains blocked. Continue native license inventory independently.

- GU-040.06c1: inventory exact accepted DEB/RPM artifacts 15352822820 / 15352648929, verify archive digest, package checksum and source revision, read ELF tags and notice candidates without executing payload or rebuilding. Name matching is not loader resolution or license/security clearance. CI pending.

- GU-040.06c1 inventory run 46371643863 passed both accepted artifacts: 235 ELF files, 77 external/unresolved SONAME names and zero notice candidates each. This is name matching and filename-based notice discovery only, not evidence of missing runtime libraries or license clearance. Runtime lint 46371643890 identified five issues (three import formatting, loop binding, unused dict value); corrected without changing package content semantics. CI path triggers may automatically repeat affected inventory/packaging checks; no manual replay.

- GU-040.06c1 all six follow-up CI runs at d633177 passed. .06c2 AppImage-only inventory uses accepted artifact 15355582183 at d633177, verifies ZIP and package hashes and exact embedded runtime prefix; extracts SquashFS without executing AppImage, inventories ELF and notice candidates. Separate script avoids retriggering DEB/RPM inventory. CI pending. Runtime prefix and extraction assumptions require validation.

- GU-040.06c2 run 46377320259 failed after both artifact/package SHA256 checks passed: no SquashFS boundary with exact upstream runtime prefix hash. Correct boundary derivation using ELF64 section table end and SquashFS superblock bounds, record actual prefix hash and explicit upstream mismatch as OPEN provenance finding. No runtime identity clearance, no package rebuild; retry only AppImage inventory.

- GU-040.06c2 AppImage inventory 46378913189 job 141713010533 passed: ELF-derived SquashFS offset 944632, 376 ELF files, one notice candidate, 44 external/unresolved names. Exact runtime prefix hash mismatch remains OPEN; full artifact and package hashes passed. .06c3 inspect accepted Flatpak artifact 15355283451 from d633177 in temporary OSTree repo, no installation or rebuild; verify commit, ELF, Qt exclusions, Kerberos notices and UMU zipapp member names. CI pending; no licensing/security clearance.

- GU-040.06c3 Flatpak inventory 46389998390 and lint 46389998376 passed: 253 ELF files, 24 notice candidates, 79 external/unresolved names. .06c4 reconciles historical Arch and Offline Base report artifacts 15317810825 and 15318462359 by exact archive SHA256 and internal checksums, compares direct versions/roles and snapshot license labels, preserves 322-package metadata and 124 notice gaps. This is historical metadata reconciliation only, not fresh ELF inventory of all snapshot packages or license/security clearance. No rebuild or manual CI replay. Pending CI.

- GU-040.06c4 reconciliation 46391064040 and lint 46391063969 passed. .06c5 consolidates five SHA256-verified report archives into a six-format native register, including ELF digest and external-name indexes and explicit open findings. Historical mixed revisions, not full native SBOM, advisory or license clearance. CI pending; no rebuild.

- GU-040.06c5 consolidated register 46391353275 and lint 46391353188 passed: 1099 ELF occurrences, 399 distinct SHA256 digests, 80 distinct external/unresolved names, eight open findings, artifact 15363851280. .06d1 creates review queues from exact verified register, preserving unknown identities/licenses/source obligations and owner decision. No license text substituted, no package rebuild, no release authorization. Next .06d2 obtain exact Qt wheel notices and review remaining module source obligations. CI pending.

- GU-040.06d1 CI 46391656400 and lint 46391656171 passed. .06d2a obtains original source notice candidates from official PySide setup and QtBase 6.12.0 archives, pinned SHA256 from Qt mirrorlist pages (099c1a597cf33c1b000e11cf68a0b82d216fb802bf81726efc720394f10c7751 and a951bd163c7b80fc6b8c88d7668fb56abf91c152373e13c10666763238131307). No signature or exact wheel build correspondence claim. Wheel notice search previously zero. Other Qt modules and attribution mapping pending; no release permission or application license decision. CI pending. Sources: https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/pyside-setup-everywhere-src-6.12.0.tar.xz.mirrorlist and https://download.qt.io/archive/qt/6.12/6.12.0/submodules/qtbase-everywhere-src-6.12.0.tar.xz.mirrorlist .

- GU-040.06d2a run 46394563112 passed: ftp.fau.de downloads verified, 23 PySide/Shiboken and 159 QtBase notice candidates. .06d2b gathers notices for qtdeclarative, qtsvg, qtwayland, qtshadertools, qttools, qtimageformats, qt5compat, qttranslations. Official Qt HTTPS checksum sidecars obtained at run time, recorded in report and enforced against mirror bytes; not pre-pinned independently nor signature-verified. Separate workflow avoids replay of .06d2a. Module selection is preliminary, exact binary/source attribution and remaining families pending. CI pending.

- GU-040.06d2b run 46395374234 and lint 46395374241 passed after regex fix. Eight modules supplied 132 notice candidates, plus 182 from .06d2a, total 314. .06d2c reconciles exact report artifacts 15363854657 and 15365544504, validates each original notice hash, indexes duplicates and parses attribution JSON without asserting binary correspondence. CI pending; no rebuild, no upstream re-download or release clearance.

- GU-040.06d2c CI 46396105352 and lint 46396105346 passed: 314 notice candidates, 223 distinct hashes, 120 attribution entries, seven nonstandard JSON findings retained OPEN. .06d2d maps verified source archive candidates to Qt-related native ELF paths by filename, records unmatched candidates and source-delivery obligations; no claim of exact corresponding source, license clearance or release authorization. CI pending. No rebuild or upstream archive download.

- GU-040.06d2d run 46396423220 and lint 46396422962 passed: 940 Qt-related ELF occurrences, 608 unmatched by filename rules, 332 candidates only. All require exact source correspondence review. .06d2e assembles private evidence kit from four verified report artifacts, preserves all 314 original files (223 digests), attribution and source obligation reports and explicit NO-GO limitations. This is not a distributable THIRD_PARTY_NOTICES set. No rebuild, no source archive re-download. CI pending.

- GU-040.06d2e kit 46396774717 and lint 46396774786 passed; preparatory Qt notice evidence complete, actual corresponding source and license obligations still OPEN. .06d3a compares pinned upstream AppImage runtime 20251108 with embedded prefix of verified artifact 15355582183, records byte ranges and ELF section intersections; no inference of authorized transformation yet. No package rebuild or execution. CI pending.

- GU-040.06d3a CI 46397319603 and lint 46397319534 passed: upstream and embedded runtime both 944632 bytes, exactly 16 differing bytes in one range. .06d3b1 classifies that range from exact report artifact 15369775133, records section intersections and layout equality; exact appimagetool source transformation still OPEN. No binary download/rebuild/re-execution. CI pending.

- GU-040.06d3b1 CI 46397993957 and lint 46397993726 passed. Exact range [932096,932112) intersects only .digest_md5, no executable section intersections, identical section layout. .06d3b2 inspected upstream appimagetool tag 1.9.1 resolved to commit 8c8c91f762b412a19f4e8d2c4b35afb98f2d7c81 via GitHub API: src/appimagetool.c calculates digest, seeks to .digest_md5 and writes exactly 16 bytes; src/digest.c implements digest calculation. Evidence supports expected packaging transformation; not independent recomputation of embedded MD5, not cryptographic authentication or corresponding-source proof. No new CI needed for documentation-only reconciliation. Runtime and static dependency licensing remains OPEN.

- GU-040.06d3c1: inspected type2-runtime 20251108 tag commit dd6cebedcbddde9c82f89b011e8e1d40b6e43868. Original LICENSE identifies MIT runtime and five third-party families; Makefile additionally links mimalloc. libfuse 3.15.0 (patched) and squashfuse 0.5.2 have exact upstream archive pins in recipe. Alpine dependency versions, actual linked objects, exact source correspondence and LGPL static relink obligations remain OPEN. Original upstream evidence retained for private audit; not release clearance.

- GU-040.06d3c2: dedicated workflow obtains exact libfuse 3.15.0 and squashfuse 0.5.2 archive candidates using SHA256 pins from upstream runtime recipe; extracts unchanged notice candidates without source execution and retains hashes. Cache is hash-verified and locked. CI pending; no package rebuild. Static LGPL obligations, actual linked code and exact corresponding source remain OPEN.

- GU-040.06d3c2 run 46403029408 passed: libfuse from IPFire (BLFS 404), squashfuse from Codeload; five original notice candidates, artifact 15371476486. .06d3c3a obtains upstream release 20251108 exact runtime and debug companion pinned to release API SHA256, verifies GNU debuglink CRC and records musl/zstd/zlib/mimalloc DWARF and symbol candidates. Upstream release build run 20037536435 job API returned 404; exact Alpine package revisions and corresponding license/source obligations OPEN. No rebuild or execution. CI pending.

- GU-040.06d3c3a runs 46480240470 and 46480240339 passed; GNU debuglink matches, musl 286 path candidates, zstd 305 symbols, zlib 39, mimalloc 308. .06d3c3b uses historical Alpine 3.21-stable commit 3eefe013233a0474c75a51fdc0ba509d01efeb79 (2025-11-06), musl 1.2.5-r9, zstd 1.5.6-r2, zlib 1.3.1-r2, mimalloc2 2.1.7-r0 (provides mimalloc-dev). Exact APKBUILD source SHA512 pins and recipes retained. Candidate notice extraction only; actual runtime build package revisions, patches, linkage and source delivery OPEN. CI pending. No rebuild.

- GU-040.06d3c3b runs 46481322595 and 46481322397 passed: 7 original notice candidates from four historical Alpine archives, SHA512 verified; artifact 15408655363. Exact package revisions remain OPEN. .06d3d1 reconciles verified consolidated native artifact 15363851280 with original AppImage build package report artifact 15355791137 (source d633177), classifies all 376 ELF occurrences and proposes installed Ubuntu package owners by name. No file ownership or hash-level source proof, no license clearance. CI pending. No rebuild.

- GU-040.06d3d1 runs 46488836589 and 46488836413 passed: 376 ELF occurrences, 235 Qt, 47 CPython, 52 name candidates and 42 unmapped; 221 historical installed packages; artifact 15410603548. .06d3d2a downloads exact candidate Ubuntu versions using authenticated APT in disposable Ubuntu 24.04 container, extracts without installing candidate packages, compares SHA256 of ELF files across 94 remaining occurrences, preserves original copyright files. Missing historical versions remain OPEN; no newer substitute, no release clearance. CI pending. No rebuild.

- GU-040.06d3d2a runs 46489221648 and 46489221518 passed: all 50 exact candidate packages available, 53 of 94 ELF occurrences matched; artifact 15411566673. .06d3d2b expands search to remaining 171 historical installed packages only; preserves previous matches and package metadata, produces separate additional original notices and combined report. No repeated download of 50 reviewed packages, no newer substitutions, no rebuild. Exact source and license obligations OPEN. CI pending.

- GU-040.06d3d2b runs 46490020897 and 46490020781 passed: 169 of 171 additional historical packages available, 94/94 non-Qt non-CPython ELF occurrences matched; libc6 and libc-bin 2.39-0ubuntu8.9 unavailable, retained OPEN. Expanded artifact 15411053668. .06d3e1 targets historical python3.12/libpython3.12 package families, compares 47 CPython ELF occurrences, extracts original notices and indexes standard-library source-package payload hashes. Targeted downloads necessary because earlier artifacts retained notices and metadata, not binary packages or CPython ELF hash index. No full package scan/rebuild. Standard-library payload matching, upstream notices and actual source obligations remain OPEN. CI pending.

- GU-040.06d3e1 runs 46491254421 and 46491254178 passed: five exact Ubuntu CPython packages 3.12.3-1ubuntu0.17, 47/47 ELF matches, four original notice files, artifact 15411637497. .06d3e2 compares original AppImage stdlib files against package hash inventory, excluding site-packages; records exact, changed, unmapped, bytecode and symlink evidence. No execution or rebuild; source and license obligations OPEN. CI pending.

- GU-040.06d3e2 run 46499155959 passed: 1199 stdlib files, 626 exact matches, 573 bytecode origin OPEN, two symlinks OPEN; artifact 15418926314. .06d3f assembles eight SHA256-pinned historical evidence artifacts and retained upstream recipes into private AppImage notice evidence kit, reconciles 376 ELF occurrences, indexes originals and open findings. Not final distribution notices; no release clearance or rebuild. CI pending.

- GU-040.06d3f runs 46502494860 and 46502494750 passed; private kit artifact 15418367159, 539 original notice occurrences, three matched Ubuntu packages without regular notices, release NO-GO. .06d4a verifies UMU 1.4.4 pinned zipapp tar SHA256 against historical Flatpak inventory artifact 15362906285, retains upstream tag commit cf3d1b107147480c447ffbfb3f789dc74335074c LICENSE (GPLv3), build recipe and dependency declarations. Tag signature not verified; actual vendored versions and corresponding source OPEN. CI pending. No Flatpak rebuild or execution.

- GU-040.06d4a runs 46503740662 and 46503740427 passed; exact UMU zipapp hash match, 155 files, five notices and five metadata records, artifact 15418218833. .06d4b reconciles embedded metadata and original notice hashes for UMU 1.4.4, python-xlib 0.33, six 1.17.0, truststore 0.10.4 and urllib3 2.7.0. Records declared license fields, license classifiers, declared files and requirements. Exact upstream corresponding source, modifications and final distribution obligations OPEN. CI pending. No rebuild.

- GU-040.06d4b runs 46506421239 and 46506421200 passed: five embedded distribution metadata records and five notices reconciled (artifact 15421271384). UMU GPLv3 upstream LICENSE; python-xlib LGPLv2+, six/truststore/urllib3 MIT metadata. .06d4c verifies pinned MIT Kerberos 1.22.3 source archive SHA256 and compares shipped NOTICE to historical Flatpak inventory; README presence previously verified, hash comparison remains OPEN if absent from inventory. Extracts original source notice candidates and routes native ELF family candidates for further review. No upstream signature verification, source-build equivalence or final license clearance. CI pending. No rebuild.

- GU-040.06d4c runs 46510676111 and 46510675925 passed: 11 source notice candidates, 16 ELF family candidates, both shipped README and NOTICE exact source hash matches; artifact 15421718612. .06d4d1 reconciles historical Flatpak wheel lock (artifact 15355109687), Qt source obligations and 253 ELF inventory, verifies reviewed Qt wheel pins, records remaining native paths. Exact wheel contents and corresponding source obligations OPEN. CI pending. No rebuild.

- GU-040.06d4d1 runs 46511065942 and 46511065760 passed: five historical wheel pins, 235 Qt and 18 remaining ELF occurrences; artifact 15421903619. .06d4d2 verifies original wheel archives against historical lock, compares all 253 ELF hashes, retains original notice candidates and metadata. Bounded resumable downloads and hash-verified persistent cache; no wheel installation, import or Flatpak rebuild. Source correspondence and license applicability remain OPEN. CI pending.

- GU-040.06d4d2 runs 46511922719 and 46511922706 passed: five original wheels verified, 230/253 ELF exact matches, 20 original notice candidates, 12 nested setuptools metadata records; artifact 15423681810. .06d4e records historical Freedesktop Platform/SDK and mounted extension OSTree commits from run 46372386720 job 141691980259; reconciles 79 external or unresolved names and 23 unmatched wheel ELF occurrences. External runtime/SDK/extension source and license obligations OPEN; no new runtime installation or signature verification. CI pending.

- GU-040.06d4e runs 46512767203 and 46512767169 passed: 11 historical runtime/SDK/extension observations, 79 external or unresolved names, 23 unmatched wheel ELF occurrences; artifact 15423942128. .06d4f assembles seven SHA256-pinned historical evidence artifacts and retained UMU upstream recipe, reconciles 253 ELF occurrences, verifies duplicate UMU notices, preserves original notices and open findings. No redistribution clearance, rebuild or runtime install. CI pending.

- GU-040.06d4f runs 46513198212 and 46513198103 passed: private Flatpak kit 15424045775, 350 notice occurrences excluding duplicate UMU scope, 254 distinct digests, 253 ELF occurrences reconciled. .06d5a reads exact cached Arch snapshot 2026/11/26 packages, verifies 322 package and signature hashes against historical provenance artifact 15318462359, retains regular original notice bytes and records notice links. No new signature trust decision, package installation, download or rebuild. Common licenses, sources and redistribution scope OPEN. CI pending.

- GU-040.06d5a runs 46513707448 and 46513706512 passed: 322 package and signature hashes, 286 regular notices, 146 packages without regular notices, 26 links; artifact 15423743640. .06d5b resolves logical notice targets across historical package namespace without following filesystem links, inventories common license files and preserves ambiguous/missing targets as OPEN. No installation or new download of packages; license applicability remains OPEN. CI pending.

- GU-040.06d5b runs 46514278179 and 46514278165 passed: 26 notice links, three unique targets, 23 unresolved; zero common notice paths in snapshot inventory. Artifact 15423938578. .06d5c reconciles 146 packages without regular notices with historical provenance, groups by link resolution and declared license labels, preserves upstream URL and dependency candidates for source review. No new download or installation; source and license scope OPEN. CI pending.

- GU-040.06d5c runs 46514726307 and 46514726620 passed: 146 packages without regular notices, 22 OPEN_NOTICE_LINKS, 124 OPEN_NO_LOCAL_NOTICE, 40 distinct declared labels; artifact 15425390598. .06d5d inventories regular ELF members in 322 exact cached snapshot archives, checks package and signature digests, records direct ELF hardlink candidates and selected .PKGINFO/.BUILDINFO fields including pkgbase and PKGBUILD hash when available. No package extraction to executable filesystem, installation, execution or new download. Source correspondence, static/embedded code and obligations remain OPEN. CI pending.

- GU-040.06d5d runs 46515153176 and 46515152941 passed: 2864 regular ELF occurrences, 2863 distinct digests, 287 packages with ELF, all 322 PKGBUILD hashes; artifact 15424991283. .06d5e reconciles 17 historical direct/build Arch dependencies against offline package versions, hashes, notices and ELF counts, preserving roles and absent optional dependencies. Matching versions are not binary identity; owner license and source obligations OPEN. CI pending. No new builds or package installs.

- GU-040.06d5e runs 46515749512 and 46515749389 passed: 17 direct/build components, eight present in snapshot, zero exact version matches, four build-only, two absent optional dependencies; artifact 15424557537. .06d5f aggregates seven SHA256-pinned historical evidence artifacts, reconciles 322 packages, 286 notices, 2864 ELF occurrences and 17 Arch direct/build components, retains unresolved notices and source obligations. Private audit only, no rebuild or redistribution clearance. CI pending.

- GU-040.06d5f runs 46516470762 and 46516470519 passed; artifact 15425237487, 286 notices / 225 distinct digests. .06d6a consolidates three pinned private kits into a digest-deduplicated original-text archive and THIRD_PARTY_NOTICES.draft.md with provenance and open gates, including DEB/RPM Qt scope. Not a final distributable notice file; no license grant, packaging change or rebuild. CI pending.

- GU-040.06d6a runs 46516952812 and 46516952618 passed; draft artifact 15424876989, 582 unique original texts and 1180 origin occurrences. .06d6b checks every original digest and reconciles six historical format scopes against native inventory, explicitly separates candidate notices from approved applicability, retains DEB/RPM zero filename-based payload notice candidates and Arch external scope. No final distribution notice or owner license grant. CI pending.

- GU-040.06d6b runs 46517309018 and 46517309173 passed: six historical distribution scopes and 582 original text digests reviewed; artifact 15425247124. GU-040.06d7a: owner explicitly selected GPL-3.0 on 2026-12-01; canonical SPDX GPL-3.0-only used (no later-version permission assumed). Applies to owner-controlled GameUnfold code only; third-party and asset/contributor rights remain subject to review. Root GPLv3 text, compatible Python license-file metadata and Arch project license declaration added. Composite DEB/RPM/portable distribution licensing and release authorization remain NO-GO. CI pending.

- GU-040.06d7a owner license, Linux CI, Arch build and lint passed (46518084200, 46518083826, 46518083862, 46518083771); dependency audit 46518083861 remains intentionally blocked by unpatched embedded Qt 6.12.0. .06d7b adds explicit original GPLv3 own-code LICENSE installation and byte checks to Arch, DEB, RPM, AppImage and Flatpak recipes; RPM composite license label remains development-only. This is not a complete third-party notice set. Targeted recipe contract CI pending; package builds may trigger automatically. Asset/contributor rights and SPDX metadata modernization remain open.

- GU-040.06d7b all eight triggered workflows passed (46521026281, 46521026443, 46521026140, 46521026146, 46521026206, 46521026115, 46521026263, 46521026310). .06d7c records two project SVGs, synthetic log, retained libarchive NOTICE and exact comparison of five uuencoded upstream v3.8.2 RAR fixtures. Pins Git blob identities and checks historical author-name counts without emails. Contributor endpoint unavailable; logo and contributor rights and per-fixture terms remain OPEN. No relicensing of third-party resources. CI pending.

- GU-040.06d7c runs 46524309409, 46524309151 and 46524309346 passed; five resource blobs and five upstream fixture identities verified, one recorded Git author name across 934 commits. This does not establish legal ownership. .06d7d verifies explicit GPL-3.0-only project declarations, compatible legacy Python metadata, Flatpak setuptools lock, and own-code staging contracts; records the PEP 639 migration as deferred until minimum backend version and offline build compatibility are reviewed. No packaging or dependency change, no rebuild; composite license, asset/contributor rights and source obligations remain OPEN. CI pending.

- GU-040.06d7d runs 46524732827, 46524732643 and 46524732694 passed; GPL-3.0-only metadata contract verified, PEP 639 migration deferred. .06d8 assembles final historical license audit from pinned draft, coverage and security artifacts, checks all 582 original text digests, records owner license PASS and nine unresolved gates. Audit completion is not release clearance; NO-GO, no candidate revision, no rebuild/merge/tag/publish/signing. CI pending.

- GU-040.06d8 runs 46525137046 and 46525136998 passed; artifact 15430545124 SHA256 c8e788d3c7f7f89c0d41cce963dcb29814610c890c6494e45d685c1384695c5c. Historical evidence audit 8/8 complete; nine unresolved release gates, NO-GO. GU-040.06e is the remediation phase, not additional inventory: prioritize exact applicable notices/corresponding source and source-delivery tests, verify rights with owner, native advisory review, and patched Qt availability before candidate rebuild. See docs/RELEASE_REMEDIATION.md. PyPI project pages reviewed 2026-12-01 still showed 6.12.0; no patched stable 6.12.1 wheel confirmed. No repeat of known failing security audit.

- GU-040.06e1a implements local source-delivery manifest structural verification for six formats, exact revision/binary and digest-bound notice/source/build recipe/patch/review materials. Synthetic positive and negative tests; not a legal review or completeness proof. No public release, no builds. CI pending. Next .06e1b: bind manifest component scope to actual artifact inventory and signed release staging.

- GU-040.06e1a runs 46526044484 and 46526043997 passed, ten negative scenarios. .06e1b binds the source-delivery manifest to the existing signed release file set and an independently pinned component-inventory digest, verifies exact binary hash, revision, format and component identity/scope/version/source identity equality. Synthetic disposable-key tests only; actual independent inventory generation, completeness and legal review remain OPEN. No rebuild or production signing. CI pending.

- GU-040.06e1b runs 46526414915, 46526414996 and 46526414766 passed; signed fixture and five negative cases verified. .06e1c bridges pinned historical native and Offline evidence into six format-specific OPEN review inputs (1099 application ELF occurrences and 2864 offline ELF occurrences). Does not generate an approved inventory or fabricate a full Offline Base binary hash. No builds or production signing. CI pending.

- GU-040.06e1c runs 46526723806 and 46526723602 passed; artifact 15430586696 SHA256 6da9a28c9957eea5da32389982c6ed65e10c7245a31e9a14098d0ec7d61ae073. .06e2a implements independent read-only PyPI stable wheel availability probe for PySide6, Essentials, Addons and Shiboken6. Does not install wheels or clear security gate; checks Linux x86_64 ABI3 files and SHA256 metadata. Qt 6.11 downgrade not approved: upstream advisories provide separate patches. CI pending.

- GU-040.06e2a runs 46527763690 and 46527763691 passed; official JSON/Simple metadata confirmed no matching stable patched wheel set, artifact 15429978003. .06e2b checks official QtBase CVE-2026-116337 two patches and QtDeclarative CVE-2026-123706 patch sequentially against exact cached upstream 6.12.0 archives verified against official checksum metadata. Disposable source trees only, no binary build or security clearance. CI pending.

- GU-040.06e2b diagnostic runs 46528975642 and 46528975583 passed; full backport remains blocked by test context. .06e2c1 reuses pinned verified wheel-member evidence and historical native inventories to compare 940 Qt ELF occurrences across four formats. Index covers only wheel members previously matched in Flatpak; unmatched means unresolved, not changed. No downloads of wheels, rebuild or security approval. CI pending.

- GU-040.06e2c1 runs 46582354684 and 46582354858 passed; artifact 15454383928 SHA256 5c5586216a5385faa0a5b51b4992233130fa87a73fcf63619b73a376ae2d9b05. 920/940 exact wheel byte matches; 20 open. .06e2c2 indexes every ELF member in both exact SHA256-verified cached original wheels, compares all historical occurrences, records same-basename alternatives without inferring modification. Cache-only; missing cache fails, no new wheel download or build. CI pending.

- GU-040.06e9 contract and lint passed 46623040636 / 46623040544. Preparation complete, not release acceptance. Continue GU-035.06k local upstream-cache development archive assembly; no dependency payload publication, no target installation.

- GU-035.06m passed 46629352587: 644 cache files matched, 322 signed dependencies, 398574948-byte actual archive, transfer verification passed. Automated warm-cache preparation and transfer complete; cold-cache and physical/signing gates open. GU-042 private library/settings backup and isolated staging implemented; CI pending. Live activation and GUI remain open.

- GU-042 CLI block passed Linux 46630239398 and Arch 46630239339. Settings panel implements export-on-exit, verify/stage and private worker results; no live restore. CI pending.

- GU-042 GUI block passed Linux 46631883250 / Arch 46631883248. Local executable-root relocation, conflict/missing path review and isolated verified output implemented with UI tests. No active import; other machine-specific paths retained. CI pending.

- GU-042 relocation corrected CI 46635784777 / 46635784771 passed. Closed-profile restore adds cooperative lock, required safety backup, launch trust reset, journal rollback and localized exit confirmation. CI pending. No merge or physical certification.

- GU-042 restore CI passed Linux 46638105340 attempt 2 / Arch 46638105349. Added isolated actual-launcher subprocess export, relocation, restore, restart, abrupt termination and rollback regression. CI pending; physical acceptance remains open.

- GU-042 final Linux 46716837932 passed at 9fd0148; automated scope closed, physical acceptance open. GU-043 local library health and explicit path repair implemented; CI pending.

- GU-043 initial block passed Linux 46721112802 and Arch 46721112962 attempt 2. Expanded resource diagnostics and individual repair/filter/confirmation implemented; CI pending.

- GU-043 expanded block passed Linux 46728187485 / Arch 46726408996 (test-only corrections at 1fe3d74). Final modal lifecycle regression, hardlink conflicts and path identity checks implemented; CI pending.

- GU-043 final Linux 46729858249 / Arch 46729858160 attempt 2 passed. GU-044 alpha preparation approved, feature freeze, Arch first, exact private baseline pinned; targeted CI pending. Publication blocked.

- GU-044.01 passed 46733177359 / 46733177237. GU-044.02 canonical 0.1.0a1 Python/Arch metadata, version validation, testing documentation and native ordering check implemented; CI pending. No public release.

- GU-044.02 passed all three workflows at e51e400; GU-044.03 exact existing candidate and audit pins, source/payload/recipe comparison and direct native tracker review implemented; CI pending. No public promotion.

- GU-044.03 review passed: 366 files, 123 exact source, 15 direct dependencies, two tracker name matches. GU-044.04 disposable actual-package signature rehearsal implemented, CI pending; production signing and physical acceptance OPEN.

- GU-044.04 rehearsal and Linux passed; direct tracker matches at/above fixed. GU-044.05 draft release notes, feedback forms, security and owner acceptance checklist prepared; targeted documentation CI pending. Production signing, substantive reviews and physical acceptance remain OPEN.

- GU-044 owner policy approved: both logos GPL-3.0-only, public development/approved releases, local private signing key. Resource guard updated; CI pending. Exact publication approval remains OPEN.

- DEB/RPM runs 46792146502 and 46792146549 confirmed original failure: numeric-only version validation rejects canonical 0.1.0a1 before pip. Map alpha to native 0.1.0~alpha1 (sorts before final), retain numeric versions, assert native ordering. Managed UMU acceptance remains a separate open compatibility issue; no acceptance/security gate relaxed. Documentation 46792146506 passed. Targeted CI pending.

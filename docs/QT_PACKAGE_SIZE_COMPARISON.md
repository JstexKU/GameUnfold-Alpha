# GU-040.06a5 — Qt packaging size comparison

Reviewed 2026-11-30; private development version 0.0.30, not release approval. All four Essentials-only package workflows succeeded. Compare actual compressed package bytes from job logs, not artifact ZIP sizes or installed RPM Size fields. MiB = 1048576 bytes.

| Format | Historical package bytes | Reduced package bytes | Before MiB | After MiB | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| DEB | 195479804 | 59020964 | 186.4 | 56.3 | 69.8% |
| RPM | not logged exactly | 76083955 | ~235 | 72.6 | ~69.1% |
| AppImage | 152504824 | 115567096 | 145.4 | 110.2 | 24.2% |
| Flatpak | 93374776 | 63290224 | 89.0 | 60.4 | 32.2% |

RPM baseline is the rounded DNF reinstall size 235 MiB; du reported 236M, which is allocated size rounded upward. Do not substitute rpm installed Size or GitHub artifact ZIP bytes for exact package size. Across differing historical revisions and compression/build environments, the reductions are observational, not controlled reproducibility or isolated component benchmarks. Flatpak bundle excludes external runtime and extensions; AppImage excludes external UMU/Proton downloads; DEB/RPM exclude system packages. Arch uses distro Qt and was not modified.

## Evidence by format

- DEB before: [46279858745/job/141399336888](https://github.com/JstexKU/GameUnfold/actions/runs/46279858745/job/141399336888), 0cbf58732ead00c53d5ef232c29cf5597df166c3, dpkg-deb exact size. After: [46326650619/job/141546948753](https://github.com/JstexKU/GameUnfold/actions/runs/46326650619/job/141546948753), 159824ab9b3a577603ca0f433d3a9d8f339f4d25, artifact 15336258714. Installed GUI, lifecycle, actual native Windows fallback passed. Nested Ubuntu container proc restriction remains.
- RPM before: [46204956365/job/141166591387](https://github.com/JstexKU/GameUnfold/actions/runs/46204956365/job/141166591387), af2782bb6846b6c9f97d9d97fc393ba636a7b18e, rounded DNF reinstall size. After: [46325398380/job/141542895664](https://github.com/JstexKU/GameUnfold/actions/runs/46325398380/job/141542895664), 8d7152cfa883b891a69cd493331597cdc1d5cda2, artifact 15336175823. Installed GUI, lifecycle and native Windows fallback passed; Fedora nested proc restriction remains.
- AppImage before: [46281232425/job/141403645583](https://github.com/JstexKU/GameUnfold/actions/runs/46281232425/job/141403645583), 2187c7164ed00807d0a7115ff833e5eb0bbf1a48, exact image bytes. After: [46328032753/job/141551231383](https://github.com/JstexKU/GameUnfold/actions/runs/46328032753/job/141551231383), 85cbddd251b5a683f7052ee8a256b654f39f56a5, artifacts 15336962390 and 15337416179. Independent Ubuntu/Fedora/Arch extract-and-run and real native UMU passed; physical FUSE/Wayland remains open.
- Flatpak before: [46207649798/job/141173923603](https://github.com/JstexKU/GameUnfold/actions/runs/46207649798/job/141173923603), 8a8adb5547467a8a01fb7c3e230c13ee27e5ec8c, exact bundle bytes. After: [46330927038/job/141560296743](https://github.com/JstexKU/GameUnfold/actions/runs/46330927038/job/141560296743), 7114fbde6b96d703aa3113b379d39564cafff808, artifacts 15337224758 and 15337434326. OSTree f17e221a44c1db38b2a26582f53299fa0e2f546d0585d8a1e1ef34cd3f630af2. Client Kerberos libraries and notices, Essentials GUI/PNG/SSL, online/offline production launch, Vulkan/MangoHud and exported-bundle installation passed. No host GameMode or physical graphics clearance.

## Limits and next step

Direct source Qt imports in wheel audit were QtCore, QtGui, QtSvg and QtWidgets; QtNetwork exercised separately as runtime capability. Retain original notices, no indiscriminate deletion. Qt 6.12.0 security gate remains blocked; removal of Addons/PDF/WebEngine does not clear remaining Qt modules, Kerberos or transitive native dependencies. No single SHA final candidate, no new full SBOM, no license or redistribution approval. This comparison uses CI logs only, not independent artifact extraction. No CI replay needed. Next .06a6: review exact remaining wheel module/license/advisory scope and new Kerberos dependency, distinguish build/runtime claims and remaining evidence gaps.


## GU-040.06a15 — reviewed five-group pruning, final comparison

All four development package workflows passed. Exact 148-file manifest, 21,978,576 unpacked bytes per staged Qt payload. Headless native Wayland Weston 13.0.0 verified separately (46363853054), along with earlier offscreen/XCB GUI and local keyboard tests. Historical and current builds differ in revisions; comparisons are observational.

| Format | Historical bytes | Essentials-only bytes | Pruned bytes | Additional reduction | Total reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| DEB | 195479804 | 59020964 | 53187788 | 9.88% | 72.79% |
| RPM | ~235 MiB | 76083955 | 68247617 | 10.30% | ~72.3% |
| AppImage | 152504824 | 115567096 | 107887096 | 6.65% | 29.26% |
| Flatpak | 93374776 | 63290224 | 57911664 | 8.50% | 37.98% |

- DEB: [46366302244/job/141672754653](https://github.com/JstexKU/GameUnfold/actions/runs/46366302244/job/141672754653), f7a0eb4, 53187788 bytes.
- RPM: [46367152898/job/141675388617](https://github.com/JstexKU/GameUnfold/actions/runs/46367152898/job/141675388617), ea3c4c9, 68247617 bytes.
- AppImage: [46364667681/job/141667463822](https://github.com/JstexKU/GameUnfold/actions/runs/46364667681/job/141667463822), 03bdc02, 107887096 bytes.
- Flatpak: [46367966189/job/141677974785](https://github.com/JstexKU/GameUnfold/actions/runs/46367966189/job/141677974785), 8a7a87a, 57911664 bytes.


## .06a14 result / .06a15 final comparison
Flatpak 46367966189 job 141677974785 at 8a7a87a passed: 57,911,664 bytes, 148 files / 21,978,576 unpacked bytes removed, installed and identical exported bundle smoke, online/offline production runtime passed. Artifacts 15353487212 and 15353227929. Dependency audit 46367966188 job 141677974451 artifact 15353730159: both OSV scans reported no known vulnerabilities; separate CVE-2026-116337 Qt version gate remains BLOCKED_PATCH_NOT_VERIFIED (expected failure). Do not rerun unchanged or suppress this gate. All four pruned package workflows passed at their respective revisions. See docs/QT_PACKAGE_SIZE_COMPARISON.md for actual compressed bytes. Automated Qt size optimization closed; next verify availability and provenance of patched Qt wheel or upstream backport before updating pins and regenerating the reviewed pruning manifest. No single-SHA release candidate, physical GPU/IME/FUSE, target distro nested proc, source/notice obligations and signing remain open. Release NO-GO. No builds or tests replayed for this documentation-only reconciliation.

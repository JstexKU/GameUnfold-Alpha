# GameUnfold license decision — GU-040.06d7a

Owner decision: GPL-3.0, expressly selected on 2026-12-01.

Implementation: GPL-3.0-only (the conservative interpretation of the deprecated shorthand GPL-3.0; no automatic permission for later versions). The unmodified GNU GPL version 3 text is retained at the repository root as LICENSE.

Scope: GameUnfold-owned source code to the extent the owner holds the relevant rights. This decision does not relicense third-party software, external dependencies, artwork owned by others, or contributions whose rights have not been established. No copyright-holder legal name or copyright assignment is invented.

Python packaging uses the license-file table supported by the existing setuptools minimum (69), with GPLv3 classifier; the root text and this decision specify the exact version-only scope. Migration to PEP 639 SPDX metadata is a separate build-compatibility check. Arch's own-code package declaration uses GPL-3.0-only. Composite binary package metadata remains development-only until its complete license scope is verified.

Public binary release remains NO-GO. The source license grants its rights independently of the internal release process; the release gate does not revoke GPL permissions. Third-party corresponding source, applicable notices, contributor and asset rights, Qt security gate, signing and physical acceptance remain unresolved. Historical audit artifacts must not be relabeled as newly verified release candidates.

- GU-040.06d7a owner license, Linux CI, Arch build and lint passed (46518084200, 46518083826, 46518083862, 46518083771); dependency audit 46518083861 remains intentionally blocked by unpatched embedded Qt 6.12.0. .06d7b adds explicit original GPLv3 own-code LICENSE installation and byte checks to Arch, DEB, RPM, AppImage and Flatpak recipes; RPM composite license label remains development-only. This is not a complete third-party notice set. Targeted recipe contract CI pending; package builds may trigger automatically. Asset/contributor rights and SPDX metadata modernization remain open.

- GU-040.06d7b all eight triggered workflows passed (46521026281, 46521026443, 46521026140, 46521026146, 46521026206, 46521026115, 46521026263, 46521026310). .06d7c records two project SVGs, synthetic log, retained libarchive NOTICE and exact comparison of five uuencoded upstream v3.8.2 RAR fixtures. Pins Git blob identities and checks historical author-name counts without emails. Contributor endpoint unavailable; logo and contributor rights and per-fixture terms remain OPEN. No relicensing of third-party resources. CI pending.

- GU-040.06d7c runs 46524309409, 46524309151 and 46524309346 passed; five resource blobs and five upstream fixture identities verified, one recorded Git author name across 934 commits. This does not establish legal ownership. .06d7d verifies explicit GPL-3.0-only project declarations, compatible legacy Python metadata, Flatpak setuptools lock, and own-code staging contracts; records the PEP 639 migration as deferred until minimum backend version and offline build compatibility are reviewed. No packaging or dependency change, no rebuild; composite license, asset/contributor rights and source obligations remain OPEN. CI pending.

# GU-040.04 — signing and verification design

Status: preparation only. Current 0.0.30 private development preview. No production key, release signature, trust-store modification, public distribution or release authorization.

## Trust model

An owner-selected signing fingerprint and independently obtained public keyring are required. The keyring and expected revision, version and channel must be obtained through a separately trusted owner channel, not copied unquestioningly from the package directory. The manifest verifier pins the exact signing fingerprint, rejects invalid/expired/revoked signature status, uses an isolated gpgv home and explicitly provided keyring, and checks SHA-256/384/512 signature hash algorithms. It does not fetch keys, import into the system keyring, or install anything. The owner must approve key identity, secure key storage (prefer offline/hardware-backed), backup, revocation and rotation, expiration and trusted publication channel before use. For rotation, independently authorize a replacement fingerprint; do not auto-trust a key delivered with an update. Test keys are never trusted for release.

## Package-specific policy

| Format | Required native mechanism / distribution policy |
| --- | --- |
| Arch | Detached package signature, native pacman trusted key verification; existing offline installer trust checks remain intact. |
| DEB | Signed APT InRelease/Release.gpg and repository metadata for repository delivery; standalone DEB requires independently authenticated detached signature/manifest before installation. APT does not normally verify standalone individual DEB signatures. |
| RPM | Native RPM signature and RPM key policy; repository metadata authentication where repository delivery is used. |
| AppImage | Detached OpenPGP signature over the file or signed manifest; verify before executing. No claim of built-in runtime trust. |
| Flatpak | Signed OSTree commit and repository summary for remote delivery, authenticated manifest for standalone bundle; do not infer trust merely from commit identity. |
| Offline Base | Preserve Arch upstream signatures, trusted application package signature, and signed manifest covering exact outer archive and evidence. No driver redistribution or automatic key trust. |

All formats: verify signed manifest before install, expected channel/source revision/version, exact filenames, sizes and SHA-256, missing/extra files and regular-file-only entries. Flat manifest directory intentionally has no nested paths. The verifier requires a staging directory controlled by the caller, without concurrent modification; not a safe extraction utility, not a TOCTOU-proof installer, and not an anti-rollback database. It cannot prove the build is safe, authorize redistribution, or replace native package manager signature policy. Version/revision must be independently chosen to prevent replay of older signed artifacts. No release-grade manifest produced until same-SHA candidate and license/security gates satisfied.

## .04a disposable fixture

New verify-release-manifest.py and test-release-manifest.py test valid signatures and deliberately wrong signer (even present in trusted keyring), altered same-size payload, altered manifest, corrupt/missing signature, missing/extra files, symlink, signed traversal/absolute/duplicate filenames, duplicate JSON keys, wrong revision, channel separation. All seven payloads are synthetic byte files named after formats including SBOM, not actual package binaries. Two ephemeral Ed25519 keys created inside disposable job-local homes, killed/removed on normal exit. Only test result reports retained. This demonstrates common manifest verification, not native signature integration. Native tests must use actual disposable package/repository fixtures in subsequent .04b steps. No host trust changes. CI pending.

## .04a passed / .04b1 native DEB and RPM
Manifest workflow 46282595033 at 07a5868 passed all 15 scenarios (artifact 15317774478). Start native APT/RPM fixtures using actual minimal DEB/RPM binary format, not full GameUnfold package. Rootless target containers; prepare tools from existing signed distro repositories/caches, commit only tool image before generating keys, run tests network-disabled. APT uses local signed Release/InRelease and isolated Signed-By, fresh indices, actual authenticated download, modified package/index, foreign and unsigned repository refusal. RPM uses actual rpmbuild, rpmsign, disposable keyring/db and strict all verification policy, valid/foreign/unsigned/tampered signatures or payload. No host keyring changes, no installation of fixture packages, no application rebuild, no production key. Retain only report logs. CI pending. References: https://manpages.ubuntu.com/manpages/noble/man8/apt-secure.8.html ; https://rpm.org/docs/6.0.x/man/rpmsign.1 ; https://rpm.org/docs/latest/man/rpmkeys.8.html . Native Flatpak OSTree and standalone actual AppImage verification still pending; historical native Arch install fixture preserved. No RPM repository metadata test yet.

## .04b1 passed / .04b2 portable signature fixtures
Native APT/RPM 46282913244 at 1709ae8 passed both actual minimal package-format jobs: APT trusted index and download, modified DEB/index, foreign and unsigned repository refused, restored repository (artifact 15318484157); RPM valid native signature, foreign/unsigned/tampered refused, original valid (artifact 15318991508). .04b2 uses hash-pinned cached appimagetool/runtime to create actual minimal Type 2 AppImage in network-disabled rootless container; extract and inspect marker. Flatpak minimal real app export into disposable OSTree repos, require trusted commit and summary via local file remote and explicit per-remote key; foreign/unsigned commit or summary negative cases; export/import actual bundle and verify commit. Both authenticate exact resulting binary with disposable pinned manifest and reject modified binary, foreign key and missing signature. No package installation, host trust changes, full application rebuild or distribution. Flatpak runs as CI user, local repos only, no external remote. Tests are format-level fixtures, not actual release candidate signatures. References https://docs.flatpak.org/en/latest/flatpak-command-reference.html and https://ostreedev.github.io/ostree/man/ostree-remote.html . CI pending.

## .04b2 passed / .04c evidence reconciliation

Reviewed 2026-11-29. Preliminary signature mechanism acceptance complete by combined CI evidence; not production signing or authorization.

| Mechanism | Successful run / job | Evidence | Scope |
| --- | --- | --- | --- |
| Common pinned manifest | 46282595033 / 141407925989 | [report](https://github.com/JstexKU/GameUnfold/actions/runs/46282595033/artifacts/15317774478) | 15 scenarios, synthetic payloads |
| APT / DEB | 46282913244 / 141408927924 | [report](https://github.com/JstexKU/GameUnfold/actions/runs/46282913244/artifacts/15318484157) | actual minimal DEB, trusted InRelease, authenticated download, modified package/index and foreign/unsigned repository rejected |
| RPM | 46282913244 / 141408927913 | [report](https://github.com/JstexKU/GameUnfold/actions/runs/46282913244/artifacts/15318991508) | actual minimal RPM, strict signature and digests, foreign/unsigned/modified rejected |
| AppImage | 46284329615 / 141413415765 | [report](https://github.com/JstexKU/GameUnfold/actions/runs/46284329615/artifacts/15319267841) | actual minimal Type 2 image, extracted marker, pinned signed manifest, altered/foreign/unsigned rejected |
| Flatpak | 46284329615 / 141413415593 | [report](https://github.com/JstexKU/GameUnfold/actions/runs/46284329615/artifacts/15319267744) | actual minimal bundle, trusted OSTree summary and commit, foreign/unsigned summary and commit rejected, export/import identity, manifest tamper and signer rejection |
| Arch / Offline Base | 46126412987 / 140921883735 | [historical report](https://github.com/JstexKU/GameUnfold/actions/runs/46126412987/artifacts/15254764955) | actual signed CI application fixture install, Qt import, removal/reinstall; unsigned/invalid application signatures refused; existing installed versions preserved |

Manifest revision 07a5868; native APT/RPM revision 1709ae8; portable signature revision c896907. Historical Arch acceptance is not a new same-SHA candidate test. Snapshot dependencies independently reverified in 46281844725, not an owner signature over final bundle. No package distribution, permanent key, or host trust modification. Report links are temporary private CI evidence.

Owner decisions required before actual signing:
- Decide release channels and whether package repositories will be operated. Approve signing identity and exact fingerprint through an independent trusted channel, secure custody, rotation, expiry and revocation; test identity must never be promoted.
- Approve license and redistribution terms and clear Qt/native security issues before building a single exact-revision candidate.
- Generate final signed manifest from actual immutable artifacts and verify using independently obtained keyring and expected version/revision/channel. Verify real native signatures, not fixture evidence. For standalone DEB use authenticated manifest; for APT repository use signed index. For standalone Flatpak verify authenticated binary manifest; remote distribution requires signed commit and summary. For RPM repository distribution, signed repository metadata remains a separate untested gate. Existing Arch/Offline Base native trust checks remain mandatory.
- Test wrong, missing, expired/revoked or replaced trust material and safe rotation on the eventual production policy. Manifest fixtures did not exercise expiration/revocation lifecycle or secure key custody. No claim of automatic anti-rollback, hostile concurrent-directory safety, or reproducible builds.
- Obtain physical acceptance and explicit publication authorization.

Disposition: GU-040.04 preliminary design and disposable signature mechanism tests complete. Production signing, key management, repository deployment and exact-candidate acceptance remain OPEN under GU-040.06. Proceed to .05 private-preview documentation; do not rerun successful fixtures.

## GU-040.06e9 acceptance contract (preparation)

`verify-candidate-acceptance.py` combines the existing signed source-delivery verifier with an independently pinned acceptance JSON record. The record must bind the exact revision/version/channel/format, binary SHA256, signed manifest SHA256 and independently pinned inventory SHA256. Each security, source/notice review, native signature and physical acceptance record must reference distinct actual evidence with matching hashes; Offline Base also requires offline installation evidence. Supply the acceptance digest through a trusted independent review/owner channel, not alongside untrusted evidence. The verifier checks structure and bytes, not truth of a PASS assertion, identity of a reviewer or adequacy of the underlying tests. No production identity created, no publication action or authorization. The unit tests cover synthetic record binding only, not a new end-to-end signed candidate or physical acceptance.

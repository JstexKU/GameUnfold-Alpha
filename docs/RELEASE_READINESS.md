# GU-040.06 — release decision / решение о готовности

Review date: 2026-11-29. Decision: **NO-GO for public release; keep private development preview 0.0.30.** Preparation review completed; final acceptance is OPEN. This is not a decision to abandon the project or a license grant.

## Verified repository state

Reviewed head `99a31f768bbbb0f150dee2ae2f49d9856b299301` on `gu-030-storage`. Main was `b0ed4bb92b1d6916eebf4c303f0129855c405d8b`. PR #31 remains open draft, base gu-029-save-backup, not merged. No change of version, release, tag, signature identity or publication.

Full Linux CI [46279187022](https://github.com/JstexKU/GameUnfold/actions/runs/46279187022) at fa3e27fc74c337fe678cd899668f938cfd3b3604 passed all eight jobs (Python 3.12/3.14 checks, desktop-smoke, native isolation/archive/torrent/managed UMU/installers). Compared Git objects via API at reviewed head and CI SHA: identical src tree ac4d181982402467ca801a0fc2b21256df06aa27, tests tree a9da2be94405f8b0bc9ce01d12666a6d50d2c572, pyproject.toml blob 561189ffb51588ac37b757d654dac1b3dafd2559 and requirements tree 48ef8cd3418e7d890703d6c015e6e68a4fe3c9ee. Evidence transfers to unchanged application inputs, not every new packaging script or final commit certification. No unnecessary reruns.

## Decision matrix

| Gate | Status | Evidence / closure requirement |
| --- | --- | --- |
| Application regression | PASS on tested source inputs | Linux 46279187022 8/8; latest Git source/test/declaration objects identical |
| Functional and lifecycle CI | PASS in bounded combined scope | [ACCEPTANCE.md](ACCEPTANCE.md); exact target-distro Windows runtime, FUSE and actual hardware not implied |
| GU-040.01 licensing | BLOCKED | No root LICENSE/COPYING/NOTICE/COPYRIGHT files or pyproject license field in reviewed tree; owner decision and third-party terms, assets, corresponding source, notices required |
| GU-040.02 security | BLOCKED | OSV 46277627793 found zero in tested Python/declared Flatpak scopes, separate embedded Qt gate failed; native probe 46277982394 verifies version 6.12.1 only. Need complete current artifact/native advisories |
| GU-040.03 provenance | PASS preliminary / OPEN candidate | Six format reports [PROVENANCE_EVIDENCE.md](PROVENANCE_EVIDENCE.md); incomplete CycloneDX, different exact SHA, no reproducible same-revision candidate |
| GU-040.04 signing | PASS fixtures / BLOCKED production | [SIGNING_POLICY.md](SIGNING_POLICY.md); manifest/DEB/RPM/AppImage/Flatpak and historical Arch fixtures passed, no owner fingerprint or final signature |
| GU-040.05 documentation | PASS preparation | [PRIVATE_PREVIEW_GUIDE.md](PRIVATE_PREVIEW_GUIDE.md); revalidate exact candidate instructions later |
| GU-039.05 physical | PENDING / BLOCKED equipment or artifacts | [PHYSICAL_ACCEPTANCE.md](PHYSICAL_ACCEPTANCE.md), no new physical PASS. Full Offline Base unavailable and not signed by owner |
| GU-040.06 publication | NO-GO | Single exact revision not accepted, owner authorization absent |

## Fresh public dependency check

Qt 6.12.1 released 2026-11-24, but PyPI PySide6 project release history reviewed on 2026-11-29 still shows 6.12.0 as the current highest release (6.11.3 also listed). No verified 6.12.1 Linux wheel set found; do not assume a distribution version or a binding version proves the embedded Qt patch. Do not downgrade to another branch or unverified wheel to silence the gate. Sources: https://www.qt.io/blog/qt-6.12.1-released ; https://pypi.org/project/PySide6/ ; https://www.qt.io/blog/security-issue-cve-2026-116337 . Qt advisory recommends patch or update to fixed version.

Additional upstream advisory CVE-2026-123706 (2026-11-27): VectorImage component of Qt Quick, low severity, affected 6.8.0–6.8.9 and 6.9.0–6.12.0; specific embedded GPU condition, patch/6.12.1 recommended. Source https://www.qt.io/blog/security-advisory-cve-2026-123706-qt . Presence/reachability of this module and affected device conditions in our actual packaged application not established. Add to artifact module/advisory review; not a claim of demonstrated exploitation or reachable vulnerability. Native system Qt version evidence alone does not establish whole-system security. This is a targeted upstream check, not an exhaustive new advisory scan.

## Next execution order (proposed; no implicit authorization)

1. GU-040.06a: review exact Qt imports vs actual packaged modules, plugins and bundled native libraries; use existing inventory evidence where available. Identify dispensable components and actual license obligations, assess new advisories, and propose a minimal verified Qt payload. No blind removal of libraries or plugins; confirm dependencies and affected smoke/GUI/runtime tests. If a reviewed patched wheel set becomes available, pin its exact files and verify actual loaded Qt. Avoid needless full builds while prerequisites unresolved.
2. Owner: choose project license and confirm copyright/contributor/asset rights, intended supported formats and redistribution scope. Separate third-party obligations. Owner may defer public distribution and continue private testing.
3. GU-039.05: first owner P0 tests on available compatible hardware with trusted private artifacts and known limitations; use physical checklist, record exact revision, format and clean logs. New candidate needed for final certification; old artifacts not substitutes. No automatic grading of pending scenarios.
4. Complete exact native/embedded security review and legal inventory, trusted signing identity and production policy. Obtain owner approval for any permanent signing setup; no CI-only key promoted.
5. Freeze one eligible source SHA, build only intended supported formats with matching source, actual dependency hashes/versions and release-grade SBOM, verify real signatures and signed manifest on exact bytes. Run affected and candidate acceptance on existing self-hosted runners. Do not treat repeated preview builds as release qualification.
6. Reconcile physical and exact-candidate acceptance, confirm release notes and owner explicit approval. Only then consider merge, tag, publication or version changes as separately authorized actions.

If blocked, preserve private preview. Scope of public release is not presumed to include all six formats; any exclusions require documented owner decision. Report archive expiry and incomplete evidence remain limitations. No new CI or package builds in this review.

## Physical progress after readiness review
Owner report 2026-11-29 on main CachyOS/RTX 5070 PC: 11/12 compact checklist checks PASS, GameMode/MangoHud pending. [Exact scope](PHYSICAL_ACCEPTANCE.md). Current native Arch package 46286764802 passed CI, but report is not physical package acceptance. NO-GO remains unchanged; no release authorization.

Follow-up: owner screenshots show actual Bannerlord DXVK + MangoHud metrics + GAMEMODE ON on main RTX 5070 PC. Compact checklist now 12/12. Comparative benchmarks and full physical/package acceptance remain open. Release NO-GO unchanged.

- GU-040.06a1–a5: all four reduced Qt package workflows passed at distinct revisions; [size comparison](QT_PACKAGE_SIZE_COMPARISON.md). Qt 6.12.0 unresolved security gate, remaining module obligations, new Flatpak Kerberos, full candidate inventory/signing and physical tests remain open. NO-GO unchanged.

- GU-040.06a6: [remaining Qt/Kerberos review](QT_REMAINING_REVIEW.md) prepared, official references checked 2026-11-30. Qt 6.12.0 advisory gate remains blocked. Targeted cached wheel name/notice inventory pending; no package rebuild or license clearance.

## 2026-12-01 — remediation checkpoint

Own-code GPL-3.0-only and three scoped owner rights statements are now recorded; the original historical decision table above is retained for chronology. Current public release remains NO-GO. Ubuntu upgrade candidates still have advisory matches (four packages), 15 have no newer indexed version, UMU bundled urllib3 review remains open, and Arch has 25 tracker records without a fixed version. The standalone historical candidate preflight reports six blocked formats and refuses promotion. This is not a production publishing gate or a new candidate. See RELEASE_REMEDIATION.md for evidence and outstanding work.

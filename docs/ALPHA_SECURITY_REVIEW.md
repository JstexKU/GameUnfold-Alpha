# Native Alpha upstream fix evidence

Candidate e51e400, version 0.1.0a1. Publication BLOCKED.

The complete triage is pinned in `release-evidence/alpha-upstream-fixes.json`. Official curl advisories confirm fixes in 8.14.0 for CVE-2025-5025 and CVE-2025-4947; observed curl 8.23.0-2.1. LibTIFF 4.5.0 release notes explicitly document eight of the scoped CVEs; observed libtiff 4.7.2-2.1. See individual record URLs. These are upstream fix-version findings, not distro patch or binary equivalence evidence. Remaining forty pairs, external runtimes, source notices, production signing and physical acceptance remain open. No code change or rebuild needed for this evidence record.

## Expanded evidence
25/50 pairs now have documented historical fix evidence: previous ten plus nine OpenSSL/lib32-OpenSSL, four libxml2, two OpenJPEG. Source URLs and versions recorded per pair. LibXML2 primary release endpoint returned HTTP 406; mirrored notes and SUSE corroboration retained. OpenJPEG uses Debian upstream fix references. No new assertion of distro clearance. Remaining 25 pairs open; previous forty-pair count above is historical. Newer OpenJPEG CVE-2026-6192 requires separate applicability review; it is outside this historical set.

## Complete historical register
All 50 scoped pairs reviewed at reference level. Previous 25 historical upstream entries, 22 additional entries with other-distribution fix or upstream-range evidence, three unresolved scope/conflict entries. Debian package versions are not CachyOS fix thresholds. Coreutils, cryptsetup and xdg-utils require targeted decisions. The register is not a security clearance; no exact binary ancestry established. External runtime/security refresh and other release gates remain open.

## Disputed case scope
- coreutils: https://security-tracker.debian.org/tracker/CVE-2025-5278 and https://lists.debian.org/debian-security-tracker/2026/10/msg00031.html disagree on fix status; exact package ancestry unresolved.
- cryptsetup: https://security-tracker.debian.org/tracker/CVE-2016-4484 describes Debian-specific initrd script. Inspect Arch hook ownership; do not infer generic encryption-library vulnerability.
- xdg-utils: https://security.archlinux.org/package/xdg-utils and https://security-tracker.debian.org/tracker/CVE-2020-27748 retain open status despite Gentoo fix at https://packages-cdn.gentoo.org/packages/x11-misc/xdg-utils/changelog. Direct candidate mailto/xdg-email callsites and indirect desktop invocation need scope review.

## Observed disputed scope results
CI 46756004034 verified exact candidate lexical callsites. Coreutils: two Python list.sort and one UI label, no direct system sort match; host fix status OPEN. Cryptsetup: zero matches; observed Arch hooks owned by mkinitcpio 42.2-1, not Debian initrd. Debian-specific issue has no direct candidate applicability evidenced. Xdg-utils: fifteen desktop-service matches, no direct mailto or xdg-email; local file and release-page opening remains in use. Host patch status OPEN. Indirect runtime behavior and exact package ancestry not proven. The scope investigation is complete, not a declaration that all host CVEs are fixed.

## UMU security comparison
Managed UMU 1.4.4 zipapp contains urllib3 2.7.0 with six OSV IDs (aliases may overlap). Observed system UMU 1.4.3-1 and python-urllib3 2.8.0-1 returned no OSV matches for 2.8.0, but import and launch acceptance still pending. GE-Proton and CachyOS official metadata/checksum files reviewed, not complete binary audit. Prefer evaluating system UMU for the first native Alpha before deciding on necessary managed-runtime security restrictions. No automatic fallback or release clearance.

## Native Alpha mitigation
System UMU acceptance 46759688116 confirmed actual urllib3 2.8.0 import and Windows PE execution. Pause all managed native UMU zipapps until reviewed upstream release, not just one tag. No automatic fallback; files retained. System packages remain external and must be kept updated; zero OSV matches is not security clearance. New candidate required; previous exact artifact cannot be promoted. Other runtime and native dependency review remains open.

## Current candidate decision register — 2026-12-02

Candidate a728030, package SHA256 `18dc0c927968355ecc16a0308ff68da109ada251d334e45830e669c1fecfe079`. [Refresh run 46959887599](https://github.com/JstexKU/GameUnfold/actions/runs/46959887599), artifact 15648302657. The downloaded ZIP digest and four internal checksums were independently verified. Exact direct BUILDINFO scope: 15 identities, five tracker matches at/above fixed, zero open matches; gamemode and innoextract optional versions absent. Historical scope: 370 identities, 256 at/above fixed, 27 open groups representing exactly the existing 50 package/CVE pairs (46 unique CVEs); no runner version drift. OSV 16 historical/runner identities, zero matches. These are scoped observations, not proof of no vulnerabilities.

[Decision register](release-evidence/alpha-security-dispositions.json) retains all 50 historical rows and their provenance. Coreutils upstream ancestry is reported by Codex; downstream correspondence remains open. Cryptsetup CVE-2016-4484 concerns Debian initrd, not an identified launcher execution path; target boot implementation still requires confirmation. Xdg-utils direct mailto invocation was not found by Codex; indirect desktop paths and downstream patch remain open. No blanket dismissal of host vulnerabilities.

Proposed supported baseline (owner approval pending): actual loaded Qt 6.12.1 or later supported patched release, or documented equivalent fixes, on a fully updated supported system. No partial upgrades. See Qt advisories CVE-2026-116337 and CVE-2026-123706. Local Qt 6.12.0 was not acceptable evidence for this baseline; binding version alone is insufficient. System UMU remains conditional, managed UMU paused; no fallback. GE-Proton/Proton-CachyOS checksum and PE launch evidence is not external payload security clearance. Steam Linux Runtime remains open. No application or package changes. Publication BLOCKED.

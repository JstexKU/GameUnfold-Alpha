# GU-040.03e — consolidated provenance evidence

Reviewed 2026-11-29. Private development preview 0.0.30. Not a release certificate. All six format inventories passed their respective jobs. Flatpak passed within the mixed-result run 46280700077; the failed AppImage job was corrected separately. The six uploaded archives contain reports, not distributable binaries. GitHub API artifact metadata confirmed each archive exists, is not expired, and has the listed digest. Archive contents were not independently downloaded in this reconciliation; underlying checksums and tamper rejection are supported by job logs.

| Format | Exact source revision | Run / successful job | Evidence artifact | Scope |
| --- | --- | --- | --- | --- |
| Arch | `f13502b9ca24352cd49dc0794215c06045bae27b` | [46279561025 / 141398413238](https://github.com/JstexKU/GameUnfold/actions/runs/46279561025/job/141398413238) | [15317810825](https://github.com/JstexKU/GameUnfold/actions/runs/46279561025/artifacts/15317810825) | 343 hashed files; 17 direct/build components |
| DEB | `0cbf58732ead00c53d5ef232c29cf5597df166c3` | [46279858745 / 141399336888](https://github.com/JstexKU/GameUnfold/actions/runs/46279858745/job/141399336888) | [15317985664](https://github.com/JstexKU/GameUnfold/actions/runs/46279858745/artifacts/15317985664) | 4036 entries; 7 distributions; 463 native library paths |
| RPM | `0cbf58732ead00c53d5ef232c29cf5597df166c3` | [46279858745 / 141399336735](https://github.com/JstexKU/GameUnfold/actions/runs/46279858745/job/141399336735) | [15317716363](https://github.com/JstexKU/GameUnfold/actions/runs/46279858745/artifacts/15317716363) | 4036 entries; 7 distributions; 463 native library paths |
| AppImage | `2187c7164ed00807d0a7115ff833e5eb0bbf1a48` | [46281232425 / 141403645583](https://github.com/JstexKU/GameUnfold/actions/runs/46281232425/job/141403645583) | [15318431836](https://github.com/JstexKU/GameUnfold/actions/runs/46281232425/artifacts/15318431836) | 5377 entries; 4 distributions; 608 ELF; 1 notice candidate |
| Flatpak | `bf78a63a339e493e02627dba6e14e1046748784d` | [46280700077 / 141401965966](https://github.com/JstexKU/GameUnfold/actions/runs/46280700077/job/141401965966) | [15317574613](https://github.com/JstexKU/GameUnfold/actions/runs/46280700077/artifacts/15317574613) | 4716 entries; 7 distributions; 469 ELF; 22 notice candidates |
| Offline Base | `4b6577546d276412ee40b289afdb74bb699c6b7e` | [46281844725 / 141405572315](https://github.com/JstexKU/GameUnfold/actions/runs/46281844725/job/141405572315) | [15318462359](https://github.com/JstexKU/GameUnfold/actions/runs/46281844725/artifacts/15318462359) | 322 signature-verified dependencies; 397300691 bytes; 124 without local notice candidates |

## Report archive digests (GitHub API)

These SHA-256 values identify GitHub-generated report ZIP archives, **not** package payloads, signatures, or an independently authenticated release manifest. Save private evidence before expiry if needed; expiry dates UTC.

| Artifact ID | SHA-256 | Expires UTC |
| --- | --- | --- |
| 15317810825 | `dff06f48acc55919dca4d0248e7c4bc3354f224eda752940b227dcbea6e22737` | 2026-12-13 15:39:18 |
| 15317985664 | `fd6b0fa41155bc07897da8c8d026b331828e3a1b017af6e9e8fd9a0a00914ad8` | 2026-12-13 15:44:43 |
| 15317716363 | `f9aade258dc769d82503ca34f01cf3095867563258482e785bb065628923e9aa` | 2026-12-13 15:44:46 |
| 15318431836 | `290a4cf0bd94a8bb0e4c249a12541f692990dea0fb4e63f413c1ac47edf1db22` | 2026-12-13 16:00:13 |
| 15317574613 | `a77b29d6cad21570ec829d1b6452030179f92dc9c2065a1ca2aabef99fdfa6a7` | 2026-12-13 15:56:00 |
| 15318462359 | `888c069bca58e72c2a3bce92d6b9478ddb770eb1b9156aa1f3c5ccb7ca21037a` | 2026-12-13 16:04:30 |

## Common source versus exact candidate

Git tree API confirms all five evidence revisions have identical `src` tree `ac4d181982402467ca801a0fc2b21256df06aa27`, `pyproject.toml` blob `561189ffb51588ac37b757d654dac1b3dafd2559`, and `requirements` tree `48ef8cd3418e7d890703d6c015e6e68a4fe3c9ee`. Packaging tree SHAs differ. Thus application source is common across the evidence, but exact commit, build inputs and external dependency resolution are not identical. No single-SHA candidate build or bit-for-bit reproducibility proof exists. Do not promote these inventories to candidate artifacts. Final candidate SHA selection and consistent format builds are deferred until Qt, licensing and signing decisions allow useful release preparation. No unnecessary repeat builds now.

Offline Base: 322 dependency packages, 397300691 bytes (378.90 MiB); snapshot 2026/11/26. The historical GU-035 total 398537886 bytes described a different bundle scope; do not equate the two totals. All snapshot package signatures reverified from trusted Arch keyring in network-disabled container. Zero missing declared license labels; 124 packages without local notice candidates. This is a dependency-only inventory, not an assembled archive with GameUnfold or authorization to redistribute. Host drivers excluded under existing resolver rules.

## Outstanding gates

- Partial CycloneDX documents explicitly mark incomplete composition. File hashes and declared dependencies do not supply full native, transitive and runtime dependency identities; no external schema validation or complete graph proof in this step.
- Package-local notices are candidates, not proof of compliant licensing. One AppImage notice candidate and 22 Flatpak candidates; native libraries, bundled UMU zipapp, AppImage runtime, Qt module terms, and actual source delivery remain to be reviewed. Common license packages can supply standard texts for Offline Base.
- OSV 46277627793: 15 actual CI and six declared Flatpak pins scanned with zero findings; embedded Qt 6.12.0 gate deliberately failed. Native runner Qt 6.12.1 verified 46277982394. No fresh confirmation of patched wheel, no complete native advisory audit; portable and DEB/RPM release blockers remain.
- Physical GU-039.05, actual candidate format testing, owner license approval, signature trust policy, redistribution and release authorization remain open.
- No package publication, no permanent signing keys, no merge or 1.0 release. No new CI for this documentation reconciliation.

## Disposition

GU-040.03a–e preliminary inventory/reconciliation scope complete. Full candidate provenance/reproducibility and release-grade SBOM are OPEN gates in GU-040.06. Do not label them completed because this inventory passed. Proceed to GU-040.04 signing design and disposable-key verification tests only, without selecting a production key or changing system trust.

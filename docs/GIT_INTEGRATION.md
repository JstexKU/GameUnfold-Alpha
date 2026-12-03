# Git integration plan — GU-025

Read-only comparison on 2026-11-26 before fifth audit commit:

- main: b0ed4bb92b1d6916eebf4c303f0129855c405d8b.
- gu-025-benchmarks: 79ee0e29fa6318b2016cb46dd297c4c2055e927e.
- gu-025-audit-hardening: 0811fc7525e78777f798683c93f8a37b48839cad, 469 commits ahead of main and zero behind.
- PRs 1–26 are open drafts; PR 26 targets GU-025, and the preceding PRs form a stacked sequence.
- GU-002 head 99e34c5af9e833132211021c320579a1f51a4bc2 diverges from GU-003 head 1720b1a5ea041c45b48793aa2b7638586852b3e7 (GU-003 12 ahead, 1 behind; merge base 31d38d5cd705f774b5dbaf4704fa6666b3f1e7ba). The direct comparison with 721aaf04 shows exactly one GU-002-only commit, 99e34c5a (Ruff import spacing). Both current and GU-002 source contain the corrected spacing in src/gameunfold/ui/hardware.py; no cherry-pick is needed for that formatting fix. The sixth audit subsequently enumerated all 472 reachable commits in five API pages at c45b4db5 and compared all 25 stage PR heads.

## Proposed process (not executed)

1. Freeze and record every branch SHA and current PR base/head; coordinate with active Codex development.
2. Create a separate integration candidate from the latest audited head. Recheck each earlier head against the candidate if branches advance; the sixth audit completed this comparison at the recorded snapshot. The GU-002-only formatting change has been reviewed and is already present; preserve its history without duplicating the patch.
3. Preserve all original branches and PRs; do not force-push, delete branches, squash away history or modify main during reconciliation.
4. Resolve discrepancies on the integration candidate, run full CI plus manual GPU/UMU/MangoHud checks; record known limitations and security audit findings.
5. Once verified and explicitly approved, open a single integration PR to main, retain traceability to every stage PR, and reconcile existing draft PRs only after confirming their changes are included. Alternatively merge the stack in dependency order with retesting, if preserving separate stage review is preferred.
6. Begin GU-026 from the validated integration head. Keep version 0.0.25 until its actual successor is implemented and tested.

No merge, rebase, PR closure or branch deletion performed by this audit.

## Sixth audit: branch coverage

At c45b4db5454d90020e17180d1dd3fc73e42310dd, all 25 stage PR heads were checked against 472 reachable commit IDs. 23 heads are reachable, two are not: GU-002 (99e34c5a, import spacing) and GU-018 (49180134, correct NUL escapes in PE fixtures). The direct comparisons each show exactly one unique commit; inspection of the current hardware.py and test_game_candidates.py confirms both changes are already present, including the correct PE signature literal. Main is reachable. No code cherry-pick is needed for these two changes. Historical SHAs remain on original branches.

A separate integration candidate may point to this audited history without merging to main. It is a test candidate, not a verified release. Full CI, dependency audit and real hardware checks remain blocking. No original branches or PRs were merged, closed or deleted.

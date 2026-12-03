# Resource and contribution rights review

Historical revision: fb10728279e8536b4ad3d1df97fff938aa4c45f5.

- Two project SVG logos: local vector geometry and gradients; no external image references observed. Origin and right to redistribute must be confirmed by owner; do not infer copyright from Git history.
- Synthetic launch_failure.log: explicitly marked as synthetic; no game execution or real log claimed.
- Five libarchive uuencoded RAR fixtures: verified exact upstream text at v3.8.2; original notices retained in tests/fixtures/libarchive/NOTICE.txt. Preserve their original terms. Per-file license applicability remains open.
- Contributor inventory: API endpoint unavailable via connector; do not infer sole authorship or copyright assignment. A local Git history report will enumerate author counts without recording email addresses, but cannot establish legal ownership.
- GPL-3.0-only applies to own code for which the owner holds rights. Third-party assets and notices are not relicensed. No release authorization.

The evidence JSON pins the reviewed resource and upstream fixture Git blob identities. CI verifies bytes and produces a count of distinct recorded author names on the checked-out branch. No source or binary rebuild is required.

## GU-040.06e6 — scope guard and owner confirmation checklist

The owner selected GPL-3.0-only for own code, not a blanket grant for all repository contents. The scope guard checks the complete tracked asset and fixture directories against the historical five-file register, rejects changed resource bytes or unknown files, checks local SVG geometry and fragment-only paint references, retains the libarchive notice and validates five upstream fixture identities. This is a technical review, not a legal determination or full artifact scan.

Original owner confirmation checklist (see dated update below):

- Confirm the right to distribute both GU logos and under which terms; identify third-party artwork or trademark restrictions if applicable.
- Confirm the authority to distribute project-owned contributions under GPL-3.0-only, and identify any contributions needing separate permission.
- Identify any additional third-party material in project-owned source or assets and its terms. Retain the libarchive fixture notices under their original terms; per-fixture applicability remains OPEN.

For future contributions, record origin, applicable license and any required permissions before incorporating new assets or imported code. A Git author count is not evidence of assignment. No retroactive contributor agreement or owner attestation is created by CI. Do not treat passing scope checks as release authorization.

## Owner statement — 2026-12-01

The project owner explicitly confirmed:

- «Имею право распространять оба логотипа GameUnfold.»
- «Имею право распространять собственный код и внесённые изменения под GPL-3.0-only.»
- «Мне неизвестны дополнительные сторонние материалы, требующие отдельного разрешения, помимо уже выявленных.»

Record the first two as OWNER_CONFIRMED and the third as OWNER_DECLARED_NONE_KNOWN_ADDITIONAL. This is a knowledge-qualified declaration, not a guarantee of absence. Logo license terms, previously identified third-party obligations, per-fixture license applicability and public binary release authorization remain OPEN. The statements are not independent legal findings or a copyright assignment. See `docs/release-evidence/owner-rights-confirmations.json`.

## GU-044 owner policy confirmation

The owner explicitly approved GPL-3.0-only for both existing project SVG logos and public development/approved releases, with the private signing key held locally. The earlier OPEN logo license terms are superseded. No asset bytes changed. Third-party fixture terms, other applicable obligations, production fingerprint and exact release approval remain open. See the machine-readable owner record.

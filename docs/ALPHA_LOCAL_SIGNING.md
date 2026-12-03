# Local signing of GameUnfold Alpha (owner only)

The owner approved local key custody and GPL-3.0-only for both logos. All rights-policy CI passed (46744937191, 46744937196, 46744937333). No production fingerprint is recorded. Do not sign release-channel payloads until substantive security/source reviews are accepted.

## Create a dedicated key locally

On the owner's CachyOS desktop, as the normal user (not root):

    gpg --quick-generate-key "GameUnfold Release Signing" ed25519 sign 2y
    gpg --list-secret-keys --with-fingerprint "GameUnfold Release Signing"

Choose a strong passphrase in pinentry. If a key already exists, stop and inspect it rather than creating another. Record the full 40-character fingerprint of the actual signing key. Export only the public key, replacing FINGERPRINT with the verified value:

    gpg --armor --export FINGERPRINT > gameunfold-public.asc
    gpg --show-keys --with-fingerprint gameunfold-public.asc

Keep the secret key, passphrase and revocation certificate offline/private. Maintain an encrypted backup and test recovery privately. Never upload secret keys to GitHub or CI. The public fingerprint and public key can be shared. No GitHub signing secrets needed.

## Prior candidate provenance

- Revision a728030e13285c27e7998afc1b7bf1dc2aaff1c9, version 0.1.0a1.
- [Arch CI artifact 15645910432](https://github.com/JstexKU/GameUnfold/actions/runs/46953165250/artifacts/15645910432).
- Exact package, source, recipe and ZIP hashes are in [the candidate pin](release-evidence/alpha-codex-candidate.json).
- Exact comparison and disposable signing rehearsal passed. Security, source and physical acceptance are pending. Publication BLOCKED.
- Revisions 0eaaef2165a1d43f8c77eb85c7ed01eab147e2d6 (artifact 15547322542) and e51e400a8f76d1f8c8e649e04d6c6aa1f5f05987 are historical.

Verify original ZIP bytes and internal inventories in separate fresh directories.

## Current candidate inputs — DO NOT SIGN YET

- Revision `50cb11e9ccb1953855db9ca6e3b2f7f3b14608b7`.
- [Artifact 15654123767](https://github.com/JstexKU/GameUnfold/actions/runs/46968684939/artifacts/15654123767).
- [Exact hashes](release-evidence/alpha-final-candidate.json) and [remaining acceptance](ALPHA_FINAL_RC.md).
- Package and manifest signatures passed disposable rehearsal. Source-delivery is currently BLOCKED by open component reviews.

## Signing workflow (after substantive clearance)

Use a fresh owner-controlled staging directory. Keep exact approved package, corresponding source archive, recipe, license notices and review inventory. Verify binary/source/recipe SHA256 against independently pinned accepted evidence. Sign the package with a detached binary OpenPGP signature:

    gpg --local-user FINGERPRINT! --digest-algo SHA256 --detach-sign gameunfold-0.1.0a1-1-x86_64.pkg.tar.zst

Do not overwrite existing signatures or sign modified binaries. Use the existing manifest and signed-source-delivery contracts to verify all accepted staged files; a package signature alone does not satisfy release policy. Publish only public key, approved payloads and signatures, never secret material. Independently communicate fingerprint; users must not trust a key merely because it accompanies a package. Physical acceptance must verify native pacman signature policy without disabling checks.

This guide is preparation, not a production signature or authorization to publish. Current external runtime security, transitive dependency review and third-party fixture/source obligations remain open.

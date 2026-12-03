# Local Arch Offline Base assembly (development only)

This operator procedure creates an unsigned private development archive on a machine that already has the exact historical Arch dependency cache and native build prerequisites. No dependency redistribution by GameUnfold is authorized. The 2026/11/26 snapshot is historical and has unresolved security findings; do not treat it as a recommended current production installation.

Use a separately trusted acquisition lock and SHA256; the historical CI evidence is [46609832699](https://github.com/JstexKU/GameUnfold/actions/runs/46609832699), artifact 15467069042, available subject to retention. Verify the archive digest independently. Populate the cache first using the lock-aware prefetch described in `packaging/arch/offline/README.md`. The rootless image must already exist. On the preparation machine, use a clean checkout and installed native build prerequisites compatible with the snapshot's Python ABI.

```bash
bash packaging/arch/local/assemble.sh /path/to/arch-upstream-lock.json TRUSTED_SHA256 /path/to/new-output
```

The output path must not exist and must be in an operator-controlled parent directory without spaces or colons. The script refuses root, a dirty tracked checkout, incompatible/missing prerequisites, busy cache, wrong lock digest, or differing package/signature hashes. Package verification and repository assembly run in network-disabled rootless Podman with read-only package cache. The existing native application build runs locally without dependency installation; it uses a committed source archive and PIP_NO_INDEX, but is not a network sandbox. It creates a separate unsigned package, archive and round-trip checksum verification. The local result contains the archive, checksums, acquisition lock and reports; no payload upload. A failed operation may leave an empty output directory. No target installation or automatic trust changes occur.

The installer still refuses unsigned application packages. Do not import disposable CI keys or bypass signatures. Owner-selected trusted signing, actual physical installation, security and redistribution gates remain open.

## One-command preparation

Add `--fetch-missing` to the assembly command to acquire missing locked files, if necessary, without re-resolving the snapshot. The default remains cache-only. The cache is inspected under the shared lock by exact package and signature SHA256, not size alone. Complete cache skips package downloads even in acquisition mode. Invalid files cause refusal with filenames; inspect/quarantine them manually before retrying. No implicit cache deletion or trust override. A missing container image may be pulled only in explicit acquisition mode. Package-download progress uses the existing bounded downloader. Both pre/post cache reports are retained alongside the archive. Signature trust and exact locked byte verification are still mandatory. The historical snapshot is not production-cleared.

## Verify on the destination before installation

Transfer the archive and acquisition lock by a trusted means. Obtain the expected archive SHA256, lock SHA256, exact Git revision and version independently from the trusted preparation machine; a checksum file sent alongside an untrusted archive is not authentication. Run the verifier from a trusted checkout (Python 3.12+ and zstd), not code inside the archive:

```bash
python3 packaging/arch/local/verify-transfer.py ARCHIVE NEW_DIRECTORY \\
  --archive-sha256 TRUSTED_ARCHIVE_SHA256 --lock LOCK_JSON \\
  --lock-sha256 TRUSTED_LOCK_SHA256 --revision EXPECTED_FULL_GIT_SHA --version 0.0.30
```

The verifier copies and hashes the archive before reading it, stages only expected regular files and two canonical relative repository links, refuses duplicate/unlisted paths, hardlinks, device entries, wrong hashes, and an existing destination. It checks all 322 package and detached-signature byte hashes, three checksum inventories, the embedded plan, revision and snapshot Python ABI. No executable permissions are taken from the archive, no file inside it is executed. Use an operator-controlled destination parent, without concurrent modification, and allow space for the archive copy and extracted bundle. This is a trusted-input development transfer verifier, not a general hostile archive sandbox, OpenPGP re-verifier or proof of authenticity of a checksum supplied by an untrusted sender. The installation-time independent trusted signature checks remain mandatory; the unsigned application remains blocked for installation. No root or network needed for the transfer check.

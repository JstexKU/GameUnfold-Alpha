# Source and notice delivery contract — GU-040.06e1a

For future owner-controlled staging, one manifest per exact binary artifact. Flat filenames, SHA256, sizes, one binary, exact source revision and format. Each bundled component must have locally available notice, source, build recipe and review files; patch files are referenced where applicable. External/build-only components require a scope review instead of automatic redistribution. Own code must be GPL-3.0-only and match the candidate revision.

This conservative structural contract is intentionally not an automatic compliance decision. It does not prove a component list is complete, source corresponds to binaries, reviews are truthful, or patches are exhaustive. A separate verified artifact inventory and human review are mandatory before signing and release. A review status is not a license grant. Upstream URLs alone do not satisfy the bundled source requirement. The existing signed release manifest remains separate; future release staging must include source-delivery evidence in the signed file set.

Per-format boundaries: Arch application own payload versus system dependencies; DEB/RPM bundled Python/Qt versus system libraries; AppImage bundled runtime, CPython, Qt and native libraries; Flatpak bundled app/UMU/Kerberos/wheels versus external runtime/extensions; Offline Base all actually redistributed snapshot archives plus application, if selected. No decision to publish a full offline snapshot is implied.

CI uses synthetic files only, rejects missing source/notices, tampering, traversal, duplicates, wrong revision/license and unresolved review. No package builds or downloads. Public binary release remains NO-GO.

## Signed staging binding — 06e1b
The signed verifier first checks the detached signature and all files against the pinned key, then checks source delivery and a separately supplied inventory SHA256. The inventory is a signed review material and contains exact binary hash, format, revision and reviewed component identities. A matching inventory does not prove that the inventory generator identified every embedded component. Actual per-format inventory generation and independent review remain required. Disposable fixture keys only; no release authorization.

## Historical inventory bridge — 06e1c
The bridge creates six format-specific review inputs from pinned historical inventories. It preserves exact artifact hashes where available, ELF occurrence hashes, external dependency candidates and offline PKGBUILD evidence. It does not emit a trusted component-inventory.json or mark any component reviewed. Offline has no full binary hash; the final candidate must be built and inventoried separately. Review inputs must be reconciled to exact component identities and corresponding source before the signed source-delivery contract can be used.

## GU-044 exact Arch candidate checkpoint

See [exact source review](ALPHA_SOURCE_REVIEW.md) and [machine-readable inventory](release-evidence/alpha-arch-source-review.json). Binary/source/recipe linkage verified; source-only third-party attribution and signed staging remain open. Publication BLOCKED.

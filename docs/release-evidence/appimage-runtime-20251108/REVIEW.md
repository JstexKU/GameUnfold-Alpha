# Runtime license evidence — GU-040.06d3c1

Source tag: https://github.com/AppImage/type2-runtime/tree/dd6cebedcbddde9c82f89b011e8e1d40b6e43868

Original LICENSE and build recipes are preserved as upstream evidence, not executed. Runtime MIT notice identifies musl, libfuse, squashfuse, zstd and zlib. Makefile also links mimalloc; investigate actual retained code and license. Build scripts identify Alpine 3.21 but not exact package revisions.

| Source candidate | SHA256 in upstream recipe |
|---|---|
| fuse-3.15.0.tar.xz | 70589cfd5e1cff7ccd6ac91c86c01be340b227285c5e200baa284e401eea2ca0 |
| squashfuse 0.5.2.tar.gz | db0238c5981dabbd80ee09ae15387f390091668ca060a7bc38047912491443d3 |

The libfuse patch is part of the source candidate and must be included in corresponding-source review. Obtain and verify the two archives, extract original license texts, and investigate Alpine package versions and mimalloc. Do not assume that recipe-level linkage proves retention of every library or that the tag proves reproducible binary provenance. Static LGPL obligations and source/relink delivery remain open. NO-GO for public release.

## GU-044 source-scope remediation

The four cached Alpine APKBUILD copies and the libfuse mount.c patch were removed from the current tree because recipe redistribution terms and patch attribution are not fully established. This directory is historical, incomplete, non-executable evidence, not a build kit. The exact upstream revisions, paths, blob identities and SHA256 are preserved in [alpha-source-remediation.json](../alpha-source-remediation.json). Historical evidence workflows may copy this reduced directory; it must not be interpreted as containing the removed materials. For future AppImage work, obtain and verify upstream files privately and resolve their applicable terms before redistribution. The old a728030 archive and Git history still contain the original files. No publication authorization.

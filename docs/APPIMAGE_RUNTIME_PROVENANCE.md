# AppImage runtime provenance — GU-040.06d3b2

Private evidence, not release clearance.

- Accepted AppImage artifact 15355582183, source d633177c6237a8c40a120f71f03da0481566cee9.
- Pinned runtime release 20251108 SHA256 2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d.
- Byte comparison [46397319603](https://github.com/JstexKU/GameUnfold/actions/runs/46397319603): equal length 944632, one range of 16 different bytes.
- Classification [46397993957](https://github.com/JstexKU/GameUnfold/actions/runs/46397993957): range [932096,932112), only .digest_md5, no executable section intersections, identical section layout.
- Upstream [appimagetool 1.9.1 tag](https://github.com/AppImage/appimagetool/tree/8c8c91f762b412a19f4e8d2c4b35afb98f2d7c81) resolved via GitHub API. Reviewed [src/appimagetool.c](https://github.com/AppImage/appimagetool/blob/8c8c91f762b412a19f4e8d2c4b35afb98f2d7c81/src/appimagetool.c) and [src/digest.c](https://github.com/AppImage/appimagetool/blob/8c8c91f762b412a19f4e8d2c4b35afb98f2d7c81/src/digest.c). The former locates .digest_md5, computes a digest with appimage_type2_digest_md5, seeks to the section and writes 16 bytes. The latter contains the digest implementation.

Disposition: observed byte differences are consistent with the documented implementation of the pinned packaging tool. No independent recomputation of the embedded MD5 or verification that the release binary was built from the exact source commit; MD5 is not a trust mechanism. Preserve SHA256 verification of the whole artifact. No changes to binaries or package recipes. Runtime license, statically linked dependencies, exact corresponding source and final release gates remain OPEN.

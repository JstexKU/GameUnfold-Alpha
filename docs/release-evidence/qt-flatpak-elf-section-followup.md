# GU-040.06e2c4 — Flatpak ELF section follow-up

GU-040.06e2c3 at 7ccaa7f1: runs 46589339293 and 46589339366 passed. Artifact 15459086240, SHA256 a956ca84ab6c2693db2c905112e791aa3cb5efb50c87f5aa6c8e915170a1a800. All five Build IDs and dynamic symbol texts match; four nonempty executable-section maps match. libicudata executable evidence is not established by that check. No --strip-debug exact match. All five remain open.

This follow-up compares file-backed allocated section hashes (including data), and tries explicit GNU strip/objcopy transformations on disposable copies only. No package rebuild, no execution of inspected binaries, no source/security clearance. CI pending. Release NO-GO.

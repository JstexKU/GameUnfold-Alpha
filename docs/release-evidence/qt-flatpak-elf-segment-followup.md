# GU-040.06e2c5 — ELF segment evidence

GU-040.06e2c4 at 0db1aa9: CI 46590721165 and 46590720493 passed. Artifact 15459341922 SHA256 e43132ca0ca6518fa3894dbd32116a6e6fcd3c28e206e7f2609be03c734b23c3. All five parsed file-backed allocated section maps match; none of the tested GNU strip/objcopy transformations reproduce historical hashes. Five remain OPEN.

Follow-up parses exact verified ELF64 little-endian inputs directly, compares program headers, PT_LOAD bytes, section records including NOBITS, and all file-backed section digests. No rebuild or execution, no security or legal clearance. Release NO-GO. CI pending.

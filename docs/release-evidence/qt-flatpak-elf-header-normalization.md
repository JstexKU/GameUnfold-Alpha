# GU-040.06e2c6 — bounded ELF header normalization

GU-040.06e2c5 at 5cc6857 passed CI 46591550646 and 46591550741. Artifact 15458579720 SHA256 6ece3046c95bddd6ea55abd636634b82f27627a5e10e188e1be56f7aa649d222. All five program header tables and allocated/NOBITS section records agree. Raw PT_LOAD bytes differ; reported ELF header differences are shoff, shnum, shstr. Nonallocated section differences include debuglink and symbol/string tables, and for four files comment/build attributes.

Next compare each file-backed program segment after replacing only the bytes of these three ELF64 header fields on disposable in-memory copies. Record all unexpected byte differences; do not normalize other bytes. No claim of whole-file identity, source correspondence, security clearance or legal compliance. Release NO-GO. CI pending.

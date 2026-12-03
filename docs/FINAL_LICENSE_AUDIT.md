# GU-040.06d8 — final license evidence decision

Status: historical evidence audit completed; CI passed. Public binary release: **NO-GO**.

Owner selected GPL-3.0-only for own code; packaging contracts and historical builds passed. Third-party notice draft contains 582 unique texts and 1180 origins across six formats. Historical artifacts span different revisions; no final candidate is selected. Exact applicable notices and corresponding source, rights to resources/contributions, Qt patch evidence, native advisory review, production signing, physical acceptance and explicit release authorization remain open. No public binary release or claim of legal compliance.

The final audit workflow verifies historical artifact hashes and emits a machine-readable decision. It does not rerun security scans or package builds. The Qt 6.12.0 advisory evidence is historical and must be reassessed against a future candidate. The owner source license is independent of the internal binary release gate.

- GU-040.06d8 runs 46525137046 and 46525136998 passed; artifact 15430545124 SHA256 c8e788d3c7f7f89c0d41cce963dcb29814610c890c6494e45d685c1384695c5c. Historical evidence audit 8/8 complete; nine unresolved release gates, NO-GO. GU-040.06e is the remediation phase, not additional inventory: prioritize exact applicable notices/corresponding source and source-delivery tests, verify rights with owner, native advisory review, and patched Qt availability before candidate rebuild. See docs/RELEASE_REMEDIATION.md. PyPI project pages reviewed 2026-12-01 still showed 6.12.0; no patched stable 6.12.1 wheel confirmed. No repeat of known failing security audit.

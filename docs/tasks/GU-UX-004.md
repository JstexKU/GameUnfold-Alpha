# GU-UX-004 — post-feedback UX regression audit

Open. Historical reports are leads, not assertions that current code is broken. Inspect current source and tests, reproduce where feasible, correct only confirmed gaps, and keep Russian and English UI.

| Check | Acceptance |
| --- | --- |
| Launch navigation | Primary library launch stays in intended library view; explicit test launches still work; trust prompts preserved |
| Torrent add/resume | Verify intended start/pause state, persisted resume and explicit user controls |
| Steam artwork | Verify portrait CDN candidates, modern and legacy URLs, bulk import/fetch, visible AppID action, failure preserves AppID and custom artwork |
| Localization | Check dialog controls, messages, error states and English/Russian switching |
| Themes and sizing | Check light/dark, contrast, scaling and narrow windows without clipped controls |
| Trust | Reconfirmation on relevant settings changes; cancel does not launch |

Inspect existing regressions before adding duplicates. Use synthetic fixtures for deterministic network failure and stale records; actual Steam CDN and physical UI checks remain separate. Do not alter app architecture. Record evidence and remaining physical checks in docs/ACCEPTANCE.md.


## Audit findings
Baseline Linux CI 46085295872 passed. Existing tests cover library launch navigation, native torrent resume/recheck, cached cover priority, metadata timeouts, localized themes and responsive layout. Source inspection confirms new downloads already default to auto-start, while restored tasks intentionally remain paused. Two confirmed gaps: direct cover download committed a new AppID before retrieval succeeded; environment edits did not clear remembered trust. Defer AppID linking until successful retrieval with existing mapping revalidation; invalidate trust on changed saved entries. New Qt regressions require CI. Live Steam CDN, physical scaling and actual UMU remain open.


## Follow-up
Linux CI 46085933022 and Arch 46085933020 passed on fb35128231dd58863c4bc184a7602cf5a75c316e. Add a Qt regression for both magnet and torrent additions with auto-start enabled/disabled; existing native tests cover transfer and restored-task recheck. Imported Steam references currently use local Steam artwork only; bulk network retrieval of missing covers is an unimplemented enhancement, not a confirmed regression. Track separately instead of silently enabling network traffic. Real CDN and physical UI acceptance remain open. New regression pending CI.


## Localization and compact dialog audit
Linux CI 46086652576 passed on 693fa8af4c58c8463f48ceb22dc5cec5e1a61d30, including the four new torrent auto-start cases. Existing cross-page tests exercise system/graphite/paper themes, Russian/English, compact navigation, 430-pixel library reflow, handheld mode and screen keyboard; rendering alone does not prove all physical DPI or translation cases. The new environment editor lacked the shared bounded dialog sizing and a scrollable form, and Russian validation errors hid the specific unsupported variable. Adopt the existing fit_dialog pattern, keep Save/Cancel outside scrolling, and translate specific validation errors. Add compact-dialog and localization regressions; CI pending. Bulk cover retrieval remains in BACKLOG.md.

## MaiBook M physical report
Verified package 809d5893826055dd97d158db7e75073d14d5faa6. User reported three cover requests ending in HTTP 403/404. AppIDs and network response details not provided. Legacy paths exhausted without discovering fresh Store header when uncached. Add bounded explicit metadata fallback, typed unavailable result and localized status; retain prior artwork and mapping. New CI and physical retry pending.

## Explicit bulk artwork follow-up
GU-039.04c live provider check passed 46264572670. Implement explicit library-wide batches up to 50 distinct AppIDs, skipping manual/cached/local Steam artwork, with cancellation, progress and partial results. CI pending; no background requests.

Bulk artwork automated regression passed 46266290579 (25 tests each Python, full-tree Ruff); live provider and Arch evidence retained. Remaining physical UI/DPI and user-specific CDN retry not certified.

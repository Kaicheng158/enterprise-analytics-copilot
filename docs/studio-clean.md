# ST-CLEAN · Review and export the analysis input

For the current format and scope selector, see [ST-READ](studio-reading.md). The two original download shortcuts below describe the earlier release. The same preparation decisions and retention rules apply.

## Acceptance plan · 2026-12-25

Base da20422. Test only with synthetic inputs, a disposable PostgreSQL profile, and no paid requests. Each acceptance condition is required. Record failed checks, then rerun affected cases after fixes. This is a local Studio change. Keep all existing release holds and separate user review.

1. Remove the two-line footer from the question area in both languages. Keep upload enforcement, expiry, navigation, drafts, data checks and report downloads.
2. Preserve original preview through choose, review and ready. Only show the cleaned view for a finished preparation. Enter it through the same dialog or from checks. Verify row numbers, headers, selected sheets, paging, empty cells and error recovery at desktop and narrow widths.
3. Independently compare cells, counts and sheet order with synthetic inputs for automatic trimming, skipped blanks, required-value exclusions and both duplicate decisions. CSV covers the full active sheet. XLSX covers all selected sheets. Verify cached results only, inert text and identifiers. No source replacement or extra history.
4. Check readiness, upload ownership, session, revision and project boundaries, expired/deleted/archived access, changed bytes, selection and interrupted work. No partial downloads. Re-run current frontend, backend and disposable account integration suites.

## Scope and behavior

- In Analysis studio, open Preview data and switch between Original data and Cleaned data. The checks summary also opens the prepared view directly. No further decision is made in the preview. A sheet that was never imported remains available only in the original view. Switching between views leaves the selection, report, question and draft intact.
- The cleaned grid displays the source row number, trimmed headers and cells. It skips preambles, header records and blank lines. It follows the confirmed decisions for duplicates and incomplete records. Optional missing fields stay blank. This is the import used for analysis, before question-specific grouping or filtering. Its count excludes headers. The row jump uses position within the active view.
- Download CSV to include every record on the displayed sheet, or Excel to include all imported sheets in selection order. Both include headers. The left-side row number is a reference in the viewer and is omitted from downloads. Report CSV and PPTX still contain results. The hidden upload limits and the original one-hour expiry still apply. Local downloads remain after server expiry.
- CSV is UTF-8 with a BOM. Formula-like fields receive an apostrophe to prevent spreadsheet execution. Prefer XLSX for literal text, IDs and leading zeros. The new workbook has filters and frozen headers. It exports saved values without source formulas, links, styling or macros. Excel dates may appear as numbers. Very large outputs may be too large to import again under the existing upload policy.

## Execution and bounds

- The project table routes accept GET requests at `/{uid}/preview?view=cleaned`, `/{uid}/cleaned.csv?sheet=0` (zero-based original index) and `/{uid}/cleaned.xlsx`. Omitting the preview mode preserves original coordinates. Only a ready import with verified preparation evidence can supply cleaned rows.
- Inside the existing isolated preview worker, `clean_view.py` reads the original digest-checked source and replays `quality.filtered` using the recorded header and choices. Each sheet must match the source positions and count in the report. The owner, live access, expiry, selection and report are checked again before delivery. No model, stored export, new database table or change to historical results.
- The shared worker slot keeps the existing page limit of 50 records and 4 MiB. A complete file is bounded to 128 MiB to allow encoding and quoting overhead within the worker memory budget. The worker has a 512 MiB memory guard, with up to 240 seconds for a download. A failure returns no partial file. Replaying from source can increase latency for large uploads.

## Verification

- Original repository, `analytics-agent-env/bin/python -B -m unittest discover -s tests` passed 1,245 checks. The sandbox denied process usage inspection in the first focused run. The same five original tests passed with normal process inspection enabled. A separate run in the clean archive lacked the local configuration used in an existing key-leak check. The original repository passed without copying the configuration or altering the check.
- `node --test frontend/studio/tests/*.mjs frontend/workspace/tests/*.test.js` passed 278 checks. `analytics-agent-env/bin/python -B -m scripts.verify_studio_sync` passed with an isolated PostgreSQL instance, including keep/remove decisions, restored history, other owners, access revocation, deletion and expiry.
- Browser trials on the isolated app passed 45 Chinese narrow-screen and 44 English desktop checkpoints. Both went to another page, changed sheets and downloaded the full cleaned CSV and XLSX. An independent workbook reader checked the eight browser downloads together with a CSV parser. Per language the workbook cases covered 949 cells from two 72-row worksheets and 21 cells from a filtered input with two retained records plus headers. No new model call was triggered by a preview or download. Existing analysis paths used synthetic replay.
- Manual follow-up: verify selecting the right scope from the two download buttons and locating a retained record in the original. Existing business review and public release remain on hold.

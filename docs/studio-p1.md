# Studio P1 · Charts, reports and concurrent access

## Test plan · 2026-12-25

Baseline 49efd8f. In the active Studio, report charts always open as bars and collection cards alternate by index. A long monthly series can show only the first eight bars even when the headline describes the latest observation. Every check below must pass. Preserve failures and recheck affected paths. Existing deployment and domain acceptance holds continue.

- ST-CHART. Exercise ranking, low-first order, equal values, signed changes, monthly and quarterly trends, out-of-order dates, missing periods, missing values, singleton, invalid or truncated keys, complete and incomplete composition, percentages, exact decimals, ties and manual overrides. Verify one recommendation per panel across report and gallery, no invented denominators or interpolated gaps, row identity on drilldown and original export order. Use question intent only within the capabilities of the verified panel.
- ST-BRIEF. Exercise Chinese and English. Verify primary finding, advice, scope, data-quality caveats and a route to source values. Secondary measures must never change the reported answer, active question or parent. The downloaded summary must match the current authorized report and carry the qualifications. Preserve all earlier formats, precision, follow-up, project switching, escaping and mobile operation.
- ST-LOAD. Use a temporary isolated profile, synthetic workbooks, fake provider and private test ledgers only. Check per-account and platform caps, duplicates, unknown results, parallel reads and submissions, cross-project isolation and cleanup. Count actual mock dispatches and reservations separately from HTTP responses. Report timing observations as local samples. Do not infer public capacity.
- Regression. Run Python discovery, Studio and workspace Node tests, isolated PostgreSQL tests and bilingual browser checks. No real provider calls, user files, changes to grants or production deployment. Use a development branch checkpoint until independent review.
## What changed

Open a saved result in Analysis studio. The first finding stays tied to the question. When another measure is useful, choose a shortcut or use the full list. Inspect a bar, point or donut label to find the exact value in the table. Arrow keys, Home and End move between time points. The choice of chart is local to the current view. Reopening a result restores the recommendation.

| Question or data | Default | Guard |
| --- | --- | --- |
| Compare or rank groups | Horizontal bars | Use the verified order, keep ties and show signed values around zero |
| Calendar trend | Line | Require a complete list of unique period keys and at least two observations. Break the path on missing months, quarters, years or values |
| Parts of a total | Donut for explicit composition questions | Only 2–6 distinct positive groups of at least 0.1% each, with an exact additive total. Rankings take priority |
| One row | Single value | No implied comparison. Omit panels without observations |

The chart policy uses the authorized panel and English or Chinese question cues in the browser. The figure and gallery use the same defaults. The cues can miss paraphrases or mixed requests. The group limit and minimum slice are presentation choices. A validated percentage can still be shown in the table when there are too many groups for a donut. No aggregation into an invented remainder. The full result keeps its supplied precision and row order on export. No change to the planner, prompt, raw data or calculation contract.

The lead and advice precede the visual. Additional measures are marked as supporting evidence. Check warnings can open the relevant assumptions directly. Other evidence stays under a separate disclosure. Export report offers a plain-text summary for a DeepSeek comparison with a finding and data. The client fetches the matching authorized history entry again, verifies the selected turn and expiry and serializes only its question, scope, finding, available advice, comparisons and limitations. This file may include sensitive text from that question and its results. A downloaded copy persists on the device. Existing result tables, the presentation for all saved reports in one file version and cleaned data downloads keep their previous scopes.

## Test procedure and findings

Run with the project's Python environment, Node and disposable PostgreSQL prerequisites. Each scenario must pass individually. Rerun the affected complete scenario after a fix. No relaxed assertions. Model responses in this stage are synthetic.

```sh
python -B -m unittest discover -s tests
node --test frontend/studio/tests/*.mjs frontend/workspace/tests/*.test.js
python -B -m scripts.verify_studio_pressure
python -B -m scripts.verify_studio_hybrid
```

- Python passed 1,289 tests. Node passed 311. The additional frontend cases exercise full-length series, time gaps, exact ranking, unavailable or ambiguous shares, translation, untrusted labels, stale or mismatched summaries and export scope. Existing replay, branch and personal-key checks passed in a disposable hybrid session with only the local port remapped to 18836.
- A temporary browser driver exercised a fresh English desktop account at 1440 px and a Chinese phone account at 390 and 320 px. First run passed 92 checks. Review found that an automatically chosen donut could leave the selector showing bars. The original run only switched to it manually. Fixed the selected option and added a direct warning link. Extended rerun passed 48 English and 50 Chinese checks. Each account made exactly five mock submissions. No additional sends during chart selection, downloads, history or evidence navigation.
- Reproduce the flow with two synthetic sheets, 144 rows and three products. Ask for the most popular product, reasons and a flagship. Verify C leads with 720 of 1,440 units. Switch visual measures to profit and verify B at 10,560 without changing the finding. Check the assumption link and keyboard focus. Continue the signed report with profit first, then ask why. Verify the parent, comparison, scope and TXT, JSON and PPTX downloads. Ask independently about unit share, switch the recommended donut to bars and back. Ask for a monthly trend and check all 24 points including both endpoints. Return from the gallery to a supporting measure of the original report. Remove only the synthetic upload, check empty history and sign out.

### Concurrent access and cost controls

A fresh process on loopback port 18837 uses a temporary ledger, eight accounts with identical file bytes, independent projects and a recording transport. All eight initial reservations must reach the barrier within 12 seconds. The provider hold is bounded at 15 seconds, the client timeout at 20 seconds. No retries. Counts and returned content are hard gates. Latency is descriptive, including local services.

1. The first baseline run missed the initial barrier. The second reached it but returned an unexpected 429 in a later seven-user wave with budget remaining. A controlled two-owner test with a 3.65 second delay in the first pre-send check reproduced a busy refusal after roughly 3.23 seconds. This isolated one contention mechanism. The first timeout had no independent trace.
2. Each short ledger transaction now enters a process-local writer gate with an eight-second limit. SQLite still arbitrates external writers. Model transport runs outside the transaction. Synchronous hybrid requests reuse a request-local database socket while each authorization still has a new transaction. The controlled wait then completed both reservations. The full third run passed. This can occupy a connection during the model wait. A saturated or multi-process host still needs separate capacity checks.
3. Review found a window for expiry or logout during usage lookup. The final session, project and revision checks now follow the wait. Controlled endpoint tests returned 404 on expiry and 401 after logout. Final full pressure repeat passed with the original bounds.

| Final isolated run | Count | Median ms | P95 ms | Maximum ms |
| --- | ---: | ---: | ---: | ---: |
| Initial requests including deliberate hold | 8 | 3843.7 | 3982.5 | 3982.5 |
| Other new submissions before the last slot | 11 | 2332.6 | 2635.2 | 2635.2 |
| Overlapping duplicates | 8 | 312.6 | 508.5 | 508.5 |
| Replay | 9 | 1517.5 | 1641.8 | 1641.8 |
| Per-account refusal | 1 | 150.3 | 150.3 | 150.3 |
| Last daily slot | 7 | 656.2 | 889.5 | 889.5 |
| Wrong user or project | 26 | 661.7 | 862.3 | 880.5 |

Nearest-rank timings. Among 44 submissions there were 20 mock sends, nine free replays and 15 controlled refusals. One of seven accounts obtained the final daily slot. All 20 ledger reservations completed and matched the signed histories. No pending charge. All 26 separate cross-account or cross-project attempts returned 404 without changing the ledger. These cover table metadata, original and cleaned previews, cleaned exports, history, slides and analysis.

Seven simulated Melbourne days separately admitted 35 of 56 requests from one owner, five per day. Across 24 owners, platform admissions out of 168 attempts were 20, 20, 10, 0, 0, 0 and 0. The 50 reservations represent USD 0.50 at the fixture rate. Seven personal-key receipts stayed separate. Verified expiry, unknown provider outcome, duplicate pending requests, restart, ninth-user refusal and personal-key changes. No paid calls, grant changes, production traffic or customer files in this evaluation.

## Design references and limits

Review drew on the ONS guidance for [lines](https://service-manual.ons.gov.uk/data-visualisation/chart-types/line-chart), [bars](https://service-manual.ons.gov.uk/data-visualisation/chart-types/bar-charts) and [parts of a total](https://service-manual.ons.gov.uk/data-visualisation/chart-types/pie-and-doughnut-charts), and W3C's [complex images tutorial](https://www.w3.org/WAI/tutorials/images/complex/). The table, direct labels and accessible controls preserve a second way to inspect values. OWASP [object authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/) and [resource consumption](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/) informed the isolation and limit scenarios.

Engineering checkpoint only. No production rollout, public capacity claim, security certification, independent business acceptance or measured improvement in reading time. Preserve the current ledger, history and profile on upgrade or rollback. The previous application revision is 49efd8f. Deployment requires a separate decision.

# Studio product ranking • R06 / ST-DECIDE / SCL-01

## Frozen design and checks

Before this change, an otherwise valid 201-product import with ties could stop at groups.
A different 201-product input succeeded but dropped the complement of the ten-row
preview. Studio then stopped at live_groups before planning. A truncated preview
cannot support a low rank, a second objective, or a check for a unique winner.

For each independent synthetic fixture require exact Decimal agreement with the
known totals, leaders and ties. Include 40/41, 200/201, thousands of products,
ascending and descending, tied and all-tied, another metric with a different winner,
an off-screen follow-up, missing evidence, and signed file recovery. Check CSV and
XLSX, the private aggregate, displayed results, slides and prior turns. All assertions
must pass. An incomplete comparison must still stop before a charge. No catalog
labels or raw rows may enter the provider request. Keep resource, time, access and
spend bounds. Run unit, frontend and isolated service checks. Preserve failed runs
and explain corrections. Simulated planning gives no evidence of live model quality.
No participant or paid trials in this change.

## 2026-12-28 • Local implementation

- `engine.Cube` keeps complete item aggregates privately. `ranking.candidate_panels`
  restores them for execution. Studio v4 resolves broad financial questions against
  an available estimated profit, then transaction net or recorded sales as a
  screening measure. Net is positive line amounts less reversals. Positive-quantity
  transactions with a positive amount contribute to units. Zero-value and reversal
  lines do not add units. Explicit missing profit is withheld.
- `decision` checks secondary measures, joint winners and losses before a report
  is windowed. A complete comparison over 200 products sends ten rows per metric,
  the original total and group count, direction and global leader multiplicity.
  A tie does not select a unique subject for a follow-up. Charts, table exports
  and slides distinguish displayed groups from the full eligible population.
  The optional timeline is withheld when a tied set cannot fit the chart budget.
- `demand_probe` counts comparisons by grouping equal prices before updating
  a Fenwick tree of unit counts. Each product requires logarithmic work after
  sorting. Missing coverage still blocks the price inference. Recent changes use
  a separate sparse limit of 62,000 product-days. Above it no change is inferred.
- `routes` can recover a still-authorized prepared import with missing items.
  It checks the original sheet selection, exclusions, checksum, authorization
  and file digest, then reproduces the previous figures through the isolated
  worker. Signed history stays immutable. At most two private worker replies
  (8 MiB each) are reused in memory. A hit still verifies the original bytes,
  permissions and file lifetime. Expiry denies access, deletion clears entries.
  Internal scans use import limits of 200 CPU seconds, 240 wall seconds and
  768 MiB. Public preview, upload, aggregate bucket, history and billing limits
  remain. No claim of unlimited records or real-provider acceptance.

## Development evidence

At baseline `6e40a48`, distinct 201 and 4,000 product fixtures returned
`live_groups`. All-tied equivalents returned `groups`. Both 200 controls passed.
The first broad financial intent cases also failed. During integration a damaged
small panel reported the wrong error. Restored `live_fields` for that case and
kept the old pre-charge stop when full candidate evidence is unavailable.

- `tests/test_wide_catalog.py` checks 4,096 products, including positive sales
  versus reversals, changed criterion, 4,000-way ties, an off-screen loss,
  320-product change reconciliation, null ratios and pair totals against enumeration.
- `tests/test_item_replay.py`, `test_return_intent.py` and `test_ranking_integrity.py`
  include CSV/XLSX replay, scope isolation, signed branches, export, stale authorization,
  pre-charge rejection and cost completeness. Final targeted run passed 100/100.
- `python -B -m unittest discover -s tests` passed 1,689/1,689. Node 24
  `--test frontend/studio/tests/*.mjs frontend/workspace/tests/*.test.js` passed 449/449.
  `python -B -m scripts.verify_studio_hybrid` and `python -B -m scripts.verify_practice_browser`
  passed on disposable PostgreSQL 17 with simulated transport, including two
  display widths, signed history and daily limits. Suites overlap. No new live call,
  unseen evaluation, production release or participant result is claimed.

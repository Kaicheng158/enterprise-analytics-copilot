# PV2-05a.7 — verified terminal handoff acceptance

2026-12-12. This is an additive repair, not a reclassification of the previous failure. The original [blocked review](pv2-05a7-final-review-blocker.md), Adapter v1/v2 manifests and results remain unchanged.

**Final local acceptance: PASS.** Full offline 588/588; full isolated PostgreSQL 348/348 (242.245 seconds); current Adapter Gate 38/38, zero skipped tests, zero paid calls. Gate evidence SHA-256: `63d80b2c294dfe5c801bab203b4985e659adf9549ccaa1b4c34b2933822234c4`. Dependency consistency, sensitive-value/private-path scan and diff checks passed. Current and historical manifests were verified, using the explicit source map for the retired candidate. Application migrations remain 001–004; migrations 001–014 and historical tracked evaluation assets have no diff.

## Root cause and repair

The frozen Worker clears its Lease in the terminal transaction, while the control thread still reads final metadata. A heartbeat can observe this cleared Lease before the thread returns and report `lease_lost`. The first candidate's pre-read was insufficient because completion could occur after that read and before delegated renewal. Longer sleeps or treating every stale fence as success would be unsafe.

The supported PV2-05a.7 composition now uses `VerifiedTerminalDynamicWorker` from `backend.planning.dynamic_worker_verified_terminal`. It subclasses the existing Worker, preserving its scheduling, deadlines, CAS refresh, shutdown and execution loop. The frozen Worker v1 is unchanged. The former `TerminalAwareDynamicWorker` entry now delegates to the verified subclass, so existing adapter callers cannot accidentally select the rejected pre-read candidate. That candidate's exact original source is retained under the v2 evidence `source-snapshots` directory; its SHA matches both historical v2/v3 manifests. Historical evidence is unchanged, not re-scored. The v4 historical-source map makes this source transition explicit.

When renewal reports a stale fence, the subclass checks **after** the failed operation. `verified_terminal` reads Execution, latest Checkpoint, active revision and Receipts in one read-only REPEATABLE READ transaction. It checks matching execution/fence/version, terminal lease release, Checkpoint/revision/output hashes, no in-flight work, completed-step coverage, Receipt idempotency tokens, result/source scope, final result equality and current authorization/lifecycle. No verification path writes data or grants authority. Terminal shell clarification has separate zero-Receipt validation.

On a proved same-fence terminal checkpoint it stops renewal and continues the original bounded wait; it does not prematurely return from the controller. On return, timeout or controller exception, the same proof reconciles the result:

| Evidence | Outcome |
|---|---|
| Same-fence verified completion, valid sources and current authorization | completed; canonical checkpoint version and Receipt count |
| Different fencing token | lease_lost; never accepts another Worker's completion |
| Nonterminal checkpoint | retains original safe failure; no manufactured result |
| Missing/corrupt/unreadable evidence | failed / dynamic_completion_unknown; no retry or normal result |
| Revoked/expired authorization | failed / dynamic_authorization_changed |
| Verified blocked/clarification state | matching terminal status, not completed |

Unknown is represented by a distinct safe error code within the existing result schema, avoiding silent changes to frozen contracts. Verification is not protection against a fully compromised database administrator or a replacement for future atomic authorization fencing across external identity stores.

## Tests and preserved evidence

The v3 Gate retains Schema/Hard/Core 100% and semantic fixture threshold 85%, adding eight terminal-verification cases without weakening old requirements. It executes 31 isolated integration cases and seven boundary tests. Deterministic tests force completion during renewal, delay the controller with Events (not sleep), inject post-commit failure, and exercise stale fencing, corruption, revocation, database outage and nonterminal state. Every assertion remains strict. The gate still assesses Mock fixture semantics, not real model intelligence.

Exploratory failures are retained in this record: the original full database run had 293/294 pass; the first candidate trial had 22/23 pass; the first verified-subclass trial had 29/31 pass with two direct-controller two-second-lease errors. The new completion-proof helper uses the existing heartbeat Worker for its long fixture execution, without extending TTL. Two later 31-case checks passed, including after Receipt/source verification was added. These runs are not substituted for the final full regression or Gate evidence.

Reproduce the current version:

```sh
analytics-agent-env/bin/python -m scripts.verify_dynamic_adapter_v4 --output /tmp/dynamic-adapter-v4-new-run.json
analytics-agent-env/bin/python -m unittest discover -s tests -p 'test_*.py' -q
analytics-agent-env/bin/python -m unittest discover -s tests/db -p 'test_*.py' -q
```

No migration, application database change, paid call or new public feature is part of this repair. All features remain default off. Real DeepSeek smoke still requires separate authorization, rate/model checks, budget preflight and frozen live semantic review. Mock PASS is not production readiness.

The first complete post-repair regression ran 348 tests with one failure in the still-unmigrated candidate entry. Its original test was retained with the same assertions; after the compatibility delegation, all 23 tests through that entry passed. v4 reuses the v3 rubric and all 38 cases; the only behavior change is routing the old candidate entry through the verified implementation. Old v2/v3 runners intentionally reject the changed active source; historical reproduction must use the archived original mapped source, never reinterpret an old verdict against new code.

## Learning and value gates

Approve as Investigate infrastructure: prevents a confirmed completed analysis from being misreported as lost and unnecessarily resubmitted, while keeping unknown side effects blocked. No measured end-user time savings are claimed. Key learning: database commit versus thread completion, TOCTOU races, fencing versus leases, consistent snapshot verification, durable result recovery, and failure classification without replay.

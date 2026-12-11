# PV2-05a.6 — Dynamic DeepSeek Planner Mock Integration

Status: local Mock HTTP integration accepted, 2026-12-11. Default disabled. No paid provider calls, public route, application-database migration or PV2-05a.7 work.

## Execution and identity

`DynamicMockController` subclasses the existing bounded controller; `DynamicWorkerRuntime` continues to supervise it without changing its frozen implementation. The DeepSeek transport is the existing `DeepSeekDatasetPlannerTransport`, with an explicitly injected synthetic HTTP opener. There is no network-enabled default opener in the new integration.

Submission creates an Execution, initial Checkpoint and immutable **revision-zero Shell** in one transaction. The shell is not an executable Plan. It stores the question hash, catalog hash, Project, DatasetRevision, normalized content hash and authorization version. It does not store raw questions, dataset rows, credentials or local paths. Scope/HMAC idempotency reuses this identity and rejects changed requests.

Migration 014 additively permits revision zero in the revision and call-ledger tables. Migrations 001–013 are unchanged. The existing revision 1–3 rules and historical records remain intact. The new snapshot/call-record subclasses understand zero; historical contracts remain unchanged.

The initial call reserves interaction 1 in the existing 05a.5 Planner-call Ledger before HTTP. Completed Draft evidence is hashed and committed before compilation. Server compilation adds Dataset binding, checks dependency order and typed reference identity/type/unit, and reuses `DatasetPlanValidator`. Initial Plan insertion and active Checkpoint activation then commit atomically under current Lease, CAS and fencing. A crash between response persistence and activation reuses the verified Draft without recalling the provider.

The existing controller executes Tools through ToolExecutor, persists Receipts/Checkpoints and creates verified scalar observations. Replan uses one ledger identity per active revision: interaction number is **revision number + 1**, never a newly computed budget counter on retry. Completed calls replay by immutable request/Prompt/config hashes; reserved, ambiguous or reconciled-unusable outcomes never resend automatically. The controller refreshes its snapshot after a durable decision because reservation/completion advances Checkpoint CAS. This is the sole additive change to the existing controller; its original Fake path remains tested.

## Bounds and authorization

- Three cumulative interactions, at most two replans, existing step/Tool/time limits; all survive Checkpoints and restart.
- Conservative input reservation: UTF-8 message bytes plus 256 framing units. Output reserve: 800 tokens. Cost reserve: 5,000 microUSD per interaction. These are Mock accounting bounds, not verified live-provider pricing. The synthetic test profile uses the existing ledger setting of 100,000 cumulative input units and 20,000 microUSD total cap.
- Existing Worker heartbeat renews the same owner/fence during initial and replan HTTP. It remains unchanged. Planner lease context is local to each execution thread.
- Current context is checked before calls, after responses, on initial activation, before Tools and before result publication. Models never control Principal, Project, Dataset binding, authorization versions or budget.
- Unknown outcomes retain budget and release the lease for explicit 05a.5 reconciliation. Reconciliation records evidence but does not invent a response or authorize resend.
- Clarification/blocked initial outcomes have no executable Plan or Tool Receipt. Clarification codes remain bounded, structured and centralized.
- A caller must use a trusted server context/catalog and an explicitly enabled adapter. The constructor defaults disabled; no API or environment flag was enabled.

## Current acceptance and reproducibility

Run from the repository root using the project environment:

```sh
analytics-agent-env/bin/python -m unittest discover -s tests -p 'test_*.py' -q
analytics-agent-env/bin/python -m unittest discover -s tests/db -p 'test_*.py' -q
analytics-agent-env/bin/python -m scripts.verify_dynamic_mock --output /tmp/dynamic-mock-new-run.json
```

Database tests create/drop only uniquely named disposable databases. They never apply migration 014 to the application database. The evidence runner refuses overwrite and verifies the frozen implementation/policy/test hashes before running.

- 22-case independent Gate: PASS; Schema/Hard/Core 100%.
- Fixture semantic quality: 100% on applicable task-completion/reference-relevance assertions; provisional threshold remains 85%. Clarity is N/A for structured Mock planning. This is not a measurement of real DeepSeek intelligence or stability.
- Complete isolated PostgreSQL regression: 272/272 passed.
- Complete offline regression: 581/581 passed on the final source tree; dependency consistency and `git diff --check` passed.
- Two-stage example: rank the top region, bind the verified `North` scalar into aggregate, obtain `240.00`, stop. Three Mock requests, two Tool Receipts, two executable revisions. Tools in this new end-to-end harness use deterministic synthetic handlers; historical database-tool integration remains covered by the full database suite.
- Faults exercised: invalid tools/fields/references, injection, invalid JSON/truncation, timeout, crash after send, crash after completed response, replan crash, activation transaction rollback, concurrent submit/claim, old Worker fence, stale CAS, revocation, budget exhaustion, no-progress loops, modified Draft hashes, heartbeat and a separate-process evidence read followed by recovery.

Evidence: `eval/datasets/dynamic-deepseek-mock-v1/acceptance-001.json`. All traces are synthetic. Its SHA-256 is `43664f3b0210dd4eac103013318a6975557f12fd2f3a242ad6de56294910f2bc`.

The first restricted-environment offline attempt failed two existing parser child-process tests. Running in the authorized environment with process/memory inspection permissions passed; no parser assertion or implementation was weakened. A new cross-process recovery test exposed the intended two-second lease expiry when using a direct controller after a subprocess; recovery now uses the existing heartbeat Worker, as the supported long-running execution path requires.

Final review checked all 20 changed/new files against local secret values and private-path/excluded-file patterns with no findings. The frozen manifest and evidence SHA were independently verified. A read-only check found application migrations 001–004 only: migration 014 was not applied there. Historical migrations 001–013 and historical evaluation assets have no diff. Three existing migration-chain tests now explicitly expect additive migration 014 without removing their historical assertions.

## Feature Value Gate and Learning Gate

Learning/infrastructure: **Approve**. Supports interrupted Investigate workflows by preserving request identity, verified intermediate results and cumulative cost reservations. Deterministic acceptance measures zero duplicate initial/replan sends after completed-Draft recovery, zero extra Tool executions after Receipt recovery, one execution for concurrent duplicate submission, and zero Tool executions for invalid initial plans. This does not establish measured user time savings. Public product release: **Hold**.

Learning objectives: distinguish control dependencies from typed data references; reserve budget before an uncertain external effect; distinguish completed-response replay from provider retry; coordinate activation with CAS/fencing; use heartbeat without resetting budgets; separate Mock protocol evidence from live planning quality.

Questions:
1. Why does the first Planner call need a durable Shell before a Plan exists?
2. Why must a replan's ledger key remain stable after a crash?
3. What evidence permits Draft replay, and what prohibits resend?
4. Why are Lease, fencing and checkpoint CAS all necessary?
5. How can a Tool result be valid yet unsuitable for a referenced filter?
6. Which transaction prevents a revision from becoming partly active?
7. Why does a successful Mock HTTP Gate not prove real model task completion?

## Remaining limits and PV2-05a.7 preparation

No real DeepSeek call, live price/token calibration, customer-data handling or model stability was validated. Provider-side exactly-once is not promised. Unknown outcomes require explicit coordination and may require a new user request; there is no reconciliation UI. Dynamic tools remain the existing rank/aggregate subset, scalar observations are capped at 20 and other tools require a later versioned expansion. Model quality, multi-host operation and long-term storage/monitoring remain Hold.

PV2-05a.7 should first pre-register a small live test plan with immutable Prompt/Schema/Suite/config hashes, current official rates, conservative request bounds, budget cap, zero retries and stop conditions. It requires separate authorization for paid calls. It was not started here.

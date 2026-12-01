# PV2-05a.3 — Durable Dynamic Planning Persistence and Recovery

Status: local implementation and isolated PostgreSQL acceptance; default-off; no public API or model call; uncommitted pending review.

## What is implemented

PV2-05a.3 replaces PV2-05a.2's process-local state adapter with `PostgresDynamicStateStore` while keeping the Fake Planner and bounded controller. It reuses the existing Durable Runtime's `agent_runtime.executions`, `checkpoints` and `step_receipts` rather than creating a second execution/Receipt system. Migration 012 adds:

- a monotonic `lease_fencing_token` to existing executions;
- immutable `dynamic_plan_revisions`, with revision SHA, parent SHA and JSON contract;
- immutable, hash-bound `dynamic_observations` per Plan revision.

The migration is applied only to a randomly named disposable test database. It has not been applied to the current application database.

Each durable transition locks the Execution, verifies the current Lease owner, unexpired lease, fencing token, checkpoint/state version and active Plan revision, then writes the new Checkpoint and related Receipt/revision in one transaction. Terminal states clear the Lease. Acquisition itself creates a durable `running` Checkpoint so another process sees the authoritative status and fencing token.

## Recovery and consistency behavior

- A fresh Python process can reconstruct the active Plan, completed step, cumulative budget and status from PostgreSQL after the controller is interrupted.
- After lease expiry, a new Worker increments the fencing token and resumes from a succeeded Receipt. The completed ranking Tool is not executed twice.
- The old Worker is rejected before the stale checkpoint check, producing an explicit stale-fence failure.
- A `started` Receipt with unknown outcome is never automatically retried. Recovery blocks the execution with `dynamic_outcome_ambiguous`; external side effects would require a separate reconciliation decision.
- Scoped idempotency keys are HMACed. An advisory transaction lock plus the existing unique constraint prevents concurrent duplicate executions; same key/different request fails closed.
- Plan revisions and observations are append-only and content-hashed. Observation rewrites with different content fail.
- Revocation or authorization-version/lifecycle change creates a terminal blocked Checkpoint and no normal output.
- Planner, replan, revision, step, Tool-attempt, Tool-execution and elapsed counters remain in Checkpoint state and cannot reset after store/process recreation.

## Independent evaluation gate

`eval/datasets/dynamic-planning-persistence-v1/` freezes a nine-case suite, policy, migration hash and evaluator hash. It does not alter PV2-05a.2 or earlier evidence. Gate requirements remain Hard Invariants 100%, Core Completion 100%, and provisional semantic quality at least 85%; paid provider calls are forbidden.

The acceptance covers migration reuse and privileges, complete durable flow, fresh-process checkpoint read, recovery without replay, CAS/fencing, concurrent idempotency, revocation, cumulative budgets and ambiguous outcome handling.

## Feature Value and Learning Gates

Feature Value Gate: **Approve as required infrastructure; Hold for product release.** This removes manual restart/reconstruction work during a multi-step investigation and prevents duplicate deterministic calculations after recoverable crashes. Engineering proxies are zero duplicate Tool executions in the injected recovery case, one Execution under concurrent duplicate submission, and zero normal outputs after revocation. Real user time savings are not yet measured.

AI Agent Engineering learning outcomes:

1. Why durable orchestration needs both Checkpoints and Receipts.
2. Why Lease ownership alone is insufficient without a monotonic fencing token.
3. How checkpoint CAS and fencing protect different races.
4. Why Plan revisions and Observations are append-only evidence.
5. How transaction boundaries coordinate Receipt completion and Checkpoint advancement.
6. Why a started Receipt after crash is ambiguous rather than safely retryable.
7. Why idempotent submission does not prove exactly-once external effects.
8. How cumulative budgets survive replan, lease takeover and process restart.

## Remaining risks

- This is single-PostgreSQL local acceptance, not multi-region or production operations validation.
- There is no background heartbeat scheduler in this adapter; expiry/takeover is exercised with controlled clocks.
- Database outage during an open Tool call still yields an ambiguous outcome and requires reconciliation; automatic retry is intentionally forbidden.
- Dynamic Plans remain same-Execution/Project/DatasetRevision and scalar-only.
- No live Planner, customer upload, public API, UI wiring, monitoring, backup/restore drill or production migration rollout is included.
- Migration 012 adds a fencing column used by the dynamic adapter; existing fixed-plan Runtime behavior remains compatible but does not adopt that token in this stage.

Recommended next step after review: PV2-05a.4 should add a default-off Worker integration/heartbeat and explicit reconciliation workflow for the PostgreSQL dynamic adapter before any live Planner preflight.

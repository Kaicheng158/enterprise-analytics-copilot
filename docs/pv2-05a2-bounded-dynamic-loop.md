# PV2-05a.2 — Fake Planner Bounded Dynamic Loop

Status: local offline implementation; default unavailable to products; no provider call, route, migration or production feature flag.

## Scope and architecture

PV2-05a.2 composes the existing `ToolRegistry`/`ToolExecutor`, immutable `PersistentStepReceipt`, PV2-05a.1 `typed-result-ref-v1`, Dataset revision binding and server authorization context into a bounded `Plan → Execute → Observe → Replan/Stop` learning loop. It does not replace the existing PostgreSQL Durable Runtime. The new `InMemoryDynamicStateStore` is an isolated, thread-safe offline model of the CAS, fencing, idempotency and cumulative-budget rules that a later PostgreSQL adapter must implement.

The deterministic demonstration performs two stages:

1. revision 1 runs the allowlisted ranking Tool and stores its validated output in a succeeded Receipt;
2. the server builds a same-Execution/Project/DatasetRevision typed reference to the top `region` value;
3. the Fake Planner proposes revision 2 with the reference and the only allowlisted target `filters[0].values[0]`;
4. the resolver re-verifies Receipt hash, source manifest, type, unit, scope, current authorization and ready lifecycle before materializing the value;
5. the allowlisted aggregate Tool computes revenue for that verified region; the final output is published only after the current revision, lease and authorization checks pass.

The Planner never controls principal, Project, Dataset revision, normalized content SHA, authorization version, SQL, Python, network access, storage path or Tool grants. `depends_on` remains control flow; only `typed-result-ref-v1` transports one scalar.

## Bounded state rules

- Plan revisions are frozen and append-only. Activation compares current checkpoint version, active revision SHA, lease owner/fence, immutable resource identity and exact parent SHA in one serialized state transition.
- Old workers and inactive Plan revisions cannot write or publish.
- Repeated step signatures are rejected as no-progress loops; prior step identities cannot be reused.
- Planner interactions, replans, revisions, accepted steps, Tool attempts/executions and elapsed time are cumulative and monotonic across replan, crash and takeover. V1 maxima are 3/2/3/10/8/8/60 seconds respectively.
- Same scoped idempotency key and request returns the existing Execution without a second Planner call; a different request conflicts.
- Revocation, authorization-version change or a non-ready Dataset revision blocks normal publication.
- A succeeded Receipt survives the synthetic crash; the takeover worker advances from it without repeating the Tool.
- Completed, blocked and clarification executions are terminal and cannot be leased again.

This stage does not claim exactly-once external effects. Its Tools are deterministic, read-only analysis operations. Unknown outcomes for side-effecting Tools require reconciliation and remain outside this contract.

## Frozen evaluation gate

Assets live in `eval/datasets/dynamic-planning-v1/`. `freeze-v1.json` records SHA-256 for the 12-case suite, policy, contract and evaluator before acceptance execution. Gate requirements are fixed at:

- schema and all applicable hard invariants: 100%;
- core task completion: 100%;
- normalized semantic quality: at least 85% (provisional engineering threshold);
- provider calls: forbidden.

The cases cover two-stage analysis, typed materialization, immutable CAS revision activation, stale fencing, cumulative recovery budgets, durable Receipt recovery, submission idempotency, revocation, concurrency, no-progress/limit termination, allowlisted schema and terminal non-reentry. Historical evaluation assets are not modified.

## Feature Value Gate

Decision: **Approve as AI Agent Engineering foundation; Hold for product release.** The supported Investigate workflow removes one manual copy-and-paste cycle: identify the highest-ranked group and apply that verified group value to a follow-up calculation. The engineering proxy is one successful two-stage run with zero manual scalar transfer and zero duplicate Tool execution after crash recovery. This is not yet user-time evidence; a future product study must compare manual interaction count, clarification count, error rate and completion time.

Costs are additional orchestration contracts, state transitions, evaluation maintenance and eventual PostgreSQL integration. The scalar-only/same-revision boundary intentionally excludes cross-file joins, row-set transfer, side effects and arbitrary expressions.

## AI Agent Learning Gate

Learning targets:

- control flow versus typed data flow;
- observation as verified state, not raw model text;
- immutable Plan revision and CAS activation;
- Lease fencing and stale-worker rejection;
- cumulative budgets that survive replan and recovery;
- idempotency versus exactly-once execution;
- termination, loop/no-progress detection and fail-closed authorization;
- provider-independent evaluation gates.

Understanding checks:

1. Why is `depends_on` insufficient to carry the top region into a later filter?
2. Which Receipt, source, type, unit and authorization checks occur before materialization?
3. Why must a Plan revision be appended and CAS-activated instead of edited in place?
4. How does a fencing token prevent a recovered old worker from publishing?
5. Which counters must remain cumulative after a replan or crash, and why?
6. Why does idempotent submission not prove exactly-once external effects?
7. When should the loop block, clarify, replan or complete?
8. What must move into PostgreSQL before this can be considered durable production behavior?

## Remaining risks and next boundary

- The dynamic state adapter is process-local and intentionally not crash-durable; PostgreSQL integration is not implemented.
- No lease expiry/heartbeat is added here; the test takeover is explicit.
- Token and cost counters exist in the cumulative contract but remain zero because the Fake Planner makes no model call.
- Only a text scalar feeding one equality filter is wired end-to-end. Other scalar kinds and targets require independently versioned contracts.
- Result synthesis, UI/API exposure, live Planner evaluation and external side effects are excluded.

Recommended next step after review: design a separate PV2-05a.3 PostgreSQL persistence adapter for Plan revisions, references and cumulative budgets using existing Checkpoint/Lease patterns. Do not add a live model until durable recovery and evaluation preflight pass.

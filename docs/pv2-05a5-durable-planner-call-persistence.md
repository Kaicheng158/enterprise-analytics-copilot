# PV2-05a.5 — Durable Planner-call persistence and reconciliation

Status: local acceptance complete; default disabled; Mock transport only.

## Boundary

The Planner-call ledger reuses the existing `agent_runtime` execution, checkpoint, lease and fencing records. It does not call a model, expose an HTTP route, or replace the durable dynamic-planning runtime. Migration `013_dynamic_planner_calls.sql` is validated only on disposable PostgreSQL databases.

Each `(execution_id, plan revision, interaction number)` has one immutable request identity: request, Prompt and model-configuration hashes plus a conservative token/output/cost reservation. The reservation and cumulative checkpoint update commit in one PostgreSQL transaction before a caller may invoke transport.

## State and failure semantics

- `reserved`: budget is charged; no usable response exists. A crash here does not authorize automatic retry.
- `completed`: the response hash, canonical structured-draft hash, finish reason, usage and actual cost were durably committed. Only this state can yield a draft.
- `failed`: the provider produced a known terminal failure. It remains terminal and budget is not refunded.
- `ambiguous`: the request may have reached the provider but the outcome is unknown. Automatic retry is forbidden.
- `reconciled_failed` / `reconciled_unusable`: a service or human actor supplied hashed evidence. Reconciliation never invents a response.

Exact repeated operations are idempotent. A changed request, completion or reconciliation under the same identity is a conflict. Current authorization, checkpoint CAS, active Plan Revision, lease owner and fencing token are checked at protected state transitions. The original conservative reservation stays cumulative across process restart, crash and replan.

## Security and privacy

Only hashes and bounded, validated structured drafts are persisted. Raw prompts, credentials, headers, private file paths and provider secrets are not stored. Errors use bounded safe codes. Tables revoke `PUBLIC` privileges. Feature configuration defaults off and there is no provider transport or public route in this stage.

## Frozen Gate

`eval/datasets/dynamic-planner-calls-v1` pre-registers nine scenarios. Schema, identity, reservation-before-send, transaction atomicity, CAS/fencing, evidence integrity, no retry of ambiguous outcomes and authorization are hard invariants requiring 100%. Core completion requires 100%; provisional semantic quality requires at least 85%.

Local evidence: the isolated database/offline ledger tests and four Gate tests pass with zero provider calls. The final integrated regression additionally covers Heartbeat/Checkpoint races and takeover reconciliation without changing this frozen Gate.

## Learning Gate

1. Why must cost be reserved before transport rather than after the response?
2. How is idempotency different from blindly retrying an ambiguous provider call?
3. Why are checkpoint CAS and lease fencing both necessary?
4. What evidence makes a persisted Planner draft usable?
5. Why is a known failure different from an unknown outcome?
6. Why must a replan retain all earlier token and cost reservations?
7. Which reconciliation outcomes are safe without a provider idempotency API?
8. Why does the first pre-execution Planner call still require a future execution-shell integration?

## Remaining risks

- The existing controller creates an execution after its initial Fake Planner call. A future integration must create a bounded execution shell so the first real call can be reserved first.
- The ledger guarantees durable local accounting, not provider-side exactly-once execution.
- Multi-host operational monitoring, reconciliation UI, KMS-backed evidence protection and real-provider stability are not validated.

# PV2-05a.4/05a.5 Parallel Interface Freeze

Status: shared interface and ownership freeze before parallel implementation. Historical PV2-05a.1–05a.3 contracts/evidence remain immutable.

## Shared invariants

- Both increments reuse `DynamicLeaseV1`, `DynamicExecutionSnapshotV1`, immutable Plan revisions, existing Checkpoints/Receipts and migration 012.
- Neither increment changes the PV2-05a.1 Typed Result Reference, PV2-05a.2 Gate, PV2-05a.3 Gate or historical evidence.
- Both remain default-off, local-only, Fake/Mock-only and expose no HTTP route.
- Every database mutation requires current execution identity, checkpoint CAS, Lease owner, unexpired Lease and fencing token.
- Planner/Tool/time/token/cost counters are cumulative across process restart and cannot be reset by replan, heartbeat, takeover or reconciliation.

## A ownership — Worker Heartbeat & Lease Integration

A owns:

- `backend/planning/dynamic_worker_runtime.py` and its tests/docs/evaluation assets;
- the `renew_lease` implementation in `dynamic_postgres_store.py`;
- heartbeat/long-operation integration and safe stop after Lease loss.

Frozen store method:

```text
renew_lease(
  lease: DynamicLeaseV1,
  *,
  expected_checkpoint_version: int,
) -> DynamicLeaseV1
```

Renewal does not change checkpoint version or fencing token. It updates only the expiry of the same current owner/fence while the expected checkpoint remains current. Failure is content-free and authorizes no subsequent write.

A does not add a migration and does not edit planner-call tables/contracts.

## B ownership — Durable Planner-call Persistence & Reconciliation

B owns:

- migration 013;
- `backend/planning/dynamic_planner_calls.py` and its tests/docs/evaluation assets;
- planner-call reservation, completion, ambiguous/failure reconciliation, usage/cost settlement and idempotent replay.

Frozen logical operations:

```text
reserve_call(execution_id, revision_number, interaction_number,
             request_sha256, prompt_sha256, model_config_sha256,
             reserved_input_tokens, reserved_output_tokens,
             reserved_cost_microusd, lease, expected_checkpoint_version)
complete_call(call_id, response_sha256, draft_json, finish_reason,
              input_tokens, output_tokens, actual_cost_microusd,
              lease, expected_checkpoint_version)
mark_call_ambiguous(call_id, safe_error_code, lease, expected_checkpoint_version)
reconcile_call(call_id, decision, evidence_sha256, actor_id,
               lease, expected_checkpoint_version)
```

Only a completed, integrity-checked call may feed Plan compilation. `reserved` or `ambiguous` calls cannot be retried automatically. Budget is reserved before external invocation and settled monotonically; crashes cannot return consumed allowance.

B does not modify `dynamic_postgres_store.py`, heartbeat code or Worker scheduling.

## Integration order

1. Merge A and rerun its focused tests.
2. Merge B; migration 013 follows 012 and is applied only to disposable databases.
3. Add no cross-branch behavior during merge. Run combined concurrency/restart tests using A's heartbeat and B's call ledger.
4. Run complete offline/database history regression and both independent Gates.

Any required change to the frozen signatures or ownership above stops integration and requires an explicit new version; it must not be silently reconciled during merge.

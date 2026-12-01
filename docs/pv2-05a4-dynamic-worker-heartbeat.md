# PV2-05a.4 — Worker Heartbeat & Lease Integration

Status: local/default-off implementation and frozen synthetic Gate. This is
not a production Worker release and exposes no HTTP route.

## Learning and product value

This increment demonstrates the difference between long-running work and the
authority to publish its result. A Tool or Fake Planner may still be running
after a Worker loses its Lease; only the current Lease owner/fencing token may
write a Checkpoint, Receipt or final result. This reduces manual recovery from
abandoned local analysis jobs and supports Investigate/Decide workflows, but
does not yet provide production availability evidence.

## Runtime boundary

- `DynamicWorkerRuntime` is disabled unless explicitly constructed with
  `enabled=true` (or the local environment flag is enabled).
- It reuses `BoundedDynamicPlanningController`; it does not copy planning,
  authorization, Tool execution, Receipt or recovery logic.
- The runtime acquires the Lease before starting the controller. The
  controller's same-owner acquisition is idempotent.
- While either a deterministic Tool or Fake Planner call is running, a daemon
  supervisor renews the current owner/fence at a bounded interval.
- A heartbeat only extends `lease_expires_at`. It never creates a Checkpoint,
  advances CAS, changes fencing, or resets cumulative budget.
- One CAS conflict may be reconciled by re-reading the current Checkpoint and
  retrying the heartbeat once. Tool/Planner work is never retried by this path.
- Lease loss, heartbeat/database failure, timeout, or graceful stop removes or
  abandons authority. Subsequent stale writes are rejected. If a started Tool
  outcome is unknown, recovery blocks as `dynamic_outcome_ambiguous` rather
  than replaying it.

## Safety and shutdown semantics

Graceful termination releases the Lease before returning. A thread already in
an external operation cannot be forcibly killed safely; its later database
write is fenced. An abrupt process kill cannot run cleanup, so another Worker
must wait for expiry and then acquire a higher fencing token. This is
at-most-once publication, not a claim of exactly-once external side effects.

No migration is added. Migration 012 and all historical evaluation assets are
unchanged. Real Planner provider integration, production scheduling,
multi-host monitoring, distributed cancellation and external side-effect
reconciliation remain future work.

## Frozen Gate

The independent `dynamic-worker-runtime-v1` suite contains eight cases for
long Tool/Planner calls, heartbeat failure, CAS refresh, expired takeover,
graceful stop, concurrent live Lease protection and historical compatibility.
Every hard invariant and core case must pass; normalized semantic quality must
be at least 85%. The Gate authorizes no paid execution.

## Learning Gate

1. Why must a heartbeat not advance the execution Checkpoint version?
2. How does a fencing token differ from a Lease expiry timestamp?
3. Why is one CAS refresh safe while retrying a Tool after an unknown outcome
   is unsafe?
4. What prevents an old Worker from publishing after takeover?
5. Why does graceful stop release authority before waiting for an operation?
6. What evidence would be required before claiming exactly-once behavior for
   an external side-effecting Tool?

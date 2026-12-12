# PV2-05a.7 final review — submission blocked

2026-12-11. No commit/push; no paid API request. This review supersedes any interpretation that the Adapter Mock Gate alone constitutes full acceptance.

## Actual results

- Full offline: 588 tests PASS.
- Full isolated PostgreSQL: 294 tests, one FAIL in the unchanged historical `test_long_planner_operation_is_heartbeated`.
- Failure result: `outcome=lease_lost`, `heartbeat_count=8`, `checkpoint_version=9`, `receipt_count=2`, `safe_error_code=dynamic_stale_fence`; expected completed.
- Independent Adapter v1 Gate: 29/29 PASS; evidence preserved.
- Twenty diagnostic repeats with unchanged assertions passed, but all observed stale-fence at a completed checkpoint, version 9, fence 1. These repeats explain the race; they do not erase the full-suite failure.
- Additive terminal-aware Worker candidate: its 23-test trial had one FAIL because the event proving a post-commit heartbeat was not observed. Subsequent v2 Gate 30/30 PASS is retained, **not** accepted as proof the candidate is reliable.
- Dependency check, diff whitespace, local-secret/private-path scans passed before the candidate investigation. Application migrations remain 001–004; no new migration was made.

## Root cause and remaining work

The frozen Worker v1 treats a terminal checkpoint with a cleared lease as stale fencing. It permits a short controller-thread handoff wait, but the controller still performs post-commit database reads. If those reads exceed the handoff interval, a successful database commit can be reported as lease loss.

The additive candidate checks terminal ownership before delegating to the historical heartbeat implementation. This is insufficient: completion can occur between that check and the delegated read. It must not be adopted as the supported Worker until this check/use race is closed and deterministic tests pass. It remains uncommitted and default off; existing application wiring was not changed.

A safe next repair should reconcile terminal state **after** the delegated stale-fence result, require the same execution/fencing token, never renew a terminal lease or assume another worker's completion is this worker's success, and still wait for the owning controller result within the original operation deadline. Include deterministic barriers that force completion between both reads, plus old-fence, timeout, revocation and controller-error negative cases. Merely lengthening waits, skipping the old test, accepting `lease_lost` as success, or rerunning until green is not acceptable.

Historical Runtime/Prompt/evaluation/migrations remain untouched. Any updated candidate evaluation must preserve both v1/v2 evidence and explicitly version the repair. Real smoke is blocked pending this reliability issue, a frozen live semantic reviewer, current rate checks and separate user authorization.

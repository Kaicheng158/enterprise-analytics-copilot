"""Default-off heartbeat runtime for durable bounded dynamic planning.

The existing controller remains the only Plan/Tool/Receipt implementation.
This wrapper runs it under a renewable PostgreSQL lease and fences publication
after heartbeat loss or graceful shutdown.  It adds no route, provider call or
production enablement.
"""

from __future__ import annotations

import os
from threading import Event, Thread
from time import monotonic
from typing import Callable, Literal
from uuid import UUID

from pydantic import Field

from backend.product_facade.models import ProductContract

from .dynamic_controller import BoundedDynamicPlanningController
from .dynamic_models import DynamicLeaseV1, DynamicLoopResultV1
from .dynamic_postgres_store import PostgresDynamicStateStore
from .dynamic_state import DynamicStateError
from .dynamic_completion_verification import verified_terminal


class DynamicWorkerSettingsV1(ProductContract):
    settings_version: Literal["dynamic-worker-settings-v1"] = (
        "dynamic-worker-settings-v1"
    )
    enabled: bool = False
    heartbeat_interval_ms: int = Field(default=250, ge=25, le=60_000)
    operation_timeout_ms: int = Field(default=60_000, ge=100, le=300_000)
    shutdown_wait_ms: int = Field(default=250, ge=0, le=5_000)


class DynamicWorkerRunResultV1(ProductContract):
    result_version: Literal["dynamic-worker-run-result-v1"] = (
        "dynamic-worker-run-result-v1"
    )
    execution_id: UUID
    outcome: Literal[
        "completed",
        "blocked",
        "needs_clarification",
        "lease_lost",
        "graceful_stop",
        "timed_out",
        "lease_unavailable",
        "failed",
    ]
    heartbeat_count: int = Field(ge=0)
    checkpoint_version: int = Field(ge=0)
    receipt_count: int = Field(ge=0, le=8)
    safe_error_code: str | None = Field(
        default=None, pattern=r"^[a-z][a-z0-9_]{2,99}$"
    )


def load_dynamic_worker_settings() -> DynamicWorkerSettingsV1:
    raw = os.getenv("DYNAMIC_WORKER_RUNTIME_ENABLED", "false").strip().lower()
    enabled_values = {"true": True, "1": True, "false": False, "0": False}
    if raw not in enabled_values:
        raise ValueError("invalid DYNAMIC_WORKER_RUNTIME_ENABLED value")
    return DynamicWorkerSettingsV1(enabled=enabled_values[raw])


class DynamicWorkerRuntime:
    """Run one complete bounded loop while maintaining its database lease."""

    def __init__(
        self,
        *,
        controller: BoundedDynamicPlanningController,
        store: PostgresDynamicStateStore,
        settings: DynamicWorkerSettingsV1 | None = None,
        monotonic_clock: Callable[[], float] = monotonic,
    ):
        self.settings = settings or load_dynamic_worker_settings()
        if not self.settings.enabled:
            raise ValueError("dynamic_worker_runtime_disabled")
        if self.settings.heartbeat_interval_ms >= store.lease_ttl_seconds * 1_000:
            raise ValueError("heartbeat interval must be shorter than lease TTL")
        self.controller = controller
        self.store = store
        self._monotonic = monotonic_clock

    def run(
        self,
        execution_id: UUID,
        *,
        question: str,
        worker_id: str,
        stop_event: Event | None = None,
        force_takeover: bool = False,
    ) -> DynamicWorkerRunResultV1:
        stop = stop_event or Event()
        done = Event()
        holder: dict[str, object] = {}

        try:
            lease = self.store.acquire_lease(
                execution_id,
                worker_id=worker_id,
                force_takeover=force_takeover,
            )
        except DynamicStateError as error:
            return self._safe_result(
                execution_id,
                outcome=(
                    "lease_unavailable"
                    if error.code == "dynamic_lease_unavailable"
                    else "failed"
                ),
                heartbeat_count=0,
                safe_error_code=error.code,
            )
        if stop.is_set():
            self._safe_release(lease)
            return self._safe_result(
                execution_id,
                outcome="graceful_stop",
                heartbeat_count=0,
                safe_error_code="dynamic_worker_stopped",
            )

        def invoke() -> None:
            try:
                holder["result"] = self.controller.run(
                    execution_id,
                    question=question,
                    worker_id=worker_id,
                    force_takeover=force_takeover,
                )
            except BaseException as error:  # never log provider/tool text here
                holder["error"] = error
            finally:
                done.set()

        Thread(
            target=invoke,
            name=f"dynamic-worker-{execution_id.hex[:12]}",
            daemon=True,
        ).start()

        heartbeat_count = 0
        started = self._monotonic()
        deadline = started + self.settings.operation_timeout_ms / 1_000
        interval = self.settings.heartbeat_interval_ms / 1_000

        while not done.is_set():
            if stop.is_set():
                self._safe_release(lease)
                done.wait(self.settings.shutdown_wait_ms / 1_000)
                return self._safe_result(
                    execution_id,
                    outcome="graceful_stop",
                    heartbeat_count=heartbeat_count,
                    safe_error_code="dynamic_worker_stopped",
                )
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                self._safe_release(lease)
                done.wait(self.settings.shutdown_wait_ms / 1_000)
                return self._safe_result(
                    execution_id,
                    outcome="timed_out",
                    heartbeat_count=heartbeat_count,
                    safe_error_code="dynamic_worker_timeout",
                )
            if done.wait(min(interval, remaining)):
                break
            try:
                lease, renewed = self._heartbeat_with_one_cas_refresh(lease)
                heartbeat_count += int(renewed)
            except DynamicStateError as error:
                # A committed terminal clears ownership before the controller
                # returns. Only a proof for this fence permits waiting for done.
                if error.code in {"dynamic_stale_fence", "dynamic_execution_terminal"}:
                    try:
                        if self._terminal_proof(lease, question) is not None:
                            continue
                    except DynamicStateError as proof_error:
                        return self._proof_failure(lease, heartbeat_count, proof_error.code)
                    except Exception:
                        return self._proof_failure(lease, heartbeat_count)
                self._safe_release(lease)
                done.wait(self.settings.shutdown_wait_ms / 1_000)
                return self._safe_result(
                    execution_id,
                    outcome="lease_lost",
                    heartbeat_count=heartbeat_count,
                    safe_error_code=error.code,
                )
            except Exception:
                # Database/driver failures revoke this worker's authority.  The
                # lease can only become reusable by expiry/takeover.
                self._safe_release(lease)
                done.wait(self.settings.shutdown_wait_ms / 1_000)
                return self._safe_result(
                    execution_id,
                    outcome="lease_lost",
                    heartbeat_count=heartbeat_count,
                    safe_error_code="dynamic_heartbeat_failed",
                )

        result = holder.get("result")
        if isinstance(result, DynamicLoopResultV1):
            # Also cover a fast controller that finishes before heartbeat one.
            try:
                proof = self._terminal_proof(lease, question)
                if proof is None or proof != (result.execution, result.receipt_count):
                    return self._proof_failure(lease, heartbeat_count)
            except DynamicStateError as error:
                return self._proof_failure(lease, heartbeat_count, error.code)
            except Exception:
                return self._proof_failure(lease, heartbeat_count)
        return self._from_controller(execution_id, holder, heartbeat_count)

    def _terminal_proof(self, lease, question):
        if isinstance(self.controller, BoundedDynamicPlanningController):
            return verified_terminal(self.store, lease, self.controller.authorization_context)
        return self.controller.discovery_terminal(lease, question)

    def _proof_failure(self, lease, count, code="dynamic_completion_unknown"):
        return self._safe_result(
            lease.execution_id,
            outcome="lease_lost" if code == "dynamic_stale_fence" else "failed",
            heartbeat_count=count,
            safe_error_code=code,
        )

    def _heartbeat_with_one_cas_refresh(
        self, lease: DynamicLeaseV1
    ) -> tuple[DynamicLeaseV1, bool]:
        snapshot = self.store.snapshot(lease.execution_id)
        self._assert_snapshot_lease(snapshot, lease)
        try:
            return (
                self.store.renew_lease(
                    lease, expected_checkpoint_version=snapshot.checkpoint_version
                ),
                True,
            )
        except DynamicStateError as error:
            if error.code != "dynamic_checkpoint_conflict":
                raise
        # The controller can commit a Checkpoint between the read and heartbeat.
        # Refresh once; this is CAS reconciliation, not an operation retry.
        refreshed = self.store.snapshot(lease.execution_id)
        self._assert_snapshot_lease(refreshed, lease)
        try:
            return (
                self.store.renew_lease(
                    lease, expected_checkpoint_version=refreshed.checkpoint_version
                ),
                True,
            )
        except DynamicStateError as error:
            if error.code != "dynamic_checkpoint_conflict":
                raise
        # A second CAS move can only be accepted as controller progress when
        # the same owner/fence is still current.  Skip this heartbeat; do not
        # reinterpret the conflict as permission to write or retry Tool work.
        latest = self.store.snapshot(lease.execution_id)
        self._assert_snapshot_lease(latest, lease)
        return lease, False

    @staticmethod
    def _assert_snapshot_lease(snapshot, lease: DynamicLeaseV1) -> None:
        if (
            snapshot.status in {"completed", "blocked", "needs_clarification"}
            or snapshot.lease_owner != lease.worker_id
            or snapshot.fencing_token != lease.fencing_token
        ):
            raise DynamicStateError("dynamic_stale_fence")

    def _safe_release(self, lease: DynamicLeaseV1) -> None:
        try:
            self.store.release_lease(lease)
        except Exception:
            pass

    def _from_controller(
        self,
        execution_id: UUID,
        holder: dict[str, object],
        heartbeat_count: int,
    ) -> DynamicWorkerRunResultV1:
        result = holder.get("result")
        if isinstance(result, DynamicLoopResultV1):
            return DynamicWorkerRunResultV1(
                execution_id=execution_id,
                outcome={
                    "completed": "completed",
                    "blocked": "blocked",
                    "needs_clarification": "needs_clarification",
                }[result.execution.status],
                heartbeat_count=heartbeat_count,
                checkpoint_version=result.execution.checkpoint_version,
                receipt_count=result.receipt_count,
                safe_error_code=(
                    result.execution.stop_reason
                    if result.execution.status != "completed"
                    else None
                ),
            )
        error = holder.get("error")
        if isinstance(error, DynamicStateError):
            code = error.code
            outcome = (
                "lease_unavailable"
                if code == "dynamic_lease_unavailable"
                else "lease_lost"
                if code in {"dynamic_stale_fence", "dynamic_checkpoint_conflict"}
                else "failed"
            )
        else:
            code = "dynamic_worker_operation_failed"
            outcome = "failed"
        return self._safe_result(
            execution_id,
            outcome=outcome,
            heartbeat_count=heartbeat_count,
            safe_error_code=code,
        )

    def _safe_result(
        self,
        execution_id: UUID,
        *,
        outcome: Literal[
            "completed",
            "blocked",
            "needs_clarification",
            "lease_lost",
            "graceful_stop",
            "timed_out",
            "lease_unavailable",
            "failed",
        ],
        heartbeat_count: int,
        safe_error_code: str | None,
    ) -> DynamicWorkerRunResultV1:
        try:
            snapshot = self.store.snapshot(execution_id)
            checkpoint_version = snapshot.checkpoint_version
            receipt_count = len(self.store.list_receipts(execution_id))
        except Exception:
            checkpoint_version = 0
            receipt_count = 0
        return DynamicWorkerRunResultV1(
            execution_id=execution_id,
            outcome=outcome,
            heartbeat_count=heartbeat_count,
            checkpoint_version=checkpoint_version,
            receipt_count=receipt_count,
            safe_error_code=safe_error_code,
        )


__all__ = [
    "DynamicWorkerRunResultV1",
    "DynamicWorkerRuntime",
    "DynamicWorkerSettingsV1",
    "load_dynamic_worker_settings",
]

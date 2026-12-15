"""Read-only, single-snapshot proof of terminal completion for one fencing token."""
import json
from hashlib import sha256
from psycopg import sql

from .checkpoint_store import canonical_json_sha256 as digest
from .dynamic_models import DynamicPlanRevisionV1
from .dynamic_state import DynamicStateError, dynamic_plan_revision_sha256
from .dynamic_controller import BoundedDynamicPlanningController


def verified_terminal(store, lease, authorization_context):
    """None means nonterminal; inconsistent/unknown evidence never means success."""
    with store.connection_factory() as connection:
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        snapshot = terminal_checkpoint(connection, store, lease)
        if snapshot is None:
            return None
        revisions = connection.execute(sql.SQL(
            'SELECT revision_json,revision_sha256 FROM {} WHERE execution_id=%s ORDER BY revision_number'
        ).format(store._table('dynamic_plan_revisions')), (lease.execution_id,)).fetchall()
        active = next((r for r in revisions if r[1] == snapshot.active_revision_sha256), None)
        if active is None:
            raise DynamicStateError('dynamic_completion_unknown')
        # A revision-zero clarification has no executable plan and no normal result.
        if snapshot.active_revision_number == 0:
            context = authorization_context(lease.execution_id)
            shell = active[0]
            if (digest(shell) != active[1] or snapshot.status == 'completed'
                    or snapshot.final_output is not None or snapshot.completed_step_ids):
                raise DynamicStateError('dynamic_completion_unknown')
            if (not context.authorized or context.revision_state != 'ready'
                    or context.execution_id != lease.execution_id
                    or str(context.project_id) != shell['project_id']
                    or context.binding.model_dump(mode='json') != shell['binding']
                    or context.normalized_sha256 != shell['normalized_sha256']
                    or context.authorization_version != shell['authorization_version']):
                raise DynamicStateError('dynamic_authorization_changed')
            if connection.execute(sql.SQL('SELECT 1 FROM {} WHERE execution_id=%s LIMIT 1').format(
                    store._table('step_receipts')), (lease.execution_id,)).fetchone():
                raise DynamicStateError('dynamic_completion_unknown')
            return snapshot, 0
        plan = DynamicPlanRevisionV1.model_validate_json(json.dumps(active[0]))
        if dynamic_plan_revision_sha256(plan) != active[1] or plan.revision_number != snapshot.active_revision_number:
            raise DynamicStateError('dynamic_completion_unknown')
        context = authorization_context(lease.execution_id)
        if (not context.authorized or context.revision_state != 'ready'
                or context.execution_id != plan.execution_id or context.project_id != plan.project_id
                or context.binding != plan.binding or context.normalized_sha256 != plan.normalized_sha256
                or context.authorization_version != plan.authorization_version):
            raise DynamicStateError('dynamic_authorization_changed')
        receipts = connection.execute(sql.SQL(
            'SELECT step_id,status,output_json,output_sha256,idempotency_token FROM {} WHERE execution_id=%s'
        ).format(store._table('step_receipts')), (lease.execution_id,)).fetchall()
        by_id = {r[0]: r for r in receipts}
        for step_id in snapshot.completed_step_ids:
            r = by_id.get(step_id)
            if (r is None or r[1] != 'succeeded' or digest(r[2]) != r[3]
                    or r[4] != sha256(f'{lease.execution_id}:{step_id}'.encode()).hexdigest()):
                raise DynamicStateError('dynamic_completion_unknown')
            BoundedDynamicPlanningController._validate_tool_output_scope(r[2], context)
        if snapshot.status == 'completed':
            if (set(by_id) != set(snapshot.completed_step_ids)
                    or any(step.step_id not in by_id for step in plan.steps)
                    or not snapshot.completed_step_ids
                    or snapshot.final_output != by_id[snapshot.completed_step_ids[-1]][2]):
                raise DynamicStateError('dynamic_completion_unknown')
        return snapshot, len(snapshot.completed_step_ids)


def terminal_checkpoint(connection, store, lease):
    """Caller supplies a repeatable-read transaction for this proof."""
    row = connection.execute(sql.SQL(
        'SELECT status,state_version,checkpoint_sequence,lease_owner,lease_expires_at,lease_fencing_token '
        'FROM {} WHERE execution_id=%s').format(store._table('executions')),
        (lease.execution_id,)).fetchone()
    if row is None:
        raise DynamicStateError('dynamic_completion_unknown')
    if row[5] != lease.fencing_token:
        raise DynamicStateError('dynamic_stale_fence')
    checkpoint = connection.execute(sql.SQL(
        'SELECT agent_state,state_sha256,state_version,sequence,execution_status FROM {} '
        'WHERE execution_id=%s ORDER BY sequence DESC LIMIT 1').format(store._table('checkpoints')),
        (lease.execution_id,)).fetchone()
    if checkpoint is None or digest(checkpoint[0]) != checkpoint[1]:
        raise DynamicStateError('dynamic_completion_unknown')
    snapshot = store._snapshot(checkpoint[0])
    if (snapshot.execution_id != lease.execution_id or snapshot.fencing_token != row[5]
            or not row[1] == row[2] == checkpoint[2] == checkpoint[3] == snapshot.checkpoint_version
            or row[0] != checkpoint[4] or row[0] != store._db_status(snapshot.status)):
        raise DynamicStateError('dynamic_completion_unknown')
    if snapshot.status not in {'completed', 'blocked', 'needs_clarification'}:
        return None
    if row[3] is not None or row[4] is not None or snapshot.lease_owner is not None or checkpoint[0]['in_flight']:
        raise DynamicStateError('dynamic_completion_unknown')
    return snapshot

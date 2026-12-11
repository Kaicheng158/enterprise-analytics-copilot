"""Execution-shell entry and general scalar observations for the existing loop."""
from hashlib import sha256
from uuid import uuid4

from pydantic import ValidationError

from .checkpoint_store import canonical_json_sha256 as digest
from .dynamic_controller import BoundedDynamicPlanningController
from .dynamic_models import DynamicPlanRevisionV1, DynamicLoopResultV1
from .dynamic_state import DynamicStateError
from .dynamic_planner_calls import PlannerCallLedgerError
from .result_reference_models import ResultSelectorV1
from .result_reference_resolver import build_typed_result_reference


class DynamicMockController(BoundedDynamicPlanningController):
    def submit(self, *, question, scope_key, idempotency_key):
        if not isinstance(question,str) or not 1<=len(question)<=2000:
            raise DynamicStateError('dynamic_question_invalid')
        context=self.authorization_context(uuid4())
        if not context.authorized or context.revision_state!='ready':
            raise DynamicStateError('dynamic_not_authorized')
        identity=dict(question_sha256=sha256(question.encode()).hexdigest(),project_id=str(context.project_id),binding=context.binding.model_dump(mode='json'),normalized_sha256=context.normalized_sha256,authorization_version=context.authorization_version,catalog_sha256=digest(self.planner.catalog.model_dump(mode='json')))
        return self.state.create_shell(scope_key=scope_key,idempotency_key=idempotency_key,identity=identity)

    def run(self, execution_id, *, question, worker_id, force_takeover=False, crash_after_receipts=None):
        lease=self.state.acquire_lease(execution_id,worker_id=worker_id,force_takeover=force_takeover)
        self.planner.lease=lease
        try:
            context=self.planner.authorize(execution_id)
            snapshot=self.state.snapshot(execution_id)
            if snapshot.active_revision_number==0:
                draft,steps=self.planner.call(phase='initial',question=question,number=0)
                if draft.action!='plan':
                    terminal=self.state.finish_execution(lease,expected_checkpoint_version=self.state.snapshot(execution_id).checkpoint_version,expected_active_revision_sha256=snapshot.active_revision_sha256,status='needs_clarification' if draft.action=='needs_clarification' else 'blocked',reason=draft.reason_code,final_output=None,now_ms=self.clock_ms())
                    return DynamicLoopResultV1(execution=terminal,plan_revision_hashes=(snapshot.active_revision_sha256,),receipt_count=0)
                revision=DynamicPlanRevisionV1(execution_id=execution_id,plan_id=f'dynamic-{execution_id.hex[:12]}',revision_number=1,project_id=context.project_id,binding=context.binding,normalized_sha256=context.normalized_sha256,authorization_version=context.authorization_version,steps=steps)
                self.state.activate_initial(lease,revision=revision,authorized=lambda: bool(self.planner.authorize(execution_id)))
            return super().run(execution_id,question=question,worker_id=worker_id,force_takeover=force_takeover,crash_after_receipts=crash_after_receipts)
        except (ValidationError,PlannerCallLedgerError,DynamicStateError) as error:
            # Unknown external outcomes retain their ledger reservation for reconciliation.
            code=getattr(error,'code','dynamic_draft_invalid')
            if code=='dynamic_planner_reconciliation_required':
                # Keep the execution recoverable for the existing explicit
                # Ledger reconciliation operation; never refund or resend.
                self.state.release_lease(lease)
                raise
            if code in {'dynamic_stale_fence','dynamic_checkpoint_conflict','planner_call_stale_fence','planner_call_checkpoint_conflict'}:
                raise DynamicStateError('dynamic_stale_fence') from None
            snapshot=self.state.snapshot(execution_id)
            if snapshot.status in {'completed','blocked','needs_clarification'}: raise
            self.state.fail_execution(lease,expected_checkpoint_version=snapshot.checkpoint_version,expected_active_revision_sha256=snapshot.active_revision_sha256,reason=code,now_ms=self.clock_ms())
            raise DynamicStateError(code) from None

    def _references_for_revision(self, execution_id, revision):
        references=[]; context=self.authorization_context(execution_id)
        for step in revision.steps:
            receipt=self.state.receipt(execution_id,step.step_id)
            if receipt is None or receipt.status!='succeeded': continue
            for index,row in enumerate(receipt.output.get('rows',())):
                for section in ('dimensions','measures'):
                    for cell in row.get(section,()):
                        value=cell['result']
                        if value['kind']=='null' or value.get('unit') is None: continue
                        references.append(build_typed_result_reference(context=context,receipt=receipt,selector=ResultSelectorV1(row_index=index,section=section,key=cell['key']),expected_kind=value['kind'],expected_unit=value['unit']))
                        if len(references)==20: return tuple(references)
        return tuple(references)

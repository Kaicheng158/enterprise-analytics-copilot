"""Independent executable-frontier release over the existing Planner stack.

Authorization, compilation, Ledger, Runtime and recovery are reused. The call
transaction follows v1, with a separate Prompt/Draft identity and selector hints.
"""
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import json
from types import SimpleNamespace
from typing import Literal
from pydantic import Field, ValidationError, model_validator
from .dynamic_mock_planner import DurableMockPlanner, compile_steps, TOOLS
from .checkpoint_store import canonical_json_sha256 as digest
from .dynamic_deepseek_contracts import DynamicPlannerDraftV1
from .dataset_planner_prompt import DatasetPlannerMessage
from .deepseek_dataset_planner import DeepSeekDatasetPlannerTransport
from .planner_safety import PlannerCostGuard, PlannerSafetyStop
from .structured_provider import PlannerProviderError
from .dynamic_state import DynamicStateError

from .dynamic_frontier_planner_v2 import ExecutableFrontierDraftV2, SCHEMA, SCHEMA_SHA, PROMPT as BASE_PROMPT

PROMPT_VERSION='dynamic-executable-frontier-v3'
PROMPT=BASE_PROMPT+'\nBefore returning a Draft, verify every explicit or implied output cardinality against the tool arguments. A singular extremum (one highest/lowest item) requires limit=1; an explicit top/bottom N requires limit=N within the allowed bound. Never use the catalog default as the requested count. This applies to all ranking dimensions and metrics.\nFor clarification, inspect the catalog first. If the requested analysis needs an absent column, include missing_field; if its period/granularity is also unspecified, additionally include time_scope. comparison_groups denotes unspecified categorical group identities only; it does not replace a missing time column or time scope. Return all and only the necessary typed topics.\n'
PROMPT_SHA=sha256(PROMPT.encode()).hexdigest()


class ExecutableFrontierPlanner(DurableMockPlanner):
    """Versioned provider adaptation, not another execution Runtime."""
    def call(self, *, phase, question, number, observation=None, references=()):
        execution_id=self.lease.execution_id; context=self.authorize(execution_id)
        shell=self.state.shell(execution_id)
        if sha256(question.encode()).hexdigest()!=shell['question_sha256']:
            raise DynamicStateError('dynamic_question_changed')
        public={'phase':phase,'question':question,'catalog':self.catalog.model_dump(mode='json'),'completed_steps':list(observation.completed_step_ids) if observation else [],'references':[{'token':digest(r.model_dump(mode='json')),'producer_step':r.producer_step_id,'kind':r.expected_kind,'unit':r.expected_unit,'selector':r.selector.model_dump(mode='json')} for r in references]}
        messages=(DatasetPlannerMessage(role='system',content=PROMPT),DatasetPlannerMessage(role='user',content=json.dumps(public,ensure_ascii=False,sort_keys=True)))
        request=SimpleNamespace(messages=messages,config=self.config)
        request_hash=digest({'messages':[m.model_dump(mode='json') for m in messages],'config':self.config.model_dump(mode='json'),'schema_sha':SCHEMA_SHA})
        # UTF-8 byte count is a conservative tokenizer bound, with framing reserve.
        input_reserve=sum(len(m.content.encode()) for m in messages)+256
        snapshot=self.state.snapshot(execution_id)
        with self.state.connection_factory() as conn:
            payload=self.state._latest_payload(conn,execution_id)
        self.state._next_budget(snapshot.budget,payload['started_ms'],int(self.state.clock().timestamp()*1000))
        call=self.ledger.for_revision(execution_id,number)
        if call:
            if (call.request_sha256,call.prompt_sha256,call.model_config_sha256)!=(request_hash,PROMPT_SHA,digest(self.config.model_dump(mode='json'))):
                raise DynamicStateError('dynamic_planner_identity_conflict')
            if call.state!='completed': raise DynamicStateError('dynamic_planner_reconciliation_required')
            raw=self.ledger.usable_draft(call.call_id)
        else:
            interaction=number+1
            call=self.ledger.reserve_call(execution_id=execution_id,revision_number=number,interaction_number=interaction,request_sha256=request_hash,prompt_sha256=PROMPT_SHA,model_config_sha256=digest(self.config.model_dump(mode='json')),reserved_input_tokens=input_reserve,reserved_output_tokens=800,reserved_cost_microusd=5000,lease=self.lease,expected_checkpoint_version=snapshot.checkpoint_version)
            transport=DeepSeekDatasetPlannerTransport(self.settings,cost_guard=PlannerCostGuard(budget_usd=Decimal('0.005'),per_call_reserve_usd=Decimal('0.005'),max_calls=1),opener=self.opener)
            try:
                response=transport.generate(request)
                if response.finish_reason!='stop': raise DynamicStateError('dynamic_planner_truncated')
                draft=ExecutableFrontierDraftV2.model_validate_json(response.content)
                if draft.phase!=phase: raise DynamicStateError('dynamic_planner_phase_invalid')
                raw=draft.model_dump(mode='json')
            except (PlannerProviderError,PlannerSafetyStop,ValidationError,DynamicStateError) as exc:
                unknown=isinstance(exc,PlannerProviderError) and str(exc)=='planner_provider_transport_error'
                method=self.ledger.mark_call_ambiguous if unknown else self.ledger.fail_call
                method(call.call_id,safe_error_code='dynamic_planner_unknown' if unknown else 'dynamic_planner_invalid_response',lease=self.lease,expected_checkpoint_version=self.state.snapshot(execution_id).checkpoint_version)
                raise DynamicStateError('dynamic_planner_reconciliation_required' if unknown else 'dynamic_planner_invalid_response') from None
            self.authorize(execution_id)
            self.ledger.complete_call(call.call_id,response_sha256=sha256(response.content.encode()).hexdigest(),draft_json=raw,finish_reason=response.finish_reason,input_tokens=response.usage.input_tokens,output_tokens=response.usage.output_tokens,actual_cost_microusd=int((Decimal(response.estimated_cost_usd)*1000000).to_integral_value(rounding=ROUND_CEILING)),lease=self.lease,expected_checkpoint_version=self.state.snapshot(execution_id).checkpoint_version)
            if self.after_complete: self.after_complete(number)
        draft=ExecutableFrontierDraftV2.model_validate(raw)
        if draft.phase!=phase: raise DynamicStateError('dynamic_planner_phase_invalid')
        steps=compile_steps(draft,context,self.catalog,references,observation.completed_step_ids if observation else ())
        return draft,steps


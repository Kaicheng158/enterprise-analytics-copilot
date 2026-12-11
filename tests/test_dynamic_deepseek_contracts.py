import unittest

from pydantic import ValidationError
from backend.planning.dynamic_deepseek_contracts import DynamicPlannerDraftV1


class DynamicDraftContractTests(unittest.TestCase):
    def initial(self):
        return dict(phase="initial", action="plan", reason_code="rank_requested", steps=[dict(step_id="rank", tool_name="rank_dataset_revision", arguments={})])

    def test_initial_and_replan_are_distinct(self):
        DynamicPlannerDraftV1.model_validate(self.initial())
        DynamicPlannerDraftV1(phase="replan", action="complete", reason_code="done")
        with self.assertRaises(ValidationError):
            DynamicPlannerDraftV1(phase="initial", action="complete", reason_code="done")

    def test_authority_and_illegal_tool_are_rejected(self):
        for change in ({"tool_name": "execute_sql"}, {"arguments": {"binding": {}}}, {"principal": "admin"}):
            draft=self.initial(); draft["steps"][0].update(change)
            with self.assertRaises(ValidationError): DynamicPlannerDraftV1.model_validate(draft)

    def test_initial_reference_and_self_dependency_are_rejected(self):
        for change in ({"reference_token":"a"*64}, {"depends_on":["rank"]}):
            draft=self.initial(); draft["steps"][0].update(change)
            with self.assertRaises(ValidationError): DynamicPlannerDraftV1.model_validate(draft)

    def test_clarification_requires_consolidated_codes_without_steps(self):
        DynamicPlannerDraftV1(phase="initial",action="needs_clarification",reason_code="scope_missing",clarification_codes=("year_required",))
        with self.assertRaises(ValidationError):
            DynamicPlannerDraftV1(phase="initial",action="needs_clarification",reason_code="scope_missing")

    def test_adapter_defaults_disabled(self):
        from backend.planning.dynamic_mock_planner import DurableMockPlanner
        with self.assertRaisesRegex(ValueError,'disabled'):
            DurableMockPlanner(state=None,ledger=None,settings=None,opener=None,catalog=None,authorization_context=None)

    def test_clarification_codes_are_bounded_safe_and_unique(self):
        for codes in (('missing field',),('a'*81,),('year','year')):
            with self.assertRaises(ValidationError):
                DynamicPlannerDraftV1(phase='initial',action='needs_clarification',reason_code='scope_missing',clarification_codes=codes)

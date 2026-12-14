from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import unittest
from pydantic import ValidationError
from backend.planning.dynamic_frontier_planner_v2 import ExecutableFrontierDraftV2, PROMPT
from backend.planning.dynamic_frontier_review_v2 import review
from backend.planning.dynamic_acceptance_budget import AcceptanceBudget


class DynamicFrontierUnitTests(unittest.TestCase):
    def test_initial_future_placeholder_is_invalid(self):
        d=dict(phase='initial',action='plan',reason_code='test',steps=[dict(step_id='aggregate',tool_name='aggregate_dataset_revision',arguments={'filters':[{'field':'arbitrary','operator':'eq','values':['__typed_result_reference__']}]})])
        with self.assertRaises(ValidationError):ExecutableFrontierDraftV2.model_validate(d)

    def test_typed_clarifications_and_no_extra_fields(self):
        d=dict(phase='initial',action='needs_clarification',reason_code='missing',clarification_codes=['missing_field','time_scope'])
        self.assertEqual(len(ExecutableFrontierDraftV2.model_validate(d).clarification_codes),2)
        for change in ({'clarification_codes':['arbitrary_answer']},{'authorized':True},{'clarification_codes':['time_scope','time_scope']}):
            with self.assertRaises(ValidationError):ExecutableFrontierDraftV2.model_validate({**d,**change})

    def test_review_rejects_unrelated_topics_and_normalizes(self):
        case=dict(kind='clarification',max_calls=1,required_topics=['missing_field','time_scope'],allowed_topics=['missing_field','time_scope','aggregation'])
        d=dict(phase='initial',action='needs_clarification',reason_code='unknown',clarification_codes=['unit'])
        r=review(case,[d],'needs_clarification',[],[])
        self.assertEqual(r['verdict'],'FAIL');self.assertAlmostEqual(r['normalized'],sum(r['quality'].values())/6)
        d['clarification_codes']=['time_scope','missing_field']
        self.assertEqual(review(case,[d],'needs_clarification',[],[])['verdict'],'PASS')

    def test_prompt_is_general_not_synthetic_answer(self):
        self.assertNotIn('North',PROMPT);self.assertNotIn('240',PROMPT)
        self.assertIn('frontier',PROMPT);self.assertIn('untrusted',PROMPT)

    def test_campaign_budget_concurrency_restart_unknown(self):
        with TemporaryDirectory() as folder:
            p=Path(folder)/'budget.jsonl';b=AcceptanceBudget(p);b.initialize()
            def reserve(_):
                try:AcceptanceBudget(p).append({'event':'reserved','run_id':'synthetic'});return 1
                except ValueError:return 0
            with ThreadPoolExecutor(4) as pool:results=list(pool.map(reserve,range(52)))
            self.assertEqual(sum(results),50)
            with self.assertRaises(ValueError):AcceptanceBudget(p).append({'event':'reserved'})
            with self.assertRaises(FileExistsError):AcceptanceBudget(p).initialize()
        with TemporaryDirectory() as folder:
            b=AcceptanceBudget(Path(folder)/'budget.jsonl');b.initialize();b.append({'event':'unknown'})
            with self.assertRaisesRegex(ValueError,'unknown'):b.append({'event':'reserved'})

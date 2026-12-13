import unittest
from unittest.mock import patch

from backend.planning.dynamic_live_review_v2 import review_case


class DynamicLiveReviewV2Tests(unittest.TestCase):
    def review(self, codes):
        draft=dict(phase='initial', action='needs_clarification', steps=[],
                   reason_code='missing_definition', clarification_codes=codes)
        return review_case('zh_clarification', [draft], outcome='needs_clarification', receipts=[])

    def test_irrelevant_clarification_never_passes(self):
        self.assertEqual(self.review(['payment_details_required'])['verdict'], 'REVIEW_REQUIRED')

    def test_incomplete_clarification_never_passes(self):
        self.assertFalse(self.review(['time_field_required'])['core'])

    def test_equivalent_clarification_vocabulary(self):
        self.assertEqual(self.review(['date_field_required', 'comparison_periods_required'])['verdict'], 'PASS')

    def test_unknown_extra_is_not_silently_ignored(self):
        self.assertEqual(self.review(['time_field_required', 'comparison_scope_required',
                                     'payment_details_required'])['verdict'], 'REVIEW_REQUIRED')

    def test_tool_defaults_match_execution_not_assumed_top_one(self):
        drafts=[dict(phase='initial', action='plan', reason_code='rank',
                     steps=[dict(step_id='rank', tool_name='rank_dataset_revision',arguments={})])]
        with patch('backend.planning.dynamic_live_review_v2.review_v1',return_value={'verdict':'FAIL'}) as old:
            review_case('dynamic_reference',drafts,outcome='completed',receipts=[])
        args=old.call_args.args[1][0]['steps'][0]['arguments']
        self.assertEqual(args,dict(aggregation='sum',direction='highest',limit=10))
        self.assertEqual(drafts[0]['steps'][0]['arguments'],{})

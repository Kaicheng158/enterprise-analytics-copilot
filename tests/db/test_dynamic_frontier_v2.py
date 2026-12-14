"""Existing fault scenarios through v2; only Mock response contract is adapted."""
import json
from datetime import datetime,timezone,timedelta
from tests.db import test_dynamic_verified_handoff as base
from tests.db.test_dynamic_mock_integration import Response
from backend.planning.dynamic_frontier_planner_v2 import ExecutableFrontierPlanner


class DynamicFrontierV2Tests(base.DynamicVerifiedHandoffTests):
    def setUp(self):
        super().setUp()
        # These inherited cases assert transactional/replay semantics, not time.
        # Keep Receipt timestamps valid while removing host scheduling from them.
        if self._testMethodName in {'test_activation_transaction_rolls_back','test_crash_completed_draft_replay','test_replan_crash_reuses_draft_and_receipt'}:
            fixed=datetime.now(timezone.utc)-timedelta(seconds=10)
            self.now=lambda:fixed

    def controller(self,**kwargs):
        c=super().controller(**kwargs);p=c.planner
        c.planner=ExecutableFrontierPlanner(enabled=True,state=p.state,ledger=p.ledger,settings=p.settings,
            opener=p.opener,catalog=p.catalog,authorization_context=p.authorization_context,after_complete=p.after_complete)
        return c

    def opener(self,request,timeout):
        response=super().opener(request,timeout)
        d=json.loads(json.loads(response.data)['choices'][0]['message']['content'])
        d['version']='dynamic-executable-frontier-v2'
        if d.get('clarification_codes')==['year_required']:d['clarification_codes']=['time_scope']
        return Response(d)

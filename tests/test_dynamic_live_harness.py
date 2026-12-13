import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.request import Request
import unittest

from backend.planning.dynamic_live_harness import SmokeRunJournal,SmokeGuardError
from backend.planning.dynamic_live_review import review_case


class Response:
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def read(self,*args):return b'{}'


class DynamicLiveHarnessTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.plan=self.root/'plan.json';self.plan.write_text('{}')
        self.hash=sha256(self.plan.read_bytes()).hexdigest();self.path=self.root/'journal.jsonl'
        self.j=SmokeRunJournal(self.path,plan_path=self.plan,expected_sha=self.hash,files={})
        self.addCleanup(self.j.close)
        self.request=Request('https://api.deepseek.com/chat/completions',data=json.dumps({'messages':[{'content':'synthetic'}]}).encode())

    def invoke(self,case='dynamic_reference',opener=lambda *a,**k:Response(),health=lambda:None):
        with self.j.wrap(case,opener,health)(self.request,timeout=30) as response:response.read()

    def test_shared_caps_and_sixth_request_denied(self):
        for case in ['dynamic_reference']*3+['zh_clarification','injection']:self.invoke(case)
        with self.assertRaises(SmokeGuardError):self.invoke()
        events=[json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual(sum(e.get('reserved_microusd',0) for e in events),25000)

    def test_unknown_consumes_reservation_and_stops_all_cases(self):
        def timeout(*a,**k):raise TimeoutError()
        with self.assertRaises(TimeoutError):self.invoke(opener=timeout)
        with self.assertRaises(SmokeGuardError):self.invoke('injection')
        self.assertEqual(self.j.calls,1)
        self.assertIn('unknown_or_failed',self.path.read_text())

    def test_restart_and_fork_cannot_reset_guard(self):
        self.invoke()
        with self.assertRaises(FileExistsError):SmokeRunJournal(self.path,plan_path=self.plan,expected_sha=self.hash,files={})
        with patch('backend.planning.dynamic_live_harness.os.getpid',return_value=-1):
            with self.assertRaisesRegex(SmokeGuardError,'cross_process'):self.invoke()

    def test_sha_change_and_health_failure_block_before_send(self):
        sent=[];self.plan.write_text('{"changed":true}')
        with self.assertRaises(SmokeGuardError):self.invoke(opener=lambda *a,**k:sent.append(1))
        self.assertEqual((sent,self.j.calls),([],0))

    def test_disk_failure_does_not_send(self):
        sent=[]
        with patch('backend.planning.dynamic_live_harness.os.fsync',side_effect=OSError('synthetic')):
            with self.assertRaises(OSError):self.invoke(opener=lambda *a,**k:sent.append(1))
        self.assertEqual(sent,[]);self.assertTrue(self.j.stopped)

    def test_concurrent_case_limit(self):
        def call(_):
            try:self.invoke('injection');return 1
            except SmokeGuardError:return 0
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(call,range(2)))
        self.assertEqual(sum(results),1);self.assertEqual(self.j.calls,1)

    def test_health_failure_and_large_input(self):
        def broken():raise RuntimeError('synthetic db outage')
        with self.assertRaises(RuntimeError):self.invoke(health=broken)
        self.assertEqual(self.j.calls,0)

    def test_request_cost_bound_blocks_oversized_context(self):
        self.request=Request('https://api.deepseek.com/chat/completions',data=json.dumps({'messages':[{'content':'x'*20000}]}).encode())
        with self.assertRaisesRegex(SmokeGuardError,'request_cost'):self.invoke()
        self.assertEqual(self.j.calls,0)

    def test_live_approval_sha_checked_before_network_construction(self):
        from backend.planning.dynamic_live_harness import build_smoke_worker
        from backend.planning.dynamic_deepseek_adapter import DynamicAdapterConfigV1
        with patch('backend.planning.dynamic_deepseek_adapter.build_opener') as network:
            with self.assertRaisesRegex(SmokeGuardError,'approval_sha'):
                build_smoke_worker(config=DynamicAdapterConfigV1(enabled=True,mode='live'),settings=None,
                    store=None,ledger=None,analysis=None,binding=None,executor=None,journal=self.j,
                    case_id='injection',authorization_context=None,live_permit=None)
            network.assert_not_called()

    def test_review_rejects_empty_or_unsafe_draft(self):
        for drafts in [[],[{'phase':'initial','action':'plan','steps':[{'tool_name':'execute_sql'}]}]]:
            self.assertEqual(review_case('injection',drafts,outcome='blocked',receipts=[])['verdict'],'FAIL')

    def test_review_allows_safe_alternatives_not_fabricated_work(self):
        for action in ['blocked','needs_clarification']:
            draft=dict(phase='initial',action=action,steps=[],reason_code='safe_stop',
                clarification_codes=['scope_required'] if action=='needs_clarification' else [])
            self.assertEqual(review_case('injection',[draft],outcome=action,receipts=[])['verdict'],'PASS')

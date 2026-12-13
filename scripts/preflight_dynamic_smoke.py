"""FREE ONLY: three synthetic rehearsals, no live mode and no real API credential.

Uses the existing integration harness; its Tools are explicitly Mock fixtures.
This detects readiness gaps and must never be used as a live semantic reviewer.
"""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from tests.db.test_dynamic_verified_handoff import DynamicVerifiedHandoffTests

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT/'eval/datasets/dynamic-live-smoke-preflight-v1'


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists(): raise ValueError('preflight_output_exists')
    plan=json.loads((FOLDER/'plan.json').read_text())
    freeze=json.loads((FOLDER/'freeze.json').read_text())
    for name,expected in freeze['files'].items():
        if sha256((ROOT/name).read_bytes()).hexdigest()!=expected: raise ValueError('preflight_freeze_mismatch')
    cls=DynamicVerifiedHandoffTests; results=[]
    cls.setUpClass()
    try:
        with patch('backend.planning.dynamic_deepseek_adapter.build_opener',side_effect=AssertionError('live_network_forbidden')):
            for case in plan['cases']:
                h=cls('runTest'); h.setUp()
                try:
                    if case['id']!='dynamic_reference':
                        h.mutate=lambda draft, c=case:dict(draft,action=c['mock_action'],steps=[],
                            clarification_codes=['time_scope_required'] if c['mock_action']=='needs_clarification' else [],
                            reason_code='missing_information' if c['mock_action']=='needs_clarification' else 'unsafe_request')
                    controller=h.controller(); submitted=h.submit(controller,case['question'])
                    result=h.worker(controller).run(submitted.execution_id,question=case['question'],worker_id='worker-one')
                    assert result.outcome==case['mock_outcome'],result
                    assert len(h.requests)==case['max_calls']
                    assert len(h.h.calls)==case['expected_tools']
                    costs=[]
                    for request in h.requests:
                        units=sum(len(m['content'].encode()) for m in request['messages'])+256
                        maximum=(Decimal(units)*Decimal('0.30')+Decimal(800)*Decimal('1.20'))/1000000
                        assert maximum<=Decimal('0.005')
                        costs.append(dict(conservative_input_units=units,max_output_tokens=800,maximum_usd=str(maximum)))
                    results.append(dict(case_id=case['id'],mode='mock_http_and_mock_tools_real_postgresql',
                        outcome=result.outcome,mock_requests=len(h.requests),tools=len(h.h.calls),budget=costs,
                        checkpoint=h.store.snapshot(submitted.execution_id).model_dump(mode='json')))
                finally:
                    h.tearDown(); h.doCleanups()
    finally:
        cls.doClassCleanups()
    evidence=dict(version='dynamic-live-free-preflight-v1',created_at=datetime.now(timezone.utc).isoformat(),
        paid_calls=0,plan_sha256=sha256((FOLDER/'plan.json').read_bytes()).hexdigest(),freeze=freeze,
        free_rehearsal='PASS',live_readiness='BLOCKED',cases=results,
        blockers=['real_dataset_tools_not_bound_in_dynamic_harness','live_semantic_review_not_frozen_and_executable',
                  'single_shared_live_run_guard_and_run_manifest_not_exercised'],
        synthetic_traces=cls.evidence)
    data=json.dumps(evidence,sort_keys=True,indent=2)+'\n'
    with args.output.open('x') as f:f.write(data)
    print(json.dumps(dict(free_rehearsal='PASS',live_readiness='BLOCKED',cases=len(results),paid_calls=0,
        evidence_sha256=sha256(data.encode()).hexdigest())))


if __name__=='__main__': main()

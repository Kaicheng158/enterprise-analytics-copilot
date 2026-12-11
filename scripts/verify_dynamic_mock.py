"""Run the frozen Mock suite and emit fresh, bounded assertion evidence.

Only disposable PostgreSQL and synthetic HTTP fixtures are used. Output refuses
overwrite; historical runs are never rescored or replaced.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'eval/datasets/dynamic-deepseek-mock-v1'


def verify_freeze():
    freeze=json.loads((FOLDER/'freeze.json').read_text())
    for filename,expected in freeze['files'].items():
        if sha256((ROOT/filename).read_bytes()).hexdigest()!=expected:
            raise ValueError('dynamic_mock_freeze_mismatch')
    return freeze


class EvidenceResult(unittest.TestResult):
    def __init__(self): super().__init__(); self.cases={}
    def addSuccess(self,test):
        super().addSuccess(test); self.cases[test._testMethodName.removeprefix('test_')]='PASS'
    def addFailure(self,test,err):
        super().addFailure(test,err); self.cases[test._testMethodName.removeprefix('test_')]='FAIL'
    def addError(self,test,err):
        super().addError(test,err); self.cases[getattr(test,'_testMethodName',str(test)).removeprefix('test_')]='ERROR'
    def addSkip(self,test,reason):
        super().addSkip(test,reason); self.cases[test._testMethodName.removeprefix('test_')]='SKIP'


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists(): raise ValueError('evidence_output_exists')
    freeze=verify_freeze(); policy=json.loads((FOLDER/'policy.json').read_text())
    from tests.db.test_dynamic_mock_integration import DynamicMockIntegrationTests
    suite=unittest.TestSuite(DynamicMockIntegrationTests('test_'+case) for case in policy['cases'])
    result=EvidenceResult(); suite.run(result)
    exact=set(result.cases)==set(policy['cases'])
    passed=exact and all(v=='PASS' for v in result.cases.values()) and result.wasSuccessful() and not result.skipped
    quality=1.0 if result.cases.get('complete_chain')=='PASS' else 0.0
    evidence=dict(version='dynamic-deepseek-mock-evidence-v1',created_at=datetime.now(timezone.utc).isoformat(),mode='mock_http_isolated_postgresql',paid_calls=0,freeze=freeze,cases=result.cases,tests_run=result.testsRun,schema_hard_core_pass=passed,semantic_fixture_quality=quality,quality_dimensions=dict(task_completeness=2 if quality else 0,relevance=2 if quality else 0,clarity=None),verdict='PASS' if passed and quality>=policy['semantic_quality_threshold'] else 'FAIL',failure_count=len(result.failures),error_count=len(result.errors),skip_count=len(result.skipped))
    evidence['synthetic_traces']=DynamicMockIntegrationTests.evidence
    serialized=json.dumps(evidence,sort_keys=True,indent=2)+'\n'
    with args.output.open('x') as handle: handle.write(serialized)
    print(json.dumps(dict(verdict=evidence['verdict'],tests=result.testsRun,evidence_sha256=sha256(serialized.encode()).hexdigest(),paid_calls=0)))
    raise SystemExit(0 if evidence['verdict']=='PASS' else 1)


if __name__=='__main__': main()

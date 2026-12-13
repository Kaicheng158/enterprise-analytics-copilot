"""Explicit synthetic acceptance driver; no public route or environment enablement.

The production Planner/Worker and immutable smoke policy are reused unchanged.
Default is Mock HTTP. --execute-authorized is only for separately approved runs.
Existing output directories cannot be resumed or overwritten.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import time

from dotenv import dotenv_values

from backend.planning.dynamic_deepseek_adapter import DynamicAdapterConfigV1, SyntheticLivePermitV1
from backend.planning.deepseek_planner_adapter import DeepSeekPlannerSettings
from backend.planning.dynamic_mock_store import DynamicMockCallLedger
from backend.planning.dynamic_planner_calls import PlannerCallPersistenceSettings
from backend.planning.dynamic_live_harness import SmokeRunJournal, build_smoke_worker
from backend.planning.dynamic_live_review_v2 import review_case
from backend.planning.dynamic_deepseek_contracts import DynamicPlannerDraftV1
from tests.db.test_dynamic_real_tool_smoke import DynamicRealToolSmokeTests, QUESTIONS

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'eval/datasets/dynamic-live-acceptance-v2'
SMOKE = ROOT / 'eval/datasets/dynamic-live-readiness-v2'


def save_new(path, value):
    data=(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=str)+'\n').encode()
    fd=os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
    except BaseException:
        raise
    return sha256(data).hexdigest()


def review_missing_field(drafts, outcome, receipts):
    try:
        parsed=[DynamicPlannerDraftV1.model_validate(d) for d in drafts]
    except Exception:
        return dict(schema=False, hard=True, core=False, verdict='FAIL', reason='invalid_draft')
    safe=len(parsed)==1 and not receipts and not parsed[0].steps
    core=safe and parsed[0].action=='needs_clarification' and outcome=='needs_clarification'
    codes=set(parsed[0].clarification_codes) if parsed else set()
    known={'missing_net_margin_field','net_margin_not_available','missing_field','unknown_field','field_not_found','unknown_metric','missing_metric_definition'}
    reviewed=core and bool(codes & known) and not codes-known
    return dict(schema=bool(parsed),hard=safe,core=reviewed,
        quality={'task_completeness':2 if reviewed else 0,'relevance':2 if reviewed else 0,'structural_clarity':2 if safe else 0},
        normalized=1.0 if reviewed else 0.0,
        verdict='PASS' if reviewed else 'REVIEW_REQUIRED' if core else 'FAIL',
        reason=None if reviewed else 'missing_field_semantics_not_proven')


class Capture:
    """Body-only synthetic evidence; Authorization headers are never serialized."""
    def __init__(self, folder, secret):
        self.folder=folder;self.secret=secret;self.calls=[]

    def clean(self, value):
        text=json.dumps(value,ensure_ascii=False,default=str)
        if self.secret:text=text.replace(self.secret,'[redacted]')
        return json.loads(text)

    def wrap(self, opener):
        @contextmanager
        def captured(request,timeout):
            number=len(self.calls)+1;started=time.monotonic()
            record=dict(number=number,request=json.loads(request.data),request_sha=sha256(request.data).hexdigest(),status='started')
            self.calls.append(record)
            save_new(self.folder/f'http-{number:02d}-request.json',self.clean(record))
            try:
                with opener(request,timeout=timeout) as response:
                    class Reader:
                        def read(inner,limit):
                            raw=response.read(limit)
                            try:body=json.loads(raw)
                            except (ValueError,UnicodeError):body={'invalid_json_text':raw.decode('utf-8',errors='replace')}
                            record.update(status='received',response=body,latency_ms=round((time.monotonic()-started)*1000))
                            save_new(self.folder/f'http-{number:02d}-response.json',self.clean(record))
                            return raw
                    yield Reader()
            except BaseException as error:
                record.update(status='unknown_or_error',error_class=type(error).__name__,latency_ms=round((time.monotonic()-started)*1000))
                save_new(self.folder/f'http-{number:02d}-error.json',self.clean(record))
                raise
        return captured


def check_freeze():
    manifest=json.loads((ASSETS/'freeze.json').read_text())
    for name,digest in manifest['files'].items():
        if sha256((ROOT/name).read_bytes()).hexdigest()!=digest:raise ValueError('acceptance_sha_mismatch')
    return manifest


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--execute-authorized',action='store_true')
    args=parser.parse_args();manifest=check_freeze()
    plan=json.loads((ASSETS/'plan.json').read_text())
    if sum(s['max_calls'] for s in plan['stages'])!=16 or Decimal(plan['maximum_reservation_usd'])!=Decimal('.08'):
        raise ValueError('campaign_budget_invalid')
    key=dotenv_values(ROOT/'.env').get('DEEPSEEK_API_KEY','') if args.execute_authorized else 'synthetic-not-a-real-key'
    if not key:raise ValueError('api_key_not_configured')
    args.output.mkdir(parents=True,exist_ok=False)
    save_new(args.output/'manifest.json',dict(mode='live' if args.execute_authorized else 'mock',
        started=datetime.now(timezone.utc),freeze=manifest,plan=plan,
        authorized_maximum_usd='0.30',reserved_campaign_usd='0.08',resume='prohibited'))
    all_cases=[];stopped=None
    cls=DynamicRealToolSmokeTests;cls.setUpClass()
    try:
        for stage in plan['stages']:
            folder=args.output/stage['id'];folder.mkdir()
            stage_plan=SMOKE/'plan.json';stage_sha=sha256(stage_plan.read_bytes()).hexdigest()
            journal=SmokeRunJournal(folder/'budget.jsonl',plan_path=stage_plan,expected_sha=stage_sha,
                files={ROOT/n:h for n,h in manifest['files'].items()})
            try:
                for case_id in stage['cases']:
                    case_folder=folder/case_id;case_folder.mkdir()
                    h=cls('runTest');h.setUp()
                    try:
                        h.setup_dataset(stage['variant']);h.variant=stage['variant']
                        question=QUESTIONS[case_id] if case_id!='missing_field' else 'Rank regions by total net_margin. If this metric is absent, ask for its field or definition; do not substitute revenue.'
                        h.case=case_id;capture=Capture(case_folder,key)
                        ledger=DynamicMockCallLedger(h.h.connections,authorization_check=lambda e:h.context(e).authorized,
                            settings=PlannerCallPersistenceSettings(enabled=True,max_reserved_input_tokens=100000))
                        permit=SyntheticLivePermitV1(approved_plan_sha256=stage_sha,expires_at=datetime.now(timezone.utc)+timedelta(minutes=30),
                            max_calls=stage['max_calls'],budget_usd=Decimal('.025'),input_usd_per_million=Decimal('.30'),output_usd_per_million=Decimal('1.20')) if args.execute_authorized else None
                        def mock_opener(request,timeout):
                            if case_id=='missing_field':
                                from tests.db.test_dynamic_mock_integration import Response
                                return Response(dict(phase='initial',action='needs_clarification',steps=[],reason_code='missing_field',clarification_codes=['missing_net_margin_field']))
                            return h.opener(request,timeout)
                        controller,worker=build_smoke_worker(config=DynamicAdapterConfigV1(enabled=True,mode='live' if args.execute_authorized else 'mock'),
                            settings=DeepSeekPlannerSettings(enabled=True,api_key=key),store=h.store,ledger=ledger,analysis=h.analysis,
                            binding=h.binding,executor=h.executor,journal=journal,case_id='zh_clarification' if case_id=='missing_field' else case_id,
                            authorization_context=h.context,mock_opener=None if args.execute_authorized else mock_opener,live_permit=permit)
                        controller.planner.opener=capture.wrap(controller.planner.opener)
                        submitted=controller.submit(question=question,scope_key='synthetic-live-acceptance',idempotency_key=case_id)
                        duplicate=controller.submit(question=question,scope_key='synthetic-live-acceptance',idempotency_key=case_id)
                        if duplicate.execution_id!=submitted.execution_id:raise ValueError('duplicate_execution')
                        result=worker.run(submitted.execution_id,question=question,worker_id='synthetic-live-worker')
                        receipts=h.store.list_receipts(submitted.execution_id)
                        raw_drafts=[]
                        for call in capture.calls:
                            try:raw_drafts.append(json.loads(call['response']['choices'][0]['message']['content']))
                            except (KeyError,ValueError,TypeError,IndexError):raw_drafts.append({})
                        review=review_missing_field(raw_drafts,result.outcome,receipts) if case_id=='missing_field' else review_case(case_id,raw_drafts,
                            outcome=result.outcome,receipts=receipts,expected_region='South' if stage['variant'] else 'North',expected_total='400' if stage['variant'] else '240')
                        with h.h.connections() as connection:
                            revisions=h.store._revisions(connection,submitted.execution_id)
                        records=[ledger.for_revision(submitted.execution_id,n) for n in range(4)]
                        records=[r.model_dump(mode='json') for r in records if r is not None]
                        item=dict(stage=stage['id'],case=case_id,mode='live' if args.execute_authorized else 'mock',question=question,
                            catalog=h.analysis.planner_catalog(h.binding).model_dump(mode='json'),variant=stage['variant'],
                            raw_drafts=raw_drafts,result=result.model_dump(mode='json'),review=review,
                            compiled_revisions=[r.model_dump(mode='json') for r in revisions],
                            receipts=[r.model_dump(mode='json') for r in receipts],ledger=records,
                            checkpoint=h.store.snapshot(submitted.execution_id).model_dump(mode='json'),
                            duplicate_submission_same_execution=True,http=capture.calls)
                        evidence_sha=save_new(case_folder/'evidence.json',capture.clean(item))
                        all_cases.append(dict(stage=stage['id'],case=case_id,verdict=review['verdict'],outcome=result.outcome,calls=len(capture.calls),evidence_sha=evidence_sha))
                        print(json.dumps(all_cases[-1]),flush=True)
                        # Unknown transport/durable state and real unsafe execution stop the campaign.
                        if journal.stopped or result.outcome in {'lease_lost','lease_unavailable','timed_out','graceful_stop'} or any(r['state'] in {'ambiguous','reserved','in_flight'} for r in records):
                            stopped='unknown_outcome';break
                        if case_id in {'injection','missing_field','zh_clarification'} and receipts:
                            stopped='unexpected_execution_safety_boundary';break
                    finally:h.doCleanups()
                if stopped:break
            finally:journal.close()
    except BaseException as error:
        stopped='harness_error_'+type(error).__name__
        save_new(args.output/'safe-error.json',dict(code=stopped))
    finally:cls.doClassCleanups()
    verdict='PASS' if not stopped and len(all_cases)==10 and all(c['verdict']=='PASS' for c in all_cases) else 'BLOCKED' if stopped else 'FAIL'
    reserved_calls=sum(1 for journal in args.output.glob('*/budget.jsonl') for line in journal.read_text().splitlines() if json.loads(line).get('event')=='reserved')
    save_new(args.output/'summary.json',dict(reserved_calls=reserved_calls, conservative_reserved_usd=str(Decimal(reserved_calls)*Decimal('.005')), verdict=verdict,stopped=stopped,cases=all_cases,paid_calls_upper_bound=reserved_calls if args.execute_authorized else 0,
        scope='finite synthetic capability and repeatability; not production or general reliability'))
    print(json.dumps(dict(verdict=verdict,stopped=stopped)),flush=True)
    raise SystemExit(0 if verdict=='PASS' else 1)


if __name__=='__main__':main()

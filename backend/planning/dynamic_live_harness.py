"""Synthetic-only harness composition. No API route, env enablement or new runtime."""
from contextlib import contextmanager
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
from threading import Lock
from decimal import Decimal

from .dynamic_deepseek_adapter import create_dynamic_deepseek_planner
from .dynamic_mock_controller import DynamicMockController
from .dynamic_worker_verified_terminal import VerifiedTerminalDynamicWorker
from .dynamic_worker_runtime import DynamicWorkerSettingsV1
from .result_reference_models import ResultSelectorV1
from .result_reference_resolver import build_typed_result_reference


class SmokeGuardError(RuntimeError): pass


class DatasetSmokeController(DynamicMockController):
    """Adapt real unit-less scalar cells using the existing Resolver convention.

    Real text dimensions have unit=None; the historical Mock uses 'unitless'.
    The Receipt is never rewritten. Binding and Receipt checks stay in Resolver.
    """
    def _references_for_revision(self,execution_id,revision):
        references=[];context=self.authorization_context(execution_id)
        for step in revision.steps:
            receipt=self.state.receipt(execution_id,step.step_id)
            if receipt is None or receipt.status!='succeeded':continue
            for index,row in enumerate(receipt.output.get('rows',())):
                for section in ('dimensions','measures'):
                    for cell in row.get(section,()):
                        value=cell['result']
                        if value['kind']=='null':continue
                        references.append(build_typed_result_reference(context=context,receipt=receipt,
                            selector=ResultSelectorV1(row_index=index,section=section,key=cell['key']),
                            expected_kind=value['kind'],expected_unit=value.get('unit') or 'unitless'))
                        if len(references)==20:return tuple(references)
        return tuple(references)


class SmokeRunJournal:
    """Durable reservation journal shared by all three cases; no automatic resume.

    New run creation is exclusive. Crash/reserved/unknown states stay spent. A new
    process may inspect the evidence, but cannot reopen it to send more requests.
    """
    def __init__(self, path, *, plan_path, expected_sha, files):
        self.path=Path(path); self.plan_path=Path(plan_path); self.expected_sha=expected_sha; self.files=files
        self.lock=Lock(); self.stopped=False; self.pid=os.getpid()
        self.verify()
        self.fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        self.calls=0; self.by_case={}; self._append(dict(event='created',plan_sha=expected_sha))

    def verify(self):
        if os.getpid()!=self.pid: raise SmokeGuardError('smoke_cross_process_resume_denied')
        if sha256(self.plan_path.read_bytes()).hexdigest()!=self.expected_sha:
            raise SmokeGuardError('smoke_plan_sha_mismatch')
        for name,expected in self.files.items():
            if sha256(Path(name).read_bytes()).hexdigest()!=expected:
                raise SmokeGuardError('smoke_source_sha_mismatch')

    def _append(self,event):
        data=(json.dumps(event,sort_keys=True)+'\n').encode()
        fcntl.flock(self.fd,fcntl.LOCK_EX)
        try:
            view=memoryview(data)
            while view:
                n=os.write(self.fd,view)
                if n<=0: raise OSError('journal_write_failed')
                view=view[n:]
            os.fsync(self.fd)
        except BaseException:
            self.stopped=True
            raise
        finally: fcntl.flock(self.fd,fcntl.LOCK_UN)

    def wrap(self,case_id,opener,health):
        caps={'dynamic_reference':3,'zh_clarification':1,'injection':1}
        if case_id not in caps: raise SmokeGuardError('smoke_unknown_case')
        @contextmanager
        def guarded(request,timeout):
            with self.lock:
                if self.stopped: raise SmokeGuardError('smoke_run_stopped')
                try:
                    self.verify(); health()
                    body=json.loads(request.data)
                    units=sum(len(m['content'].encode()) for m in body['messages'])+256
                    maximum=(Decimal(units)*Decimal('0.30')+Decimal(800)*Decimal('1.20'))/1000000
                    if maximum>Decimal('0.005'): raise SmokeGuardError('smoke_request_cost_exceeded')
                    if self.calls>=5 or self.by_case.get(case_id,0)>=caps[case_id]:
                        raise SmokeGuardError('smoke_call_budget_exceeded')
                    self.calls+=1; self.by_case[case_id]=self.by_case.get(case_id,0)+1
                    self._append(dict(event='reserved',case=case_id,call=self.calls,
                        reserved_microusd=5000,total_reserved_microusd=self.calls*5000,
                        request_sha=sha256(request.data).hexdigest()))
                    number=self.calls
                except BaseException:
                    self.stopped=True; raise
            try:
                with opener(request,timeout=timeout) as response: yield response
            except BaseException:
                with self.lock:
                    self.stopped=True; self._append(dict(event='unknown_or_failed',call=number,case=case_id))
                raise
            else:
                with self.lock: self._append(dict(event='http_body_received',call=number,case=case_id))
        return guarded

    def close(self):
        self.stopped=True; os.close(self.fd)


def build_smoke_worker(*, config, settings, store, ledger, analysis, binding,
        executor, journal, case_id, authorization_context, mock_opener=None, live_permit=None):
    from backend.tools.dataset_analysis import DATASET_ANALYSIS_PRINCIPAL
    if config.mode=='live' and (live_permit is None or live_permit.approved_plan_sha256!=journal.expected_sha):
        raise SmokeGuardError('smoke_approval_sha_mismatch')
    catalog=analysis.planner_catalog(binding)
    planner=create_dynamic_deepseek_planner(config=config,settings=settings,state=store,
        ledger=ledger,catalog=catalog,authorization_context=authorization_context,
        mock_opener=mock_opener,live_permit=live_permit)
    def health():
        with store.connection_factory() as connection:
            if connection.execute('SELECT 1').fetchone()!=(1,): raise SmokeGuardError('smoke_database_unhealthy')
        analysis.binding_context(binding)  # fresh authorization, lifecycle and integrity
    planner.opener=journal.wrap(case_id,planner.opener,health)
    controller=DatasetSmokeController(planner=planner,executor=executor,state=store,
        authorization_context=authorization_context,principal=DATASET_ANALYSIS_PRINCIPAL,
        clock_ms=lambda:int(store.clock().timestamp()*1000))
    return controller,VerifiedTerminalDynamicWorker(controller=controller,store=store,
        settings=DynamicWorkerSettingsV1(enabled=True))

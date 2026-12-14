"""Synthetic acceptance-only cross-process budget. Unknown outcomes stop reuse."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path


class AcceptanceBudget:
    def __init__(self,path):
        self.path=Path(path)

    def initialize(self):
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:
            stream.write(json.dumps(dict(event='initialized',carry_microusd=50000,maximum_microusd=300000))+'\n')
            stream.flush();os.fsync(stream.fileno())

    def append(self,event):
        with self.path.open('r+') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX)
            rows=[json.loads(line) for line in stream]
            if not rows or rows[0]!=dict(event='initialized',carry_microusd=50000,maximum_microusd=300000):raise ValueError('budget_integrity')
            spent=50000+sum(5000 for r in rows if r['event']=='reserved')
            if event['event']=='reserved':
                if any(r['event']=='unknown' for r in rows):raise ValueError('budget_unknown_reconciliation_required')
                if spent+5000>300000:raise ValueError('campaign_budget_exhausted')
                event={**event,'sequence':len(rows),'total_reserved_microusd':spent+5000}
            stream.seek(0,2);stream.write(json.dumps(event,sort_keys=True)+'\n');stream.flush();os.fsync(stream.fileno())
            return event

    def wrap(self,opener,*,run_id,case_id):
        @contextmanager
        def guarded(request,timeout):
            reservation=self.append(dict(event='reserved',run_id=run_id,case_id=case_id))
            try:
                with opener(request,timeout=timeout) as response:yield response
            except BaseException:
                self.append(dict(event='unknown',reservation=reservation['sequence']))
                raise
        return guarded

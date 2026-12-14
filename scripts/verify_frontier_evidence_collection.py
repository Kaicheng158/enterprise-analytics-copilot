"""Free isolated regression for redundant evidence I/O failure.

All genuine authorization/binding checks remain active. Only a second catalog
serialization read is fault-injected; the actual sent catalog is immutable.
"""
import sys
from pathlib import Path
from unittest.mock import patch
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from backend.tools.registry import ToolRegistryError
from scripts.run_dynamic_frontier_acceptance_v2 import save_new


def main():
    from scripts.run_dynamic_frontier_acceptance_v3r2 import main as run
    output=Path('eval/datasets/dynamic-frontier-acceptance-v3r2/mock-fault-001')
    counts={}
    original=AuthorizedDatasetAnalysisRuntime.planner_catalog
    def guarded(self,*args,**kwargs):
        key=self.project_id
        counts[key]=counts.get(key,0)+1
        if counts[key]>1:
            raise ToolRegistryError('tool_database_error')
        return original(self,*args,**kwargs)
    sys.argv=['mock','--output',str(output)]
    with patch.object(AuthorizedDatasetAnalysisRuntime,'planner_catalog',guarded):
        try:run()
        except SystemExit as error:code=error.code
    save_new(output/'fault-check.json',dict(mode='mock_only',paid_calls=0,
        catalog_reads=list(counts.values()),redundant_read_fails=True,
        authorization_checks='unchanged',passed=code==0 and all(v==1 for v in counts.values())))
    raise SystemExit(code)


if __name__=='__main__':
    main()

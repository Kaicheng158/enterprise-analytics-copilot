"""Free Mock-only diagnostic; no live flag is accepted."""
import sys
from pathlib import Path
from scripts.run_dynamic_frontier_acceptance_v2 import save_new


def main():
    from scripts.run_dynamic_frontier_acceptance_v3 import main as run
    records=[]
    def trace(frame,event,arg):
        if event=='exception' and type(arg[1]).__name__ in {'ToolRegistryError','PersistenceFailure','AuthorizationFailure','DatasetParseError','ProductFacadeFailure'}:
            records.append(dict(module=frame.f_globals.get('__name__'),function=frame.f_code.co_name,
                                line=frame.f_lineno,code=getattr(arg[1],'code','unknown')))
        return trace
    output=Path('eval/datasets/dynamic-frontier-acceptance-v3/mock-diagnostic-003')
    sys.argv=['mock','--output',str(output)]
    sys.settrace(trace)
    try:
        run()
    except SystemExit as error:
        code=error.code
    finally:
        sys.settrace(None)
        save_new(output/'exception-diagnostics.json',dict(mode='free_mock_only',exceptions=records))
    raise SystemExit(code)


if __name__=='__main__':
    main()

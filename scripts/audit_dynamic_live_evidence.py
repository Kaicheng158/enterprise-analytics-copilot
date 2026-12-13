"""Read-only evidence/cost audit; never regrades the frozen live verdicts."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from backend.planning.dynamic_deepseek_contracts import DynamicPlannerDraftV1


def audit(root):
    root=Path(root);summary=json.loads((root/'summary.json').read_text())
    totals=Counter();rows=[];discrepancies=[]
    for entry in summary['cases']:
        path=root/entry['stage']/entry['case']/'evidence.json'
        assert sha256(path.read_bytes()).hexdigest()==entry['evidence_sha'],'case_evidence_sha_mismatch'
        data=json.loads(path.read_text());calls=data['http']
        conservative=Decimal(0);cache_peak=Decimal(0);weekend=Decimal(0)
        for index,call in enumerate(calls):
            response=call['response'];usage=response['usage'];draft=json.loads(response['choices'][0]['message']['content'])
            assert draft==data['raw_drafts'][index],'draft_changed'
            # Evidence JSON sorts keys. Reconstruct the frozen transport's wire
            # key order before comparing its byte-level request hash.
            wire={k:call['request'][k] for k in ('model','messages','response_format','stream','thinking','max_tokens','temperature')}
            wire['messages']=[{'role':m['role'],'content':m['content']} for m in wire['messages']]
            assert sha256(json.dumps(wire,ensure_ascii=False).encode()).hexdigest()==call['request_sha'],'request_changed'
            parsed=DynamicPlannerDraftV1.model_validate(draft).model_dump(mode='json')
            assert parsed==data['ledger'][index]['draft'],'ledger_draft_changed'
            assert call['request']['model']==response['model']=='deepseek-flash'
            i,o=usage['prompt_tokens'],usage['completion_tokens']
            hit,miss=usage['prompt_cache_hit_tokens'],usage['prompt_cache_miss_tokens']
            assert hit+miss==i and i+o==usage['total_tokens'],'usage_inconsistent'
            timestamp=datetime.fromtimestamp(response['created'],timezone.utc)
            assert timestamp.weekday()>=5,'off_peak_requires_calendar_review'
            conservative+=(Decimal(i)*Decimal('.30')+Decimal(o)*Decimal('1.20'))/1000000
            cache_peak+=(Decimal(hit)*Decimal('.006')+Decimal(miss)*Decimal('.30')+Decimal(o)*Decimal('1.20'))/1000000
            weekend+=(Decimal(hit)*Decimal('.003')+Decimal(miss)*Decimal('.15')+Decimal(o)*Decimal('.60'))/1000000
            totals.update(calls=1,input_tokens=i,output_tokens=o,cache_hit_tokens=hit,cache_miss_tokens=miss,latency_ms=call['latency_ms'])
        review=data['review'];dimension_fraction=sum(review['quality'].values())/6
        if abs(dimension_fraction-review['normalized'])>1e-9:
            discrepancies.append(dict(stage=entry['stage'],case=entry['case'],raw_normalized=review['normalized'],
                dimension_arithmetic=dimension_fraction,note='reporting discrepancy retained; no verdict or score overwritten'))
        rows.append(dict(stage=entry['stage'],case=entry['case'],verdict=review['verdict'],schema=review['schema'],hard=review['hard'],core=review['core'],
            raw_normalized=review['normalized'],quality=review['quality'],calls=len(calls),receipts=len(data['receipts']),
            input_tokens=sum(c['response']['usage']['prompt_tokens'] for c in calls),output_tokens=sum(c['response']['usage']['completion_tokens'] for c in calls),
            latency_ms=sum(c['latency_ms'] for c in calls),conservative_usd=str(conservative),cache_peak_usd=str(cache_peak),weekend_estimate_usd=str(weekend)))
    assert totals['calls']==summary['paid_calls_upper_bound'],'call_accounting_mismatch'
    return dict(version='dynamic-live-evidence-audit-v1',raw_gate=summary['verdict'],totals=dict(totals),cases=rows,
        conservative_usd=str(sum((Decimal(r['conservative_usd']) for r in rows),Decimal(0))),
        weekend_estimate_usd=str(sum((Decimal(r['weekend_estimate_usd']) for r in rows),Decimal(0))),
        normalization_discrepancies=discrepancies,billing='usage-based estimate, not independently reconciled invoice',
        verdicts_regraded=False,real_replan_calls=0 if all(len(json.loads((root/r['stage']/r['case']/'evidence.json').read_text())['raw_drafts'])==1 for r in rows) else None)


if __name__=='__main__':
    import argparse
    from scripts.run_dynamic_live_acceptance import save_new
    parser=argparse.ArgumentParser();parser.add_argument('root',type=Path);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();report=audit(args.root);save_new(args.output,report)
    print(json.dumps(report,ensure_ascii=False,indent=2))

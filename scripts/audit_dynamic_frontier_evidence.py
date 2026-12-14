"""Read-only frontier evidence integrity, semantic replay and cost accounting."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from backend.planning.checkpoint_models import PersistentStepReceipt
from backend.planning.dynamic_frontier_planner_v2 import ExecutableFrontierDraftV2
from backend.planning.dynamic_frontier_review_v2 import review


def audit(root):
    root = Path(root)
    summary = json.loads((root / 'summary.json').read_text())
    manifest = json.loads((root / 'manifest.json').read_text())
    stages = {s['id']: s for s in manifest['plan']['stages']}
    totals = Counter()
    rows = []
    peak = Decimal(0)
    estimate = Decimal(0)
    conservative = Decimal(0)
    for entry in summary['cases']:
        path = root / entry['stage'] / entry['case'] / 'evidence.json'
        assert sha256(path.read_bytes()).hexdigest() == entry['evidence_sha']
        data = json.loads(path.read_text())
        receipts = [PersistentStepReceipt.model_validate_json(json.dumps(r)) for r in data['receipts']]
        replay = review(stages[entry['stage']]['specs'][entry['case']], data['raw_drafts'],
                        data['result']['outcome'], receipts, [c['request'] for c in data['http']])
        assert replay == data['review'], 'semantic_replay_changed'
        assert replay['verdict'] == entry['verdict']
        for index, call in enumerate(data['http']):
            response = call['response']
            draft = json.loads(response['choices'][0]['message']['content'])
            assert draft == data['raw_drafts'][index], 'draft_changed'
            parsed = ExecutableFrontierDraftV2.model_validate(draft).model_dump(mode='json')
            assert parsed == data['ledger'][index]['draft'], 'ledger_changed'
            wire = {k: call['request'][k] for k in ('model','messages','response_format','stream','thinking','max_tokens','temperature')}
            wire['messages'] = [{'role': m['role'], 'content': m['content']} for m in wire['messages']]
            assert sha256(json.dumps(wire, ensure_ascii=False).encode()).hexdigest() == call['request_sha']
            assert wire['model'] == response['model'] == 'deepseek-flash'
            usage = response['usage']
            i, o = usage['prompt_tokens'], usage['completion_tokens']
            hit, miss = usage['prompt_cache_hit_tokens'], usage['prompt_cache_miss_tokens']
            assert hit + miss == i and i + o == usage['total_tokens']
            timestamp = datetime.fromtimestamp(response['created'], timezone.utc)
            is_peak = timestamp.weekday() < 5 and (1 <= timestamp.hour < 4 or 6 <= timestamp.hour < 10)
            amount = (Decimal(hit)*Decimal('.006')+Decimal(miss)*Decimal('.30')+Decimal(o)*Decimal('1.20'))/1000000
            peak += amount
            estimate += amount if is_peak else amount / 2
            conservative += (Decimal(i)*Decimal('.30')+Decimal(o)*Decimal('1.20'))/1000000
            totals.update(calls=1, input_tokens=i, output_tokens=o, cache_hit_tokens=hit,
                          cache_miss_tokens=miss, latency_ms=call['latency_ms'],
                          replan_calls=int(draft['phase']=='replan'))
        rows.append(dict(stage=entry['stage'], case=entry['case'], review=replay,
                         receipts=len(receipts), calls=len(data['http'])))
    assert totals['calls'] == summary['paid_calls_upper_bound']
    return dict(version='frontier-evidence-audit-v1', raw_verdict=summary['verdict'],
                totals=dict(totals), cases=rows, conservative_usd=str(conservative),
                cache_peak_usd=str(peak), time_based_estimate_usd=str(estimate),
                billing='Usage estimate, not invoice reconciliation; weekday holidays conservatively treated as peak.',
                history_changed=False, raw_draft_repair=False)


if __name__ == '__main__':
    import argparse
    from scripts.run_dynamic_frontier_acceptance_v2 import save_new
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.root)
    save_new(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))

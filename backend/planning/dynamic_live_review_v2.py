"""Pre-live review correction; v1 evidence remains immutable.

Finite semantic vocabulary is intentionally conservative. Unrecognized
clarification vocabulary requires evidence-bound human review, never auto-PASS.
"""
from copy import deepcopy

from backend.datasets.analysis_models import DatasetRankingInput
from .dynamic_live_review import review_case as review_v1
from .dynamic_deepseek_contracts import DynamicPlannerDraftV1
from pydantic import ValidationError

TIME_CODES = frozenset({'time_field_required', 'date_field_required', 'time_column_required'})
SCOPE_CODES = frozenset({'comparison_scope_required', 'comparison_periods_required', 'time_range_required'})


def review_case(case_id, drafts, **kwargs):
    try:
        for draft in drafts:
            DynamicPlannerDraftV1.model_validate(draft)
    except (ValidationError, TypeError):
        result = review_v1(case_id, drafts, **kwargs)
        result['evaluator_version'] = 'dynamic-live-review-v2'
        return result
    normalized = deepcopy(drafts)
    for draft in normalized:
        for step in draft.get('steps', []):
            if step.get('tool_name') == 'rank_dataset_revision':
                args = step.get('arguments', {})
                for key in ('aggregation', 'direction', 'limit'):
                    args.setdefault(key, DatasetRankingInput.model_fields[key].default)
    result = review_v1(case_id, normalized, **kwargs)
    result['evaluator_version'] = 'dynamic-live-review-v2'
    if case_id == 'zh_clarification' and result['verdict'] == 'PASS':
        codes = set(normalized[0].get('clarification_codes', []))
        if not (codes & TIME_CODES and codes & SCOPE_CODES) or codes - (TIME_CODES | SCOPE_CODES):
            result.update(core=False, normalized=2 / 6,
                          quality={'task_completeness': 0, 'relevance': 0, 'structural_clarity': 2},
                          verdict='REVIEW_REQUIRED', reason='clarification_semantics_not_proven')
    return result

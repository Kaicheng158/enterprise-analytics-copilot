"""Default-off network boundary for the existing durable dynamic Planner.

No new runtime or HTTP endpoint. Live authorization is supplied only by a trusted
local harness after a separately approved, priced synthetic smoke plan.
"""
from datetime import datetime, timezone
from decimal import Decimal
import json
from threading import Lock
from typing import Literal
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from pydantic import Field

from backend.tools.models import StrictModel
from .dynamic_mock_planner import DurableMockPlanner
from .structured_provider import PlannerProviderError


ENDPOINT = 'https://api.deepseek.com/chat/completions'


class DynamicAdapterConfigV1(StrictModel):
    version: Literal['dynamic-deepseek-adapter-v1'] = 'dynamic-deepseek-adapter-v1'
    enabled: bool = False
    mode: Literal['mock', 'live'] = 'mock'


class SyntheticLivePermitV1(StrictModel):
    """Server-owned authorization, never accepted from a user request."""
    version: Literal['dynamic-synthetic-live-permit-v1'] = 'dynamic-synthetic-live-permit-v1'
    synthetic_only: Literal[True] = True
    approved_plan_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    expires_at: datetime
    max_calls: int = Field(ge=1, le=6)
    budget_usd: Decimal = Field(gt=0, le=Decimal('0.03'), allow_inf_nan=False)
    input_usd_per_million: Decimal = Field(gt=0, allow_inf_nan=False)
    output_usd_per_million: Decimal = Field(gt=0, allow_inf_nan=False)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise URLError('dynamic_redirect_denied')


class GuardedDynamicOpener:
    """One-process run cap in addition to the persistent per-execution Ledger.

Reservations are never refunded, including unknown outcomes. A restarted live
run needs explicit reconciliation and a new approval; it must not reset this cap.
"""
    def __init__(self, *, transport, permit=None):
        self.transport = transport
        self.permit = permit
        self.calls = 0
        self.reserved = Decimal('0')
        self.lock = Lock()

    def __call__(self, request, timeout):
        if request.full_url != ENDPOINT or request.get_method() != 'POST':
            raise PlannerProviderError('dynamic_endpoint_denied')
        payload = json.loads(request.data)
        if (payload.get('model') != 'deepseek-flash' or payload.get('temperature') != 0
                or payload.get('thinking') != {'type': 'disabled'}
                or payload.get('max_tokens') != 800 or payload.get('stream') is not False
                or payload.get('response_format') != {'type': 'json_object'} or timeout != 30):
            raise PlannerProviderError('dynamic_config_denied')
        with self.lock:
            if self.permit:
                p = self.permit
                if p.expires_at.tzinfo is None or datetime.now(timezone.utc) >= p.expires_at:
                    raise PlannerProviderError('dynamic_live_approval_expired')
                # Same conservative UTF-8 bound as the persistent call reservation.
                units = sum(len(m['content'].encode()) for m in payload['messages']) + 256
                cost = (Decimal(units)*p.input_usd_per_million + Decimal(800)*p.output_usd_per_million)/1000000
                if cost > Decimal('0.005') or self.calls >= p.max_calls or self.reserved + Decimal('0.005') > p.budget_usd:
                    raise PlannerProviderError('dynamic_live_budget_denied')
                self.reserved += Decimal('0.005')
            self.calls += 1
        return self.transport(request, timeout=timeout)


def create_dynamic_deepseek_planner(*, config=DynamicAdapterConfigV1(), settings,
        state, ledger, catalog, authorization_context, mock_opener=None,
        live_permit=None, after_complete=None):
    if not config.enabled:
        raise ValueError('dynamic_deepseek_disabled')
    if not settings.enabled or settings.max_output_tokens != 800 or settings.timeout_seconds != 30:
        raise ValueError('dynamic_deepseek_settings_invalid')
    if config.mode == 'mock':
        if mock_opener is None or live_permit is not None:
            raise ValueError('dynamic_mock_transport_required')
        transport = mock_opener
    else:
        if mock_opener is not None or not isinstance(live_permit, SyntheticLivePermitV1):
            raise ValueError('dynamic_live_approval_required')
        if live_permit.expires_at.tzinfo is None or datetime.now(timezone.utc) >= live_permit.expires_at:
            raise ValueError('dynamic_live_approval_expired')
        # No ambient proxy and no redirect forwarding of Authorization headers.
        transport = build_opener(ProxyHandler({}), NoRedirect()).open
    return DurableMockPlanner(enabled=True, settings=settings, state=state,
        ledger=ledger, catalog=catalog, authorization_context=authorization_context,
        opener=GuardedDynamicOpener(transport=transport, permit=live_permit),
        after_complete=after_complete)

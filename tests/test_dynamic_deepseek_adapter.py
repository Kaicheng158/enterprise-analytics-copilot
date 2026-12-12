import json
import unittest
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from urllib.request import Request
from urllib.error import URLError
from unittest.mock import patch

from backend.planning.deepseek_planner_adapter import DeepSeekPlannerSettings
from backend.planning.dynamic_deepseek_adapter import (
    ENDPOINT, DynamicAdapterConfigV1, SyntheticLivePermitV1, GuardedDynamicOpener,
    NoRedirect, create_dynamic_deepseek_planner)
from backend.planning.structured_provider import PlannerProviderError


class DynamicAdapterTests(unittest.TestCase):
    def permit(self, **changes):
        return SyntheticLivePermitV1(**dict(dict(approved_plan_sha256='a'*64,
            expires_at=datetime.now(timezone.utc)+timedelta(minutes=5), max_calls=2,
            budget_usd=Decimal('.01'), input_usd_per_million=Decimal('.3'),
            output_usd_per_million=Decimal('1.2')), **changes))

    def request(self, **changes):
        payload=dict(model='deepseek-flash', temperature=0, thinking={'type':'disabled'},
            max_tokens=800, stream=False, response_format={'type':'json_object'},
            messages=[{'role':'user','content':'synthetic'}])
        payload.update(changes)
        return Request(ENDPOINT, data=json.dumps(payload).encode(), method='POST')

    def factory(self, **changes):
        args=dict(settings=DeepSeekPlannerSettings(enabled=True, api_key='synthetic-key'),
            state=None, ledger=None, catalog={'tables':[{'table_index':1,'fields':[{'name':'region','kind':'text','required':True}]}]}, authorization_context=lambda _:None)
        args.update(changes)
        return create_dynamic_deepseek_planner(**args)

    def test_disabled_and_no_implicit_network(self):
        with patch('backend.planning.dynamic_deepseek_adapter.build_opener') as network:
            for config in (DynamicAdapterConfigV1(), DynamicAdapterConfigV1(enabled=True),
                           DynamicAdapterConfigV1(enabled=True,mode='live')):
                with self.assertRaises(ValueError): self.factory(config=config)
            network.assert_not_called()

    def test_live_transport_is_constructed_without_sending(self):
        # Only constructs the production opener; never sends a request.
        with patch('backend.planning.dynamic_deepseek_adapter.build_opener') as network:
            self.factory(config=DynamicAdapterConfigV1(enabled=True,mode='live'),live_permit=self.permit())
            network.assert_called_once()
            network.return_value.open.assert_not_called()

    def test_redirect_rejected(self):
        with self.assertRaises(URLError):
            NoRedirect().redirect_request(None,None,302,'',{},'https://other.invalid')

    def test_endpoint_and_config(self):
        sent=[]; opener=GuardedDynamicOpener(transport=lambda *a,**k:sent.append(1))
        for request in (Request('http://localhost',data=b'{}'),self.request(max_tokens=801), self.request(temperature=.2)):
            with self.assertRaises(PlannerProviderError): opener(request,30)
        self.assertEqual(sent,[])

    def test_budget_and_no_refund_on_unknown(self):
        sent=[]
        def timeout(*a,**k): sent.append(1); raise TimeoutError()
        opener=GuardedDynamicOpener(transport=timeout,permit=self.permit(max_calls=1))
        with self.assertRaises(TimeoutError): opener(self.request(),30)
        with self.assertRaises(PlannerProviderError): opener(self.request(),30)
        self.assertEqual((len(sent),opener.reserved),(1,Decimal('.005')))

    def test_expired_and_price_bound(self):
        for permit in (self.permit(expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)),
                       self.permit(output_usd_per_million=Decimal('100'))):
            sent=[]; opener=GuardedDynamicOpener(transport=lambda *a,**k:sent.append(1),permit=permit)
            with self.assertRaises(PlannerProviderError): opener(self.request(),30)
            self.assertEqual(sent,[])

    def test_concurrent_run_cap(self):
        from concurrent.futures import ThreadPoolExecutor
        sent=[]; opener=GuardedDynamicOpener(transport=lambda *a,**k:sent.append(1),permit=self.permit(max_calls=1))
        def send(_):
            try: opener(self.request(),30); return True
            except PlannerProviderError: return False
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(send,range(2)))
        self.assertEqual((sum(results),len(sent)),(1,1))

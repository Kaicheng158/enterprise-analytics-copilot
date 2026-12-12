"""Run the original safety scenarios through the new production-capable factory."""
from pydantic import SecretStr
from tests.db import test_dynamic_mock_integration as previous
from backend.planning.deepseek_planner_adapter import DeepSeekPlannerSettings
from backend.planning.dynamic_mock_controller import DynamicMockController
from backend.planning.dynamic_deepseek_adapter import DynamicAdapterConfigV1, create_dynamic_deepseek_planner


class DynamicAdapterIntegrationTests(previous.DynamicMockIntegrationTests):
    def controller(self, **kwargs):
        planner = create_dynamic_deepseek_planner(
            config=DynamicAdapterConfigV1(enabled=True), state=self.store, ledger=self.ledger,
            settings=DeepSeekPlannerSettings(enabled=True, api_key=SecretStr('synthetic-mock-not-a-key')),
            mock_opener=self.opener, catalog=self.catalog, authorization_context=self.h.context,
            after_complete=self.after)
        base = self.h.make_controller(state=self.store)
        return DynamicMockController(planner=planner, executor=base.executor,
            state=self.store, authorization_context=self.h.context, principal='dataset-agent',
            clock_ms=lambda: int(self.now().timestamp()*1000))

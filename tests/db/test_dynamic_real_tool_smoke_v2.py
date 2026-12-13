"""Same actual database/tool pipeline with the independent corrected reviewer."""
from unittest.mock import patch
from tests.db import test_dynamic_real_tool_smoke as original
from backend.planning.dynamic_live_review_v2 import review_case


class DynamicRealToolSmokeV2Tests(original.DynamicRealToolSmokeTests):
    def setUp(self):
        super().setUp()
        reviewer=patch.object(original,'review_case',review_case)
        reviewer.start()
        self.addCleanup(reviewer.stop)

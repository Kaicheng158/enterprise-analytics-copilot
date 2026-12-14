"""Boundaries remain separate from the historical three-interaction release."""
import unittest
from pydantic import ValidationError

from backend.planning.dynamic_models import DynamicCumulativeBudgetV1
from backend.planning.dynamic_planner_calls import PlannerCallPersistenceSettings
from backend.planning.extended_frontier_store import ExtendedPolicy, StopBudget
from backend.planning.extended_frontier import RevenueGoal


class ExtendedContractTests(unittest.TestCase):
    def test_previous_limits(self):
        with self.assertRaises(ValidationError):
            DynamicCumulativeBudgetV1(planner_interactions=4)
        with self.assertRaises(ValidationError):
            PlannerCallPersistenceSettings(max_interactions=4)
        self.assertFalse(ExtendedPolicy().enabled)

    def test_policy_cap(self):
        for kwargs in (dict(max_interactions=5), dict(max_reserved_cost_microusd=20001),
                       dict(max_reserved_output_tokens=3201)):
            with self.assertRaises(ValidationError):
                ExtendedPolicy(**kwargs)

    def test_stop_requires_three_steps(self):
        data = dict(planner_interactions=4, replans=2, plan_revisions=3,
                    steps_accepted=3, tool_attempts=3, tool_executions=3,
                    input_tokens=1, output_tokens=3200, estimated_cost_microusd=20000)
        self.assertEqual(StopBudget(**data).planner_interactions, 4)
        for field in data:
            with self.assertRaises(ValidationError):
                StopBudget(**{**data, field: data[field]-1})

    def test_goal_cannot_set_authority_or_limits(self):
        with self.assertRaises(ValidationError):
            RevenueGoal(project_id="other", max_interactions=5)

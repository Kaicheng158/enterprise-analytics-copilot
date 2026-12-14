"""Trusted local composition: replace only the versioned Planner provider."""
from .dynamic_live_harness import build_smoke_worker
from .dynamic_frontier_planner_v2 import ExecutableFrontierPlanner


def build_frontier_worker(**kwargs):
    controller,worker=build_smoke_worker(**kwargs)
    prior=controller.planner
    controller.planner=ExecutableFrontierPlanner(enabled=True,state=prior.state,ledger=prior.ledger,
        settings=prior.settings,opener=prior.opener,catalog=prior.catalog,
        authorization_context=prior.authorization_context,after_complete=prior.after_complete)
    return controller,worker

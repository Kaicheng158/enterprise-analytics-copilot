"""Real process contention/restart checks of the acceptance-only budget."""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from backend.planning.dynamic_acceptance_budget import AcceptanceBudget


def reserve(path):
    try:
        AcceptanceBudget(path).append(dict(event='reserved',run_id='synthetic-process'))
        return True
    except ValueError:
        return False


class CampaignProcessBudgetTests(unittest.TestCase):
    def test_process_contention_and_restart_cannot_reset_cap(self):
        with TemporaryDirectory() as directory:
            path=str(Path(directory)/'budget.jsonl')
            AcceptanceBudget(path).initialize()
            with ProcessPoolExecutor(3,mp_context=get_context('spawn')) as pool:
                self.assertEqual(sum(pool.map(reserve,[path]*53)),50)
            with ProcessPoolExecutor(1,mp_context=get_context('spawn')) as pool:
                self.assertFalse(pool.submit(reserve,path).result())

    def test_unknown_blocks_a_new_process(self):
        with TemporaryDirectory() as directory:
            path=str(Path(directory)/'budget.jsonl')
            budget=AcceptanceBudget(path);budget.initialize()
            budget.append(dict(event='unknown',reservation=1))
            with ProcessPoolExecutor(1,mp_context=get_context('spawn')) as pool:
                self.assertFalse(pool.submit(reserve,path).result())

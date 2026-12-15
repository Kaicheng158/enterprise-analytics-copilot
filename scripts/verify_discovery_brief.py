"""Exercise the synthetic journal read adapter in a disposable PostgreSQL database."""
from uuid import uuid4

from backend.discovery.brief import read_brief
from backend.discovery.core import Stop
from backend.discovery.durable import DiscoveryStore, LocalDiscovery
from backend.planning.dynamic_worker_runtime import DynamicWorkerRuntime, DynamicWorkerSettingsV1
from tests.db.test_discovery import DiscoveryDB
from tests.test_discovery import driver, probe


def main():
    def choose(packet):
        return dict(finish=[o["id"] for o in packet["observations"]],
                    layout="table", next="history")

    DiscoveryDB.setUpClass()
    fixture = DiscoveryDB("runTest")
    try:
        fixture.setUp()
        store = DiscoveryStore(fixture.fixture("runTest").connections, idempotency_secret=b"j"*32)
        mock = driver(probe("revenue"), probe("cost"), choose)
        session = LocalDiscovery(store, fixture.cat, fixture.source, mock)
        eid = session.submit("compare", uuid4().hex).execution_id
        worker = DynamicWorkerRuntime(controller=session, store=store,
                                      settings=DynamicWorkerSettingsV1(enabled=True))
        run = worker.run(eid, question="compare", worker_id="brief-" + uuid4().hex)
        fixture.assertEqual(run.outcome, "completed")
        snap = store.snapshot(eid)
        fixture.assertEqual(len(snap.turns), 3)
        first = read_brief(session, eid, "compare")
        fixture.assertEqual(first["evidence_sha256"], snap.final_output["result_sha256"])
        fixture.assertIn("增加 40 USD", first["facts"][0]["text"])
        fixture.assertEqual(len({f["receipt"] for f in first["facts"]}), 2)
        fixture.assertEqual(first, read_brief(session, eid, "compare"))
        fixture.source.context = fixture.source.context.model_copy(update={"authorization_version": 99})
        with fixture.assertRaises(Stop):
            read_brief(session, eid, "compare")
        fixture.assertEqual(store.snapshot(eid), snap)
        print("PASS: two receipts, replay, digest, authorization change, unchanged journal")
    finally:
        fixture.doCleanups()
        DiscoveryDB.doClassCleanups()


if __name__ == "__main__":
    main()

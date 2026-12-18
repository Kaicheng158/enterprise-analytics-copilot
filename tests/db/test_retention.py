"""Adversarial checks in a fresh synthetic Workspace, separate from frozen L1."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import unittest
from unittest.mock import patch

from backend.product_facade.brief import TargetStore
from scripts.verify_history import create, project
from scripts.verify_regions import Client, counts, data, disposable, live


class RetentionRaceTests(unittest.TestCase):
    def test_direct_delete_rolls_back_on_fence_failure_and_blocks_late_binding(self):
        with disposable(retention=True) as h, live(h):
            owner = Client(h)
            pid = project(owner, "Fence")
            root = owner.upload(pid, data["sample"](0), "csv")
            parent = create(owner, root, "销售额环比")
            revision = root.split("/")[-2]
            status = "/product-api/v2/projects/" + pid + "/retention"
            path = status + "/" + revision
            body = dict(action="delete", confirm_revision=revision)
            service = h.app.state.retention
            revoke = service._on_invalidate

            def interrupt(*args):
                revoke(*args)
                raise RuntimeError("injected after revocation")

            with patch.object(service, "_on_invalidate", side_effect=interrupt) as hook:
                owner.call(path, body, expected=(404,))
                hook.assert_called_once()
            self.assertEqual(owner.call(status)["items"], [])
            self.assertEqual(owner.call(root + "/" + parent)["status"], "completed")
            self.assertEqual(service._blobs.object_count(), 2)
            entered, release = Event(), Event()
            bind = TargetStore._ensure_atomic_project_binding

            def delayed(*args, **kwargs):
                entered.set()
                if not release.wait(12):
                    raise TimeoutError("barrier")
                return bind(*args, **kwargs)

            with patch.object(TargetStore, "_ensure_atomic_project_binding", delayed), \
                    ThreadPoolExecutor(1) as pool:
                request = pool.submit(owner.call, root, {"question": "销售额环比"}, expected=(404, 409))
                try:
                    self.assertTrue(entered.wait(10))
                    self.assertEqual(owner.call(path, body)["items"][0]["state"], "deleted")
                finally:
                    release.set()
                self.assertNotIn("task_id", request.result())
            counts(h, 1)
            self.assertEqual(service._blobs.object_count(), 0)
            with h.connections() as connection:
                self.assertEqual(connection.execute(
                    "SELECT state FROM product_auth.project_task_bindings"
                ).fetchall(), [("revoked",)])
                self.assertEqual(connection.execute(
                    "SELECT used_bytes FROM dataset_store.projects WHERE project_id=%s", (pid,)
                ).fetchone(), (0,))

"""Preflight the second UAT profile in its own disposable app before human use."""
from http.client import HTTPConnection
import json
import unittest
from uuid import uuid4

from scripts.region_demo import disposable, ROUND_TWO_ORIGIN
from scripts.uat_round_two import samples, PORT
from scripts.verify_monthly_brief import local_server
from scripts.verify_regions import counts


class RoundTwoTests(unittest.TestCase):
    def test_isolated_files_and_session(self):
        with disposable(retention=True, round_two=True) as h, samples() as folder, local_server(h, PORT):
            def call(path, body=None, expected=200, **headers):
                conn = HTTPConnection("127.0.0.1", PORT, timeout=20)
                try:
                    sending = body is not None
                    values = {"Origin": ROUND_TWO_ORIGIN, "Content-Type": "application/json",
                              "Idempotency-Key": str(uuid4()), **auth, **headers}
                    conn.request("POST" if sending else "GET", path,
                                 json.dumps(body) if isinstance(body, dict) else body, values)
                    res = conn.getresponse()
                    self.assertEqual(res.status, expected)
                    cookie = res.getheader("Set-Cookie")
                    if cookie:
                        self.assertTrue(cookie.startswith("eac_round_two="))
                        auth["Cookie"] = cookie.split(";")[0]
                    return json.loads(res.read())
                finally:
                    conn.close()

            auth = {}
            config = call("/product-api/config")
            self.assertTrue(config["retention"] and config["monthly_brief"] and not config["public_access"])
            auth["X-CSRF-Token"] = call("/auth-api/register", h.registration("sample@example.com"), 201)["csrf_token"]
            for fmt in ("csv", "xlsx"):
                project = call("/product-api/v2/projects", {
                    "contract_version": "create-private-project-v2", "name": "Preflight " + fmt,
                }, 201)["project_id"]
                root = f"/product-api/v2/projects/{project}"
                self.assertEqual(call(root + "/retention"), {"items": []})
                for version in (1, 2):
                    source = folder / f"v{version}" / ("sales." + fmt)
                    value = call(root + "/datasets", source.read_bytes(), 201, **{
                        "Content-Type": "text/csv" if fmt == "csv" else
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        "X-Dataset-Metadata": h.metadata(filename=source.name),
                    })
                    self.assertEqual(value["revision_number"], version)
                    url = root + "/datasets/" + value["dataset_revision_id"]
                    self.assertEqual(call(url + "/preview")["tables"][0]["total_rows"], 72)
                    # The signed analysis endpoints must accept this fresh revision.
                    self.assertEqual(call(url + "/briefs/history")["items"], [])
            counts(h, 0)

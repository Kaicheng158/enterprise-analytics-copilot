"""Synthetic prepared Studio imports. Never access a profile, database or model."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException

from backend.local_tables import decision_scope, preview, routes, worker
from scripts.verify_table_brief import workbook


class ItemReplayTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        profile = SimpleNamespace(root=Path(temp.name), signing="synthetic-only")
        self.project, self.uid = uuid4(), uuid4()
        self.user = SimpleNamespace(user_id=uuid4(), session_id=uuid4())
        self.grant = SimpleNamespace(authorization_version=1)
        app = FastAPI()
        ds = SimpleNamespace(get_project=lambda *_: self.grant)
        with patch("backend.product_facade.studio_profile.profile_port", return_value=18854):
            routes.mount(app, ds, "session", lambda *_: self.user, lambda *_: self.user, profile)
        for close in app.router.on_shutdown:
            self.addCleanup(close)
        self.api = {r.name: r.endpoint for r in app.routes}
        self.folder = profile.root / "tables" / self.uid.hex
        self.folder.mkdir(mode=0o700)

    def prepare(self, fmt="csv", legacy=True):
        header = ["Date", "Product", "Quantity", "UnitPrice"]
        rows = [header, *[["2026-01-02", f"P{i}", i, i + 10] for i in range(1, 251)],
                *[["2026-01-03", f"P{i}", -i, 1] for i in range(1, 251)]]
        rows.extend([rows[240], ["2026-01-03", "Incomplete", "", 1000]])
        self.path = self.folder / ("input." + fmt)
        if fmt == "xlsx":
            workbook(self.path, [[header, ["2026-01-02", "NotSelected", 999999, 10]], rows])
        else:
            with self.path.open("w", newline="", encoding="utf-8") as out:
                csv.writer(out).writerows(rows)
        owner = sha256(f"1/{self.project}/{self.user.user_id}/workspace".encode()).hexdigest()
        routes.write(self.folder / "meta", dict(owner=owner, until=time.time() + 3600,
                     format=fmt, prepare=True, digest=sha256(self.path.read_bytes()).hexdigest()))
        routes.write(self.folder / "selection", [1] if fmt == "xlsx" else [0])
        worker.run(self.folder)
        state = routes.load(self.folder / "progress")
        routes.write(self.folder / "decision", dict(ticket=state["ticket"], duplicates="remove", incomplete="exclude"))
        worker.run(self.folder)
        state = routes.load(self.folder / "progress")
        self.assertEqual((state["stage"], state["rows"]), ("ready", 500))
        if legacy:
            source = routes.load(self.folder / "report")
            source["item_tail"] = {}
            source["panels"] = [p for p in source["panels"] if p["metric"] != "units"]
            for panel in source["panels"]:
                panel.pop("ranking", None)
            routes.write(self.folder / "report", source)
            state["checksum"] = sha256((self.folder / "report").read_bytes()).hexdigest()
            routes.write(self.folder / "progress", state)

    def ask(self, text="哪个产品销量最低？", parent=None):
        return self.api["ask"](self.project, self.uid, routes.Question(text=text, previous=parent))

    def denied(self, status):
        with self.assertRaises(HTTPException) as caught:
            self.ask()
        self.assertEqual(caught.exception.status_code, status)

    def test_full_replay_after_exclusions_and_signed_followup(self):
        self.prepare("xlsx")
        saved = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with patch.object(routes, "isolated_page", wraps=preview.isolated_page) as scans:
            first = self.ask("哪款商品收益最好？推荐继续销售哪款？")
            self.assertEqual(first["rows"], 500)
            panel = first["panels"][0]
            self.assertEqual((panel["metric"], panel["groups"], len(panel["rows"])), ("net", 250, 10))
            self.assertEqual(panel["rows"][0][:2], ["P250", "64750.00"])
            self.assertIn("500/502", str(first["ranking_limits"]))
            self.assertNotIn("NotSelected", str(first))
            self.assertNotIn("item_tail", str(first))
            self.user.session_id = uuid4()
            second = self.ask(parent=first["turn"])
            self.assertEqual(second["panels"][0]["rows"][0][0], "P1")
            self.assertEqual(second["panels"][0]["metric"], "units")
            self.assertEqual([c.kwargs.get("verify_only", False) for c in scans.call_args_list], [False, True])
            third = self.ask("排除它呢？", parent=second["turn"])
            self.assertEqual(third["panels"][0]["rows"][0][0], "P2")
            self.assertEqual(third["rows"], 498)
            self.assertEqual(scans.call_args.kwargs["restrictions"], {"item": ["exclude", "P1"]})
        self.assertEqual({p.name: p.read_bytes() for p in self.folder.iterdir() if p.name != "turns"}, saved)
        self.assertEqual(self.api["history"](self.project, self.uid, first["turn"])["reply"], first)
        keys = [r["turn"] for r in (first, second, third)]
        self.assertTrue(self.api["presentation"](self.project, self.uid, routes.Snapshot(keys=keys))["payload"])

    def test_cached_digest_permissions_and_expiry_are_rechecked(self):
        self.prepare()
        self.ask()
        original = (self.folder / "turns").read_bytes()
        owner = self.user.user_id
        with patch.object(routes, "investigate_brief", side_effect=AssertionError):
            self.user.user_id = uuid4()
            self.denied(404)
            self.user.user_id = owner
            self.grant.authorization_version += 1
            self.denied(404)
            self.grant.authorization_version -= 1
            self.path.write_bytes(self.path.read_bytes().replace(b"P250", b"P251"))
            self.denied(409)
            meta = routes.load(self.folder / "meta")
            routes.write(self.folder / "meta", dict(meta, until=0))
            self.denied(404)
        self.assertEqual((self.folder / "turns").read_bytes(), original)

    def test_new_filters_keep_the_legacy_catalog_hot(self):
        self.prepare()
        with patch.object(routes, "isolated_page", wraps=preview.isolated_page) as scans:
            for product in ("P5", "P7", "P5"):
                result = self.ask(f"只看 {product} 的销量", parent=self.ask()["turn"])
                self.assertEqual(result["rows"], 2)
                self.assertEqual(result["panels"][0]["rows"][0][0], product)
            full = [c for c in scans.call_args_list if not c.kwargs["restrictions"]]
            self.assertEqual(sum(not c.kwargs.get("verify_only") for c in full), 1)
            self.assertEqual(len([c for c in scans.call_args_list if c.kwargs["restrictions"]]), 3)

    def test_signed_parent_from_before_the_upgrade_still_opens_and_branches(self):
        self.prepare()
        # Before recovery was added, an explicitly scoped query on a known
        # top-ten label was already possible. Have the original route sign it.
        with patch.object(routes, "oversized_items", return_value=False):
            old = self.ask("商品 P250 的净销售额")
        self.assertEqual(old["rows"], 2)
        branch = self.ask("清除全部筛选，哪个产品销量最低？", parent=old["turn"])
        self.assertEqual(branch["rows"], 500)
        self.assertEqual(branch["panels"][0]["rows"][0][0], "P1")
        self.assertEqual(self.api["history"](self.project, self.uid, old["turn"])["reply"], old)
        self.assertTrue(self.api["presentation"](self.project, self.uid,
                        routes.Snapshot(keys=[old["turn"], branch["turn"]]))["payload"])

    def test_revoked_during_replay_or_mismatched_totals_do_not_reach_planner(self):
        self.prepare()

        def revoke(*args, **kwargs):
            result = preview.isolated_page(*args, **kwargs)
            self.grant.authorization_version += 1
            return result

        with patch.object(routes, "investigate_brief", side_effect=AssertionError):
            with patch.object(routes, "isolated_page", side_effect=revoke):
                self.denied(404)
            self.grant.authorization_version -= 1
            report = routes.load(self.folder / "report")
            report["panels"][0]["value"] = "0.00"
            routes.write(self.folder / "report", report)
            state = routes.load(self.folder / "progress")
            state["checksum"] = sha256((self.folder / "report").read_bytes()).hexdigest()
            routes.write(self.folder / "progress", state)
            self.denied(409)
        self.assertFalse((self.folder / "turns").exists())

    def test_new_import_needs_no_replay(self):
        self.prepare(legacy=False)
        with patch.object(routes, "isolated_page", side_effect=AssertionError):
            self.assertEqual(self.ask()["panels"][0]["rows"][0][0], "P1")

    def test_unicode_equivalence_survives_name_prefilter(self):
        source = dict(panels=[dict(by="item", rows=[["Silk"]])])
        for alias in ("ſilk", "SİLK", "Sılk", "SilK"):
            with self.subTest(alias=alias):
                self.assertEqual(decision_scope.bind(source, "only " + alias, None)[0], {"item": ["include", "Silk"]})

    def test_only_internal_scans_use_replay_budget(self):
        with patch.object(preview, "isolated_result") as run:
            for filters in ({}, {"item": ["include", "P1"]}):
                preview.isolated_page(None, restrictions=filters)
                self.assertEqual(run.call_args.args[-2:], (8 * 1024**2, 240))
            preview.isolated_page(None)
            self.assertEqual(run.call_args.args[-2:], (4 * 1024**2, 60))

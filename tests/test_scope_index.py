"""Prepared sales, two source formats and denied access. No real project or model."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from backend.local_tables import engine, preview, routes, scope_index, worker
from backend.local_tables.reader import Stop
from tests import test_item_replay as imports
from tests import test_streaming_import as streaming


class ScopedReplay(TestCase):
    def setUp(self):
        self.enterContext(patch.object(scope_index, "MIN_SOURCE_BYTES", 0))

    def prepare(self, fmt):
        base = imports.ItemReplayTests()
        self.addCleanup(base.doCleanups)
        base.setUp()
        base.prepare(fmt, legacy=False)
        report = routes.load(base.folder / "report")
        meta = routes.load(base.folder / "meta")
        prep = dict(sources=report["sources"], excluded=report["preparation"]["excluded"])
        args = dict(selected=routes.load(base.folder / "selection"), sheet=None, digest=meta["digest"],
                    until=meta["until"], preparation=prep)
        if "replay_digest" in report:
            prep.update(replay_owner=meta["owner"], replay_digest=report["replay_digest"])
        return base, args

    def test_filter_order_does_not_change_missing_evidence(self):
        from backend.local_tables.decision_scope import recalculate
        from tests.test_ranking_integrity import RankingIntegrity
        sample = RankingIntegrity()
        self.addCleanup(sample.doCleanups)
        for region in ("UK", "US"):
            path = sample.input([["2026-01-01", "UK", "A", 1, 10], ["2026-01-02", region, "", 1, 20]],
                                header=["Date", "Country", "Product", "Quantity", "UnitPrice"])
            source = dict(index=0, fields=dict(group=1, item=2), header=1, rows=2)
            prep = dict(sources=[source], excluded=[])
            rules = dict(group=["include", "UK"], item=["include", "A"])
            for query in (rules, dict(reversed(list(rules.items())))):
                with self.subTest(region=region, query=list(query)):
                    if region == "UK":
                        with self.assertRaisesRegex(Stop, "selection"):
                            recalculate(path, [0], prep, query)
                    else:
                        match = recalculate(path, [0], prep, query)
                        self.assertEqual(match["rows"], 1)
                        self.assertIn("10.00", [p["value"] for p in match["panels"]])

    def test_both_formats_and_parallel_readers_retain_exact_results(self):
        for fmt in ("xlsx", "csv"):
            with self.subTest(fmt=fmt), patch.object(scope_index, "_ROWS", 103):
                base, args = self.prepare(fmt)
                self.assertIn("replay_digest", args["preparation"])
                self.assertEqual((base.folder / scope_index.NAME).stat().st_mode & 0o777, 0o600)
                self.assertNotIn("replay_digest", routes.load(base.folder / "progress"))
                plan = {k: args["preparation"][k] for k in ("sources", "excluded")}
                filters = [{}, {"item": ["include", "P15", "P70"]},
                           {"period": ["2026-01", "2026-01"], "item": ["exclude", "P7"]}]
                def run(rule, setup=args):
                    return preview.build_page(base.path, restrictions=rule, **setup)
                expected = [run(q, dict(args, preparation=plan)) for q in filters]
                self.assertEqual([x["rows"] for x in expected], [500, 4, 498])
                with patch.object(engine, "tables", side_effect=AssertionError), ThreadPoolExecutor(3) as pool:
                    self.assertEqual(list(pool.map(run, filters)), expected)
                    for bad in ({"item": ["include", "absent"]}, {"item": ["*"]}, {"missing": []}):
                        with self.assertRaisesRegex(Stop, "selection"):
                            run(bad)

    def test_original_file_checked_and_mismatched_index_cannot_supply_rows(self):
        base, args = self.prepare("csv")
        cache = base.folder / scope_index.NAME
        prep = args["preparation"]
        raw = cache.read_bytes()
        self.assertTrue(scope_index.lookup(base.path, args["digest"], args["until"], prep))
        with patch.object(scope_index, "_rows", side_effect=AssertionError):
            for kwargs in (dict(until=0), dict(until=args["until"] + 1), dict(digest="bad"),
                           dict(preparation=dict(prep, excluded=[])),
                           dict(preparation=dict(prep, replay_owner="foreign")),
                           dict(preparation=dict(prep, sources=[dict(prep["sources"][0], index=1)]))):
                fields = dict(args, **kwargs)
                self.assertIsNone(scope_index.lookup(base.path, fields["digest"], fields["until"], fields["preparation"]))
            cache.write_bytes(b"bad" + raw[3:])
            result = preview.build_page(base.path, restrictions={"item": ["include", "P9"]}, **args)
            self.assertEqual(result["rows"], 2)
            cache.write_bytes(raw)
            cache.chmod(0o644)
            self.assertIsNone(scope_index.lookup(base.path, args["digest"], args["until"], prep))
            cache.chmod(0o600)
            base.path.write_bytes(base.path.read_bytes().replace(b"P20", b"P12"))
            with self.assertRaisesRegex(Stop, "changed"):
                preview.build_page(base.path, restrictions={}, **args)
            other = base.folder / "foreign"
            cache.rename(other)
            cache.symlink_to(other)
            self.assertIsNone(scope_index.lookup(base.path, args["digest"], args["until"], prep))

    def test_authorization_before_after_and_deletion(self):
        base, args = self.prepare("xlsx")
        query = "商品 P5 的净销售额"
        def replay(path, **kwargs):
            return json.dumps(preview.build_page(path, **kwargs)).encode()

        def revoke(path, **kwargs):
            reply = replay(path, **kwargs)
            base.grant.authorization_version += 1
            return reply

        with patch.object(engine, "tables", side_effect=AssertionError):
            with patch.object(routes, "isolated_page", side_effect=revoke):
                with self.assertRaises(HTTPException) as denied:
                    base.ask(query)
                self.assertEqual(denied.exception.status_code, 404)
                self.assertFalse((base.folder / "turns").exists())
            base.grant.authorization_version -= 1
            owner = base.user.user_id
            with patch.object(routes, "isolated_page", side_effect=replay):
                result = base.ask(query)
                self.assertEqual(result["rows"], 2)
                self.assertNotIn(args["preparation"]["replay_digest"], json.dumps(result))
                base.user.user_id = uuid4()
                with self.assertRaises(HTTPException) as denied:
                    base.ask(query)
                self.assertEqual(denied.exception.status_code, 404)
                base.user.user_id = owner
                base.api["remove"](base.project, base.uid)
                self.assertFalse(base.folder.exists())

    def test_expiry_sweeps_the_index_and_a_source_race_cannot_commit(self):
        base, args = self.prepare("csv")
        cache = base.folder / scope_index.NAME
        self.assertTrue(cache.exists())
        meta = routes.load(base.folder / "meta")
        routes.write(base.folder / "meta", dict(meta, until=0))
        self.assertFalse(base.api["recent"](base.project)["ids"])
        self.assertFalse(base.folder.exists())

        original = scope_index.Recorder.publish
        def swap(recorder, report):
            other = recorder.path.with_name("swapped.csv")
            other.write_bytes(recorder.path.read_bytes())
            other.replace(recorder.path)
            original(recorder, report)

        with patch.object(scope_index.Recorder, "publish", swap), self.assertRaisesRegex(Stop, "changed"):
            self.prepare("csv")

    def test_cap_missing_lease_and_conflicting_fees_leave_no_index(self):
        with patch.object(scope_index, "MAX_BYTES", 1):
            base, args = self.prepare("csv")
            self.assertFalse((base.folder / scope_index.NAME).exists())
            self.assertNotIn("replay_digest", args["preparation"])
            self.assertEqual(preview.build_page(base.path, restrictions={}, **args)["rows"], 500)
        for until, fee in ((0, False), (time.time() + 3600, True)):
            folder = Path(self.enterContext(TemporaryDirectory()))
            path = folder / "input.csv"
            extra = ",OrderFee,OrderNo" if fee else ""
            cells = ",10,X" if fee else ""
            path.write_text(f"Date,Product,Quantity,ListPrice,Discount,MaterialCost{extra}\n"
                            f"2026-01-01,A,1,20,0,5{cells}\n2026-01-02,B,1,10,0,2{cells}\n")
            worker.write(folder / "selection", [0])
            worker.write(folder / "meta", dict(owner="fake", digest=sha256(path.read_bytes()).hexdigest(),
                                              until=until, prepare=True, format="csv"))
            worker.run(folder)
            self.assertFalse((folder / scope_index.NAME).exists())
            self.assertNotIn("replay_digest", routes.load(folder / "report"))

    def test_fallback_never_closes_the_quality_scan_after_a_late_review(self):
        # Both cases stop the tentative aggregation after the index is full.
        # The remaining quality scan must still see the *other* issue and last sale.
        for fmt in ("csv", "xlsx"):
            for issues in ([streaming.A, streaming.MISSING], [streaming.MISSING, streaming.A]):
                with self.subTest(fmt=fmt, issues=issues), patch.multiple(scope_index, _ROWS=1, MAX_BYTES=1):
                    probe = streaming.StreamingImportTests()
                    self.addCleanup(probe.doCleanups)
                    probe.source(fmt, [streaming.SALES, streaming.A, streaming.B, *issues,
                                       ["2026-01-04", "Tail", 1, 5, 5]])
                    worker.write(probe.folder / "meta", dict(owner="synthetic", digest=probe.digest,
                                                            until=time.time() + 3600, prepare=True, format=fmt))
                    review = probe.process("review")
                    quality = review["quality"]
                    self.assertEqual((quality["total"], quality["duplicates"], quality["incomplete"]), (5, 1, 1))
                    report = probe.process("ready", ticket=review["ticket"], incomplete="exclude", duplicates="remove")
                    self.assertEqual(report["cells"], [["2026-01", "", {"sales": "55"}, 3]])
                    self.assertEqual(report["sources"][0]["end"], 6)
                    self.assertFalse((probe.folder / scope_index.NAME).exists())

    def test_interrupted_or_revoked_publication_cannot_commit_an_index(self):
        real_replace = scope_index.os.replace
        publish = scope_index.Recorder.publish

        def interrupt(src, dst):
            if Path(dst).name == scope_index.NAME:
                raise OSError("synthetic interrupted rename")
            return real_replace(src, dst)

        def revoke(recorder, report):
            worker.write(recorder.path.parent / "meta", dict(recorder.meta, until=0))
            publish(recorder, report)

        for reason in ("rename", "stale", "revoked"):
            with self.subTest(reason=reason):
                probe = streaming.StreamingImportTests()
                self.addCleanup(probe.doCleanups)
                probe.source("csv", [streaming.SALES, streaming.A, streaming.B])
                worker.write(probe.folder / "meta", dict(owner="synthetic", digest=probe.digest,
                                                        until=time.time() + 3600, prepare=True, format="csv"))
                partial = probe.folder / scope_index._PARTIAL
                if reason == "stale":
                    partial.write_bytes(b"prior interrupted writer")
                with patch.object(scope_index.os, "replace", interrupt if reason == "rename" else real_replace), \
                        patch.object(scope_index.Recorder, "publish", revoke if reason == "revoked" else publish):
                    report = probe.process("ready")
                self.assertEqual(report["rows"], 2)
                self.assertNotIn("replay_digest", report)
                self.assertFalse((probe.folder / scope_index.NAME).exists())
                if reason == "stale":
                    self.assertEqual(partial.read_bytes(), b"prior interrupted writer")
                else:
                    self.assertFalse(partial.exists())

    def test_cached_result_cannot_escape_expiry_during_verification(self):
        base, _ = self.prepare("csv")
        query = "商品 P5 的净销售额"

        def expire(path, **kwargs):
            result = preview.build_page(path, **kwargs)
            if kwargs.get("verify_only"):
                meta = routes.load(base.folder / "meta")
                routes.write(base.folder / "meta", dict(meta, until=0))
            return json.dumps(result).encode()

        with patch.object(routes, "isolated_page", side_effect=expire) as calls:
            self.assertEqual(base.ask(query)["rows"], 2)
            prior = (base.folder / "turns").read_bytes()
            with self.assertRaises(HTTPException) as denied:
                base.ask(query)
            self.assertEqual(denied.exception.status_code, 404)
            self.assertTrue(calls.call_args.kwargs["verify_only"])
            self.assertEqual((base.folder / "turns").read_bytes(), prior)
        self.assertEqual(base.api["recent"](base.project)["ids"], [])
        self.assertFalse(base.folder.exists())

    def test_noncontiguous_fields_blanks_duplicate_choices_and_review_privacy(self):
        for choice in ("keep", "remove"):
            probe = streaming.StreamingImportTests()
            self.addCleanup(probe.doCleanups)
            data = [["Notice"], ["Date", "Memo", "Product", "Sales"], [],
                    ["2026-01-01", "private memo", " A ", "12.05"],
                    ["2026-01-01", "private memo", " A ", "12.05"],
                    ["2026-01-01", "other", " A ", "12.05"], [], ["2026-01-12", "", "B", 5]]
            probe.source("xlsx", data)
            until = time.time() + 3600
            worker.write(probe.folder / "meta", dict(owner="fake", digest=probe.digest, until=until,
                                                    prepare=True, format="xlsx"))
            worker.run(probe.folder)
            state = routes.load(probe.folder / "progress")
            self.assertEqual(state["stage"], "review")
            self.assertFalse((probe.folder / scope_index.NAME).exists())
            worker.write(probe.folder / "decision", dict(ticket=state["ticket"], duplicates=choice))
            worker.run(probe.folder)
            result = routes.load(probe.folder / "report")
            prep = dict(sources=result["sources"], excluded=result["preparation"]["excluded"],
                        replay_owner="fake", replay_digest=result["replay_digest"])
            entries = list(scope_index.lookup(probe.file, probe.digest, until, prep))
            self.assertEqual([n for n, *_ in entries], [2, 4, 5, 6, 8] if choice == "keep" else [2, 4, 6, 8])
            self.assertNotIn("private memo", str(entries))
            args = dict(selected=[0], sheet=None, digest=probe.digest, until=until,
                        restrictions={"item": ["include", "A"]})
            self.assertEqual(preview.build_page(probe.file, preparation=prep, **args),
                             preview.build_page(probe.file, preparation=dict(prep, replay_digest=None), **args))

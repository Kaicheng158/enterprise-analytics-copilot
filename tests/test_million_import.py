"""Exactness and resource gates for large Studio imports. No remote calls."""
import asyncio
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import MagicMock, patch
from uuid import uuid4
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException

from backend.local_tables import clean_export, engine, preview, quality, reader, routes, worker
from backend.local_tables.import_index import Fingerprints, OrderIndex


class ImportIndexes(TestCase):
    def test_fingerprint_transition_keeps_whole_keys_and_source_decisions(self):
        same_prefix = [b"a"*31 + bytes([i]) for i in range(4)]
        index = Fingerprints()
        self.addCleanup(index.close)
        with patch.object(Fingerprints, "INLINE", 2):
            values = [index.repeated(t) for t in same_prefix + same_prefix]
            self.assertEqual(values, [False]*4 + [True]*4)
            self.assertEqual(index.db.execute("PRAGMA database_list").fetchall(), [(0, "main", "")])
            self.assertEqual(index.db.execute("PRAGMA temp_store").fetchone(), (2,))
            header = ["Date", "Product", "Sales"]
            rows = [["2026-01-01", v, "1"] for v in ("A", "B", "T\n\"产品", "A", " A ", "B")]
            source = [(n, row, set()) for n, row in enumerate([header, *rows], 1)]
            kept = list(quality.filtered(source, 0, {"duplicates"}))
            self.assertEqual([n for n, _, _ in kept], [1, 2, 3, 4, 6])
            for row in rows:
                expected = sha256(json.dumps(row, ensure_ascii=False).encode()).digest()
                self.assertEqual(quality._fingerprint(row + ["", ""]), expected)

    def test_order_index_preserves_unsorted_pairs_precision_and_owner_conflicts(self):
        index = OrderIndex()
        self.assertTrue(index.add("001", "u1", "A", Decimal("123.00000000000001001"), Decimal("1.2")))
        self.assertTrue(index.add("001", "u2", "A", Decimal("1.99"), Decimal(1)))
        self.assertTrue(index.add("1", "u1", "A", Decimal(2), Decimal(2)))
        self.assertTrue(index.add("001", "u3", "A", Decimal(3), Decimal(3)))
        self.assertFalse(index.add("001", "u1", "B", Decimal("0.001"), Decimal("2.4")))
        self.assertEqual(index.conflicts(), 1)
        self.assertEqual(index.frequency, Counter(u1=2, u2=1, u3=1))
        self.assertEqual(list(index.values()), [
            (Decimal("123.00100000000001001"), Decimal("3.6"), "B"),
            (Decimal("1.99"), Decimal(1), "A"), (Decimal(2), Decimal(2), "A"),
            (Decimal(3), Decimal(3), "A")])
        self.assertIsNone(index.db)

    def test_conflicting_buyers_and_cross_market_orders_withhold_only_breakdown(self):
        for buyers, markets, conflicts, orders in [
            (["A", "A", "A"], ["X", "Y", "X"], 0, 1),
            (["A", "B", "C"], ["X", "X", "X"], 1, 3),
        ]:
            with self.subTest(buyers=buyers):
                book = engine.Workbook()
                source = [["Date", "Product", "CustomerID", "Invoice", "Country", "Quantity", "UnitPrice"]]
                for buyer, market in zip(buyers, markets):
                    source.append(["2026-01-02", "A", buyer, "007", market, "1", "2.99"])
                book.add(0, "utf-8-sig", ((n, r, set()) for n, r in enumerate(source, 1)), prepared=True)
                report = book.finish(lambda *_: None)
                self.assertIsNone(report["order_groups"])
                self.assertEqual(report["issues"].get("order_conflict", 0), conflicts)
                lookup = {(p["metric"], p["by"]): p["value"] for p in report["panels"]}
                self.assertEqual(lookup["net", "item"], "8.97")
                self.assertEqual(Decimal(lookup["orders", "band"]), orders)
                self.assertEqual(Decimal(lookup["people", "frequency"]), orders)

    def test_invoice_cube_matches_individual_decimal_updates(self):
        original, grouped = engine.Cube(), engine.Cube()
        for value, name in [(1, "A"), (-1, "A"), (0, "B"), (357, "B"), (-1, "C"), (8, "B")]:
            units = Decimal(value)
            net = units * Decimal("1.2345678910")
            sale, loss = max(net, 0), max(-net, 0)
            shipped = units if units > 0 and sale else Decimal(0)
            for dim in ("month", "group", "item"):
                grouped.sale_line(dim, name, sale, loss, net, shipped)
                original.put("gross", dim, name, sale)
                original.put("returns", dim, name, loss)
                original.put("net", dim, name, net)
                original.put("return_pct", dim, name, loss * 100, sale)
                original.put("units", dim, name, shipped)
        self.assertEqual(grouped.buckets, original.buckets)
        self.assertEqual(grouped.rows(), original.rows())


class ScaleGuards(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.csv = self.root / "input.csv"

    def test_only_verified_csv_rows_increase_deadline(self):
        self.assertEqual(reader.MAX_ROWS, 3_000_000)
        self.assertEqual(reader.MAX_BYTES, 128*1024**2)
        self.assertEqual(reader.XLSX_ROWS, 1_048_576)
        for count, expected in [(1, 1), (750_000, 1), (750_001, 2), (1_500_001, 3), (2_250_001, 4),
                                (3_000_000, 4), (3_000_001, 1), (True, 1), ("3000000", 1), (None, 1)]:
            self.assertEqual(reader.work_units(count), expected)
        self.assertEqual(preview._replay_units(self.csv, {"offset": 2_999_999}), 1)
        prepared = {"preparation": {"sources": [{"end": 3_000_001}]}}
        self.assertEqual(preview._replay_units(self.csv, prepared), 4)
        self.assertEqual(preview._replay_units(self.csv.with_suffix(".xlsx"), prepared), 1)
        self.assertEqual(preview._replay_units(self.csv, dict(prepared, verify_only=True)), 1)
        worker.write(self.root / "progress", dict(stage="confirming", rows=2_000_000))
        self.assertEqual(routes._progress_units(self.root), 1)
        self.csv.touch()
        self.assertEqual(routes._progress_units(self.root), 3)
        for stage in ("queued", "choose", "failed"):
            worker.write(self.root / "progress", dict(stage=stage, rows=2_000_000))
            self.assertEqual(routes._progress_units(self.root), 1)

    def test_more_time_never_resets_elapsed_or_lifts_rss(self):
        self.csv.touch()
        with patch.object(worker.resource, "setrlimit") as cpu, patch.object(worker.signal, "alarm") as alarm, \
                patch.object(worker.time, "monotonic", side_effect=[0, 0, 130, 505]):
            clock = worker.ImportClock(self.root)
            clock.advance(750_000)
            clock.advance(755_000)
            clock.advance(850_000)
            clock.advance(2_255_000)
        self.assertEqual([args[0][1] for args in cpu.call_args_list], [(200, 800), (400, 800), (800, 800)])
        self.assertEqual([args[0][0] for args in alarm.call_args_list], [240, 350, 455])
        worker.write(self.root / "progress", dict(stage="scan", rows=755_000))
        for elapsed, rss, result in [(260, 1, None), (260, 768*1024+1, "import_memory"),
                                     (481, 1, "import_timeout")]:
            child = MagicMock()
            child.poll.side_effect = [None, None, None, 0]
            with patch.object(routes, "time") as timer, patch.object(routes, "worker_sample", return_value=rss):
                timer.monotonic.return_value = elapsed
                self.assertEqual(routes._monitor_import(child, 0, self.root), result)

    def test_excel_coordinate_limit_independent_of_csv(self):
        for row in (1_048_576, 1_048_577):
            data = BytesIO()
            with ZipFile(data, "w") as z:
                z.writestr("sheet", f'<worksheet><row r="{row}"/></worksheet>')
            with ZipFile(data) as z:
                if row == 1_048_576:
                    self.assertEqual(list(reader.cells(z, "sheet")), [(row, [])])
                else:
                    with self.assertRaisesRegex(reader.Stop, "limit"):
                        list(reader.cells(z, "sheet"))

    def test_excel_export_repeats_header_and_does_not_lose_or_duplicate_rows(self):
        for n in (0, 1, 2, 3, 4, 5, 7):
            data, header = BytesIO(), ["Product", "Sales"]
            body = [["00" + str(i), str(i)] for i in range(n)]
            rows = ((i, row, set()) for i, row in enumerate(body, 2))
            with patch.object(clean_export, "XLSX_ROWS", 3):
                clean_export.write_export(data, "xlsx", [("CSV", header, rows)])
            with ZipFile(data) as z:
                names = [name for name in z.namelist() if name.startswith("xl/worksheets/")]
                self.assertEqual(len(names), max(1, (n + 1) // 2))
                saved = []
                for name in names:
                    part = list(reader.records(z, name, {}, preserve=True))
                    self.assertEqual(part[0], (1, header, set()))
                    self.assertLessEqual(len(part), 3)
                    saved.extend(row for _, row, _ in part[1:])
                self.assertEqual(saved, body)
        with patch.object(clean_export, "XLSX_ROWS", 3), patch.object(clean_export, "MAX_ROWS", 5):
            with self.assertRaisesRegex(reader.Stop, "limit"):
                clean_export.write_export(BytesIO(), "xlsx", [("CSV", header, [(i, v, set()) for i, v in enumerate(body)])])


class UploadCapacity(IsolatedAsyncioTestCase):
    async def test_streaming_quota_counts_durable_and_pending_across_owners(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        app = FastAPI()
        projects = [uuid4(), uuid4()]
        owners = [SimpleNamespace(user_id=uuid4(), session_id=uuid4()) for _ in projects]
        user = lambda token, *_: owners[token]
        store = SimpleNamespace(get_project=lambda *_: SimpleNamespace(authorization_version=1))
        with patch("backend.product_facade.studio_profile.profile_port", return_value=8846):
            routes.mount(app, store, "test", user, user, SimpleNamespace(root=root))
        self.addCleanup(app.router.on_shutdown[-1])
        api = {r.name: r.endpoint for r in app.routes}
        previous = root / "tables" / uuid4().hex
        previous.mkdir()
        (previous / "input.xlsx").write_bytes(b"1234567")
        started, release = asyncio.Event(), asyncio.Event()

        def send(owner, uid, block, pause=False):
            async def stream():
                yield block
                if pause:
                    started.set()
                    await release.wait()
            return api["stage"](projects[owner], uid, "csv", SimpleNamespace(stream=stream), owner, "")

        with patch.object(routes, "MAX_SOURCE_BYTES", 20), patch.object(routes, "process"):
            left, right, retry = uuid4(), uuid4(), uuid4()
            first = asyncio.create_task(send(0, left, b"12345678", True))
            await asyncio.wait_for(started.wait(), timeout=3)
            try:
                with self.assertRaises(HTTPException) as error:
                    await send(1, right, b"123456")
                self.assertEqual((error.exception.status_code, error.exception.detail), (413, "quota"))
                self.assertFalse((root / "tables" / right.hex).exists())
                self.assertEqual(await send(1, right, b"12345"), {"id": str(right)})
            finally:
                release.set()
            self.assertEqual(await first, {"id": str(left)})
            app.router.on_shutdown[-1]()
            with self.assertRaises(HTTPException) as error:
                await send(0, retry, b"x")
            self.assertEqual((error.exception.status_code, error.exception.detail), (413, "quota"))
            self.assertEqual(api["recent"](projects[0], 0)["ids"], [str(left)])
            self.assertEqual(api["recent"](projects[1], 1)["ids"], [str(right)])
            with self.assertRaises(HTTPException) as denied:
                api["get"](projects[1], left, 1)
            self.assertEqual(denied.exception.status_code, 404)

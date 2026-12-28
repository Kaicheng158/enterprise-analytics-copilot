"""Synthetic checks for internal, server-authorized weekly snapshot material."""
import base64
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import operating_import as op
from backend.local_tables.preview import _communicate
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook
from tests.test_import_adversity import select, digest


DAILY = ["Date", "Product", "Quantity", "SalesAmount", "RefundAmount", "NetVariableCost", "RecordID"]
TRANSACTIONS = ["InvoiceDate", "StockCode", "Quantity", "UnitPrice"]
KEY = "1a"*32


def records(n):
    for day in range(5,26):
        for k in range(n):
            yield [f"2026-01-{day:02d}", f"P{k:03d}", 2 if k else (100 if 12 <= day < 19 else 1),
                   100, 0, 11, f"secret-{day}-{k}"]


class RollingSales(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="eac-weekly-projection-")
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def source(self, rows, ext="csv"):
        path = self.directory / ("sheet." + ext)
        if ext == "xlsx":
            workbook(path,[rows])
        else:
            with path.open("w", newline="", encoding="utf-8") as target:
                csv.writer(target).writerows(rows)
        return path

    def read(self, path, baseline=None, *, net=False, **options):
        choices = dict(select(path), period="recent", basis="net" if net else "gross")
        rolling = dict(key=KEY, watch=[], prior="")
        if baseline is not None:
            choices.update(period="single",through="2026-01-25")
            rolling.update(watch=baseline["watch"], prior=baseline["ids"])
        return op.read(path,digest(path),choices,rolling=dict(rolling,**options))

    def test_full_three_weeks_same_sheet_tracks_later_winner_even_outside_top_twenty(self):
        for ext in ("csv","xlsx"):
            with self.subTest(ext=ext):
                path = self.source([DAILY,*records(225)],ext)
                doc = self.read(path)
                state = doc["rolling"]
                self.assertTrue(state["complete"] and state["hasId"])
                self.assertEqual(len(base64.b64decode(state["ids"])),225*14*16)
                self.assertNotIn("secret-",json.dumps(state))
                self.assertNotIn(KEY,json.dumps(doc))
                self.assertEqual(state["watch"],["P000","P001","P002"])
                third = self.read(path,state)
                self.assertNotIn("P000", {r["sku"] for r in third["report"]["products"]})
                self.assertEqual(third["rolling"]["ids"],"")
                self.assertEqual(len(set(state["coverage"]+third["rolling"]["coverage"])),1)
                series = [r for r in state["watched"]+third["rolling"]["watched"] if r["sku"] == "P000"]
                self.assertEqual([r["qty"] for r in series],[7,700,7])
                self.assertEqual([r["contribution"] for r in series],[62300]*3)
                self.assertTrue(all(r["days"] == r["rowCount"] == 7 for r in series))

    def test_reuse_across_attachments_rejected_and_private_index_uses_project_key(self):
        rows = list(records(3))
        first = self.source([DAILY,*rows[:42]])
        state = self.read(first)["rolling"]
        second_key = self.read(first,key="b0"*32)["rolling"]
        self.assertNotEqual(state["ids"], second_key["ids"])
        self.assertEqual(state["fingerprint"],second_key["fingerprint"])
        third = rows[42:]
        third[-1][-1] = rows[0][-1]
        failed = self.read(self.source([DAILY,*third]),state)
        self.assertEqual(failed["gaps"],[["products","G22","duplicate"]])
        self.assertFalse(failed["report"]["summary"]["products"]["weeks"])
        self.assertNotIn("rolling",failed)
        third[-1][-1] = "new"
        third[9][5] = ""
        gap = self.read(self.source([DAILY,*third]),state)
        self.assertIn(["products","F11","missing"],gap["gaps"])
        self.assertIsNone(gap["rolling"]["watched"][0]["contribution"])
        third[9][5] = 11
        repaired = self.read(self.source([DAILY,*third]),state)
        self.assertEqual(repaired["rolling"]["watched"][0]["contribution"],62300)

    def test_duplicate_in_final_index_chunk_blocks_review(self):
        rows = list(records(225))
        baseline = self.read(self.source([DAILY,*rows]))["rolling"]
        self.assertGreater(len(baseline["ids"]),65536)
        rows[-1][-1] = rows[14*225-1][-1]
        third = self.read(self.source([DAILY,*rows]),baseline)
        self.assertNotIn("rolling",third)
        self.assertEqual(third["gaps"],[["products",f"G{len(rows)+1}","duplicate"]])

    def test_changes_below_visible_cutoff_affect_fingerprint_and_cohort_changes_are_visible(self):
        rows = list(records(102))
        path = self.source([DAILY,*rows])
        first = self.read(path)
        hidden = next(row for row in rows if row[1] == "P101")
        hidden[5] = 0
        updated = self.read(self.source([DAILY,*rows]))
        self.assertEqual(first["report"]["products"],updated["report"]["products"])
        self.assertNotEqual(first["rolling"]["fingerprint"],updated["rolling"]["fingerprint"])
        self.assertEqual(first["rolling"]["coverage"],updated["rolling"]["coverage"])
        for row in rows:
            if row[0] >= "2026-01-19" and row[1] == "P000":
                row[1] = "P-new"
        third = self.read(self.source([DAILY,*rows]),first["rolling"])["rolling"]
        self.assertNotEqual(first["rolling"]["coverage"][0],third["coverage"][0])
        self.assertNotIn("P000",[r["sku"] for r in third["watched"]])
        incomplete = self.read(self.source([DAILY,*rows[:-1]]),first["rolling"])
        self.assertFalse(incomplete["rolling"]["complete"])
        self.assertIn(["products","","coverage"],incomplete["gaps"])

    def test_no_line_id_no_imputed_transaction_cost_or_unobserved_days(self):
        rows = [[f"2026-01-{n:02d}", "A" if n < 19 else "B", 1, 2] for n in range(5,26)]
        path = self.source([TRANSACTIONS,*rows[:-1],["2026-01-10","A",-1,2]])
        first = self.read(path,net=True)["rolling"]
        self.assertEqual(first["ids"],"")
        self.assertFalse(first["hasId"])
        self.assertTrue(first["complete"])
        self.assertEqual([r["net"] for r in first["watched"]],[1200,1400])
        self.assertEqual([r["contribution"] for r in first["watched"]],[None,None])
        third = self.read(path,first,net=True)["rolling"]
        self.assertFalse(third["complete"])
        self.assertFalse(third["watched"])

    def test_internal_channel_separate_from_choices_and_fails_closed(self):
        path = self.source([DAILY,*records(1)])
        choices = dict(select(path),period="recent")
        self.assertNotIn("rolling",op.read(path,digest(path),choices))
        with self.assertRaisesRegex(Stop,"confirm"):
            op.read(path,digest(path),dict(choices,rolling=dict(key=KEY,watch=[],prior="")))
        for kwargs in (dict(key="bad"),dict(watch=["A","A"]),dict(watch=["a"]*61),dict(prior="unexpected")):
            doc = self.read(path,**kwargs)
            self.assertNotIn("rolling",doc)
            self.assertEqual(doc["gaps"],[["products","","confirm"]])
        state = self.read(path)["rolling"]
        for prior in ("", "bad!", "AAAA", state["ids"]*2):
            doc = self.read(path,state,prior=prior)
            self.assertNotIn("rolling",doc)
            self.assertEqual(doc["gaps"],[["products","","confirm"]])


class RollingTransport(TestCase):
    def reader(self, delay):
        command = ("import sys,time; time.sleep(" + str(delay) + "); "
                   "print(len(sys.stdin.buffer.read()),flush=True)")
        return subprocess.Popen([sys.executable, "-B", "-c", command],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def test_slow_reader_receives_input_after_multiple_supervisor_polls(self):
        source = b"x" * (4*1024**2)
        with self.reader(0.65) as child:
            out = _communicate(child,source,monotonic(),10,512)
        self.assertEqual(int(out),len(source))
        self.assertEqual(child.returncode,0)

    def test_timeout_or_missing_memory_sample_reaps_worker_despite_blocked_write(self):
        for timeout, sample in ((0.1, 512), (3, None), (3, 512*1024+1)):
            with self.subTest(timeout=timeout,sample=sample), self.reader(10) as child, \
                    patch("backend.local_tables.preview.sys.platform","darwin"), \
                    patch("backend.local_tables.preview.preview_sample",return_value=sample) as monitor:
                with self.assertRaisesRegex(Stop,"resource"):
                    _communicate(child,b"x" * (4*1024**2),monotonic(),timeout,512)
                self.assertIsNotNone(child.poll())
                if timeout == 3:
                    monitor.assert_called_once_with(child)

"""Synthetic raw preview. Exercise the real isolated parser without any provider or profile."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException

from backend.local_tables import preview, routes, worker
from scripts.verify_table_brief import workbook


class PreviewTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project, self.uid = uuid4(), uuid4()
        self.user = SimpleNamespace(user_id=uuid4(), session_id=uuid4())
        self.grant = SimpleNamespace(authorization_version=1)
        self.app = FastAPI()
        ds = SimpleNamespace(get_project=lambda *_: self.grant)
        with patch("backend.product_facade.studio_profile.profile_port", return_value=8846):
            routes.mount(self.app, ds, "test", lambda *_: self.user, lambda *_: self.user,
                         SimpleNamespace(root=self.root))
        self.addCleanup(self.app.router.on_shutdown[-1])
        self.api = {r.name: r.endpoint for r in self.app.routes}
        self.folder = self.root / "tables" / self.uid.hex
        self.folder.mkdir()
        self.csv = self.folder / "input.csv"

    def prepare(self, source, selected=(0,)):
        owner = hashlib.sha256(
            f"1/{self.project}/{self.user.user_id}/workspace".encode()
        ).hexdigest()
        routes.write(self.folder / "meta", dict(
            format=source.suffix[1:], owner=owner, until=time.time() + 3600,
            digest=hashlib.sha256(source.read_bytes()).hexdigest(), prepare=True,
        ))
        if selected:
            routes.write(self.folder / "selection", list(selected))
        routes.write(self.folder / "progress", dict(
            stage="ready" if selected else "choose", basis=worker.BASIS,
        ))

    def get(self, **options):
        answer = self.api["preview"](self.project, self.uid, **options)
        self.assertEqual(answer.headers["cache-control"], "no-store")
        self.assertEqual(answer.media_type, "application/json")
        return json.loads(answer.body)

    def denied(self, status, **options):
        with self.assertRaises(HTTPException) as caught:
            self.get(**options)
        self.assertEqual(caught.exception.status_code, status)

    def test_original_rows_visible_before_and_after_cleaning(self):
        self.csv.write_bytes(
            b"Date,Item,Revenue\r\n2024-01-01,  A  ,12\r\n2024-01-01,  A  ,12\r\n"
            b"2024-01-02,B,\r\n\r\n"
        )
        self.prepare(self.csv)
        worker.run(self.folder)
        state = self.api["get"](self.project, self.uid)
        self.assertEqual(state["stage"], "review")
        before = self.get()
        self.assertEqual(before["rows"], [
            ["Date", "Item", "Revenue"], ["2024-01-01", "  A  ", "12"],
            ["2024-01-01", "  A  ", "12"], ["2024-01-02", "B", ""], ["", "", ""],
        ])
        routes.write(self.folder / "decision", dict(
            ticket=state["ticket"], duplicates="remove", incomplete="exclude"
        ))
        worker.run(self.folder)
        state = self.api["get"](self.project, self.uid)
        self.assertEqual((state["stage"], state["rows"]), ("ready", 1))
        snapshot = {f.name: f.read_bytes() for f in self.folder.iterdir()}
        self.assertEqual(self.get(), before)
        self.assertEqual(self.get(offset=2, limit=2, column=1)["rows"], [["  A  ", "12"], ["B", ""]])
        self.assertEqual(snapshot, {f.name: f.read_bytes() for f in self.folder.iterdir()})

    def test_annotated_rich_text_is_identical_in_discovery_preview_and_export(self):
        from backend.local_tables.discovery import discover
        from backend.local_tables.reader import catalog

        path = self.folder / "input.xlsx"
        workbook(path, [[["Date", "Item", "Revenue"], ["2026-01-05", "商品", "10"]]])
        with ZipFile(path) as z:
            parts = {name: z.read(name) for name in z.namelist()}
        sheet = "xl/worksheets/t1.xml"
        xml = parts[sheet].decode()
        xml = xml.replace('<c r="C1" t="inlineStr"><is><t>Revenue</t></is></c>', '<c r="C1" t="s"><v>0</v></c>')
        xml = xml.replace("<t>商品</t>", '<t>商品</t><rPh sb="0" eb="2"><t>shangpin</t></rPh>')
        xml = xml.replace("<t>10</t>", '<r><t>1</t></r><r><t>0</t></r><rPh sb="0" eb="2"><t>0</t></rPh>')
        parts[sheet] = xml
        parts["xl/sharedStrings.xml"] = '<sst><si><t>Revenue</t><rPh sb="0" eb="7"><t>read</t></rPh></si></sst>'
        with ZipFile(path, "w") as z:
            for name, data in parts.items():
                z.writestr(name, data)
        self.assertEqual(discover(path, catalog(path))[0]["kind"], "recommended")
        self.prepare(path)
        worker.run(self.folder)
        data = [["Date", "Item", "Revenue"], ["2026-01-05", "商品", "10"]]
        self.assertEqual(self.get()["rows"], data)
        self.assertEqual(self.get(view="cleaned")["rows"], data[1:])
        csv = self.api["cleaned_csv"](self.project, self.uid, 0).body.decode("utf-8-sig")
        self.assertIn('"商品","10"', csv)
        self.assertNotIn("read", csv)

    def test_sparse_xlsx_shared_strings_cached_formula_and_empty_sheet(self):
        path = self.folder / "input.xlsx"
        workbook(path, [[], [["discard"]]])
        with ZipFile(path) as z:
            data = {k: z.read(k) for k in z.namelist()}
        data["xl/worksheets/t2.xml"] = (
            '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>1</v></c></row>'
            '<row r="3"><c r="B3"><f>2+5</f><v>11</v></c><c r="C3"><f>NOW()</f></c>'
            '<c r="D3" t="e"><v>#N/A</v></c></row></sheetData></worksheet>'
        )
        data["xl/sharedStrings.xml"] = (
            '<sst><si><t>unused</t></si><si><r><t>中文</t></r><r><t> 世界</t></r></si></sst>'
        )
        with ZipFile(path, "w") as z:
            for key, val in data.items():
                z.writestr(key, val)
        self.prepare(path, ())
        empty = self.get()
        self.assertEqual((empty["sheet"], empty["rows"], empty["selected"]), (0, [], []))
        self.prepare(path, [1])
        page = self.get()
        self.assertEqual(page["sheet"], 1)
        self.assertEqual(page["selected"], [1])
        self.assertEqual(page["sheets"], [dict(index=0, name="Facts1"), dict(index=1, name="Facts2")])
        self.assertEqual(page["rows"], [
            ["中文 世界", "", "", ""], ["", "", "", ""], ["", "11", "", "#N/A"],
        ])
        last = self.get(sheet=1, offset=2, column=1)
        self.assertEqual(last["formulas"], [[2, 1], [2, 2]])
        self.assertEqual(last["rows"], [["11", "", "#N/A"]])
        self.assertEqual((last["total_rows"], last["total_columns"]), (3, 4))
        self.denied(422, sheet=2)

    def test_missing_changed_revoked_foreign_or_expired_cannot_read(self):
        self.csv.write_text("col\nprivate-value\n")
        self.prepare(self.csv)
        self.user.session_id = uuid4()
        self.assertEqual(self.get()["rows"][-1], ["private-value"])
        owner, project = self.user.user_id, self.project
        with patch.object(routes, "isolated_page", side_effect=AssertionError):
            self.user.user_id = uuid4()
            self.denied(404)
            self.user.user_id = owner
            self.project = uuid4()
            self.denied(404)
            self.project = project
            self.grant.authorization_version += 1
            self.denied(404)
            self.grant.authorization_version -= 1
        self.csv.write_text("changed\n")
        self.denied(409)
        self.csv.unlink()
        self.denied(409)
        meta = routes.load(self.folder / "meta")
        routes.write(self.folder / "meta", dict(meta, until=0))
        self.denied(404)

    def test_recheck_revoked_or_deleted_during_preview_and_release_slot(self):
        self.csv.write_text("x\ny\n")
        self.prepare(self.csv)

        def revoke(*_, **kwargs):
            self.denied(409)
            self.grant.authorization_version += 1
            return b'{"rows":[["private"]]}'

        with patch.object(routes, "isolated_page", side_effect=revoke):
            self.denied(404)
        self.grant.authorization_version -= 1
        self.assertEqual(self.get()["rows"], [["x"], ["y"]])

        def remove(*_, **kwargs):
            self.api["remove"](self.project, self.uid)
            return b'{"rows":[["private"]]}'

        with patch.object(routes, "isolated_page", side_effect=remove):
            self.denied(404)

    def test_page_bounds_encoding_and_closed_errors(self):
        self.csv.write_bytes(b'Col1,Col2\n"\xe9,\n!",=1+1\n')
        self.prepare(self.csv)
        self.assertEqual(self.get()["rows"][1], ["é,\n!", "=1+1"])
        for params in (dict(offset=2), dict(column=2), dict(limit=51), dict(limit=0), dict(sheet=-1)):
            with self.subTest(params=params):
                self.denied(422, **params)
        self.csv.write_text('col\n"unfinished\n')
        self.prepare(self.csv)
        self.denied(422)
        self.csv.write_text(((",".join(["x" * 4096] * 64)) + "\n") * 17)
        self.prepare(self.csv)
        self.denied(413)
        self.assertEqual(len(self.get(limit=1)["rows"][0][0]), 4096)
        with patch.object(preview.subprocess, "Popen", side_effect=OSError("private path")):
            self.denied(503)

    def test_prepared_pages_keep_header_source_positions_and_full_sheet(self):
        import csv
        import io

        self.csv.write_text(
            "Title\n\n  Date ,Item,Revenue,Reference\n\n"
            + "".join(f"2024-01-01,  A{i}  ,12,  00{i} \n" for i in range(53))
            + "2024-01-02,B,15\n"
        )
        self.prepare(self.csv)
        worker.run(self.folder)
        page = self.get(view="cleaned", limit=3, offset=51, column=1)
        self.assertEqual(page["headers"], ["Item", "Revenue", "Reference"])
        self.assertEqual(page["source_rows"], [56, 57, 58])
        self.assertEqual(page["rows"], [["A51", "12", "0051"], ["A52", "12", "0052"], ["B", "15", ""]])
        self.assertEqual((page["total_rows"], page["total_columns"]), (54, 4))
        self.denied(422, view="cleaned", offset=54)
        self.denied(422, view="cleaned", sheet=1)
        answer = self.api["cleaned_csv"](self.project, self.uid, 0)
        records = list(csv.reader(io.StringIO(answer.body.decode("utf-8-sig"))))
        self.assertEqual(len(records), 55)
        self.assertEqual(records[0], ["Date", "Item", "Revenue", "Reference"])
        self.assertEqual([row[1:] for row in records[-3:]], page["rows"])
        self.assertEqual(self.get()["rows"][4][1], "  A0  ")

    def test_cached_formula_output_after_cleaning(self):
        import io

        path = self.folder / "input.xlsx"
        workbook(path, [[["Date", "Item", "Revenue"], ["2024-01-01", "A", "12"]]])
        with ZipFile(path) as z:
            parts = {k: z.read(k) for k in z.namelist()}
        parts["xl/worksheets/t1.xml"] = (
            '<worksheet><sheetData><row r="2"><c r="A2" t="str"><v>Date</v></c>'
            '<c r="B2" t="str"><v>Item</v></c><c r="C2" t="str"><v>Revenue</v></c></row>'
            '<row r="4"><c r="A4" t="str"><v>2024-01-01</v></c><c r="B4" t="str"><v>A</v></c>'
            '<c r="C4"><f>3+5</f><v>12</v></c></row></sheetData></worksheet>'
        )
        with ZipFile(path, "w") as z:
            for key, val in parts.items():
                z.writestr(key, val)
        self.prepare(path)
        worker.run(self.folder)
        clean = self.get(view="cleaned")
        self.assertEqual(clean["formulas"], [[0, 2]])
        self.assertEqual(clean["source_rows"], [4])
        self.assertEqual(clean["rows"][0][2], "12")
        self.assertEqual(self.get()["formulas"], [[3, 2]])
        with ZipFile(io.BytesIO(self.api["cleaned_xlsx"](self.project, self.uid).body)) as z:
            sheet = z.read("xl/worksheets/sheet1.xml")
            self.assertIn(b"<v>12</v>", sheet)
            self.assertNotIn(b"<f>", sheet)

    def test_replay_rechecks_evidence_after_worker_and_rejects_inconsistent_input(self):
        self.csv.write_text("Date,Item,Revenue\n2024-01-01,A,5\n")
        self.prepare(self.csv)
        worker.run(self.folder)
        snapshot = {f.name: f.read_bytes() for f in self.folder.iterdir()}
        self.get(view="cleaned")
        self.api["cleaned_xlsx"](self.project, self.uid)
        self.assertEqual(snapshot, {f.name: f.read_bytes() for f in self.folder.iterdir()})
        progress = routes.load(self.folder / "progress")
        routes.write(self.folder / "progress", dict(progress, excluded=["duplicates"]))
        self.denied(409, view="cleaned")
        routes.write(self.folder / "progress", progress)

        def change(*_, **kwargs):
            routes.write(self.folder / "selection", [1])
            return b"never returned"

        with patch.object(routes, "isolated_page", side_effect=change):
            with self.assertRaises(HTTPException) as caught:
                self.api["cleaned_csv"](self.project, self.uid, 0)
            self.assertEqual(caught.exception.status_code, 409)
        routes.write(self.folder / "selection", [0])
        self.csv.write_text("Date,Item,Revenue\n2024-01-01,A,6\n")
        self.denied(409, view="cleaned")
        self.csv.write_bytes(snapshot["input.csv"])
        (self.folder / "report").write_bytes(b"{}")
        self.denied(409, view="cleaned")
        self.assertEqual(self.get()["rows"][1][-1], "5")

    def test_export_limit_returns_no_partial_file(self):
        from backend.local_tables import clean_view

        with patch.object(clean_view, "MAX_EXPORT_BYTES", 4):
            with clean_view._Output() as stream:
                stream.write(b"1234")
                with self.assertRaisesRegex(preview.Stop, "export_size"):
                    stream.write(b"5")
        self.csv.write_text("Date,Item,Revenue\n2024-01-01,A,5\n")
        self.prepare(self.csv)
        worker.run(self.folder)
        with patch.object(routes, "isolated_page", side_effect=preview.Stop("export_size")):
            with self.assertRaises(HTTPException) as caught:
                self.api["cleaned_xlsx"](self.project, self.uid)
            self.assertEqual((caught.exception.status_code, caught.exception.detail), (413, "export_size"))

    def test_export_scope_uses_original_sheet_index_and_import_order(self):
        from io import BytesIO
        from tests.test_studio_live import fixture

        path = self.folder / "input.xlsx"
        fixture(path)
        self.prepare(path, (1, 0))
        worker.run(self.folder)
        meta = routes.load(self.folder / "meta")
        report = routes.load(self.folder / "report")
        plan = dict(sources=report["sources"], excluded=report["preparation"]["excluded"])

        def read(fmt, sheet=None):
            return preview.build_page(path, meta["digest"], meta["until"], [1, 0], sheet,
                                      preparation=plan, export=fmt)

        both = json.loads(read("json"))["sheets"]
        self.assertEqual([s["name"] for s in both], ["Facts2", "Facts1"])
        self.assertEqual([len(s["rows"]) for s in both], [72, 72])
        self.assertEqual(json.loads(read("json", 0)), {"sheets": [both[1]]})
        with ZipFile(BytesIO(read("xlsx", 0))) as z:
            self.assertIn(b'name="Facts1"', z.read("xl/workbook.xml"))
            self.assertNotIn("xl/worksheets/sheet2.xml", z.namelist())
        for fmt in ["csv", "tsv"]:
            with ZipFile(BytesIO(read(fmt + ".zip"))) as z:
                self.assertEqual(z.namelist(), [f"01-Facts2.{fmt}", f"02-Facts1.{fmt}"])
                self.assertEqual(z.read(z.namelist()[1]), read(fmt, 0))
            with self.assertRaisesRegex(preview.Stop, "selection"):
                read(fmt)
            with self.assertRaisesRegex(preview.Stop, "selection"):
                read(fmt + ".zip", 1)
        with self.assertRaisesRegex(preview.Stop, "selection"):
            read("json", 2)

    def test_excel_boolean_is_never_a_numeric_measure_or_exported_as_one(self):
        import io
        from backend.local_tables.reader import Stop

        path = self.folder / "input.xlsx"
        workbook(path, [[["Date", "Item", "Revenue", "Flag"], ["2026-01-05", "A", "0", "1"]]])
        with ZipFile(path) as z:
            parts = {k: z.read(k) for k in z.namelist()}
        sheet = "xl/worksheets/t1.xml"
        xml = parts[sheet].decode()
        for column, value in (("C", "0"), ("D", "1")):
            cell = f'<c r="{column}2" t="inlineStr"><is><t>{value}</t></is></c>'
            self.assertIn(cell, xml)
            xml = xml.replace(cell, f'<c r="{column}2" t="b"><v>{value}</v></c>')

        def prepare(content):
            with ZipFile(path, "w") as z:
                for name, part in parts.items():
                    z.writestr(name, content if name == sheet else part)
            self.prepare(path)

        prepare(xml)
        self.assertEqual(self.get()["rows"][1][-2:], ["FALSE", "TRUE"])
        with self.assertRaisesRegex(Stop, "^number$"):
            worker.run(self.folder)
        self.assertFalse((self.folder / "report").exists())
        prepare(xml.replace("Revenue", "FlagA").replace("Flag</t>", "FlagB</t>")
                .replace("Item", "Revenue").replace(">A</t>", ">25</t>"))
        worker.run(self.folder)
        self.assertEqual(self.get(view="cleaned")["rows"][0][-2:], ["FALSE", "TRUE"])
        args = self.project, self.uid
        csv = self.api["cleaned_csv"](*args, 0).body
        self.assertIn(b'"FALSE","TRUE"', csv)
        with ZipFile(io.BytesIO(self.api["cleaned_xlsx"](*args).body)) as z:
            exported = z.read("xl/worksheets/sheet1.xml")
            for label in (b"FALSE", b"TRUE"):
                self.assertIn(label, exported)

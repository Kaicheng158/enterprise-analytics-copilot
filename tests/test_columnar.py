"""Development probes only. No DSNs, uploaded data, Docker, or model traffic."""
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

from backend.local_tables import columnar as c, quality, reader
from scripts.verify_columnar import reference, verify_files
from scripts.verify_table_brief import workbook


FIXTURE = c.Fixture(672)
SCOPE = c.Grant(1, 1, 5)


def allowed(grant):
    return grant == SCOPE


class SourceControls(TestCase):
    def test_exact_scope_and_revocation(self):
        budget = c.Budget(672)
        for invalid in (c.Grant(True, 1, 5), c.Grant(1, 1, 4), c.Grant(1, 1, 0),
                        c.Grant(1, 2, 5), c.Grant(2, 1, 5), c.Grant(1, 1, 5.0)):
            with self.assertRaisesRegex(c.Rejected, "denied"):
                budget.reserve(FIXTURE, invalid, allowed)
        with self.assertRaisesRegex(c.Rejected, "denied"):
            budget.reserve(FIXTURE, SCOPE, lambda _: "yes")
        with self.assertRaisesRegex(c.Rejected, "denied"):
            budget.reserve(SimpleNamespace(rows=672), SCOPE, allowed)
        self.assertEqual(budget.remaining, 672)

    def test_bounds(self):
        for values in ((671,), (1_000_001,), (672.0,), (672, 12.0), (672, 11), (672, 12, 1)):
            with self.assertRaisesRegex(c.Rejected, "size"):
                c.Fixture(*values)
        with self.assertRaisesRegex(c.Rejected, "budget"):
            c.Budget(6_000_001)

    def test_only_one_last_reservation(self):
        budget = c.Budget(672)

        def attempt(_):
            try:
                budget.reserve(FIXTURE, SCOPE, allowed)
            except c.Rejected as exc:
                return str(exc)
            return "success"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(attempt, (0, 1)), ("success", "budget"))
        self.assertEqual(budget.remaining, 0)

    def test_pg17_role_and_scope(self):
        profile = SimpleNamespace(root=Path(gettempdir()).resolve() / "eac-studio-tables-12345678",
                                  connections=MagicMock())
        db = profile.connections.return_value.__enter__.return_value
        db.info.server_version = 170003
        db.execute.return_value.fetchone.return_value = ("eac_weekly_read", "on")
        expected = reference(FIXTURE, SCOPE)
        db.execute.return_value.fetchall.return_value = [row+(True,) for row in expected]
        self.assertEqual(c.postgres(profile, FIXTURE, SCOPE, allowed, c.Budget(672)), expected)
        calls = db.execute.call_args_list
        self.assertEqual(calls[0].args, ("SET TRANSACTION READ ONLY",))
        self.assertEqual(calls[1].args, ("SET LOCAL ROLE eac_weekly_read",))
        self.assertEqual(calls[-1].args[1], (1, 1)*3)
        db.info.server_version = 160003
        with self.assertRaisesRegex(c.Rejected, "source"):
            c.postgres(profile, FIXTURE, SCOPE, allowed, c.Budget(672))
        profile.root = profile.root.parent
        profile.connections.reset_mock()
        with self.assertRaisesRegex(c.Rejected, "source"):
            c.postgres(profile, FIXTURE, SCOPE, allowed, c.Budget(672))
        profile.connections.assert_not_called()

    def test_weekly_file_results(self):
        self.assertEqual([(r["format"], r["groups"]) for r in verify_files()],
                         [("csv", 12), ("xlsx", 12)])

    def test_catalog_byte_boundary_only(self):
        # Sparse prefix tests the catalog's byte gate, not full workbook capacity.
        with TemporaryDirectory() as root:
            for ext in ("csv", "xlsx"):
                path = Path(root, "local."+ext)
                if ext == "xlsx":
                    workbook(path, [[["Product", "Quantity"], ["A", "10"]]])
                    suffix = path.read_bytes()
                else:
                    suffix = b"Product,Quantity\nA,10\n"
                for size in (reader.MAX_BYTES-1, reader.MAX_BYTES, reader.MAX_BYTES+1):
                    with path.open("wb") as f:
                        f.seek(size-len(suffix))
                        f.write(suffix)
                    if size > reader.MAX_BYTES:
                        with self.assertRaisesRegex(reader.Stop, "limit"):
                            reader.catalog(path)
                    else:
                        self.assertEqual(len(reader.catalog(path)), 1)

    def test_csv_width_boundary(self):
        with TemporaryDirectory() as root:
            path = Path(root, "local.csv")
            for width in (63, 64, 65):
                header = ["Product", "Quantity"] + [f"Padding{i}" for i in range(width-2)]
                path.write_text(",".join(header)+"\nA,10\n")
                if width > 64:
                    with self.assertRaisesRegex(reader.Stop, "limit"):
                        quality.scan(path, [0], None)
                else:
                    self.assertEqual(quality.scan(path, [0], None)["total"], 1)


@skipUnless(find_spec("duckdb"), "requires optional requirements-columnar.txt")
class DuckDBTests(TestCase):
    def test_scope_width_and_skew(self):
        for fixture, grant in [(FIXTURE, SCOPE), (c.Fixture(6999, 48, True), SCOPE),
                               (c.Fixture(1345), c.Grant(2, 1, 4)), (c.Fixture(1431), c.Grant(1, 2, 4))]:
            with self.subTest(fixture=fixture, grant=grant):
                report = c.parquet(fixture, grant, grant.__eq__, c.Budget(2*fixture.rows), runs=2)
                self.assertTrue(report["cleaned"])
                for sample in report["measurements"]:
                    self.assertEqual(sample["totals"], reference(fixture, grant))
                    self.assertEqual(sample["peakSpillBytes"], 0)
                    self.assertEqual(len(sample["scans"]), 3)
                    self.assertTrue(all("pad" not in str(s["columns"]) for s in sample["scans"]))

    def test_over_budget_and_mid_query_revocation(self):
        with patch.object(c, "_open") as opened:
            with self.assertRaisesRegex(c.Rejected, "budget"):
                c.parquet(FIXTURE, SCOPE, allowed, c.Budget(671))
            opened.assert_not_called()
        state = iter((True, True, False))
        budget = c.Budget(672)
        with patch.object(c, "_write", wraps=c._write) as generated:
            with self.assertRaisesRegex(c.Rejected, "denied"):
                c.parquet(FIXTURE, SCOPE, lambda _: next(state), budget)
        self.assertFalse(generated.call_args.args[1][0].parent.exists())
        self.assertEqual(budget.remaining, 0)

    def test_bad_joins_and_missing_values_stop(self):
        with c._open() as db:
            db.execute("CREATE TABLE facts AS "+c._facts(FIXTURE))
            db.execute("CREATE TABLE dimension AS "+c._DIMENSION)
            db.execute("CREATE TABLE credits AS "+c._CREDITS)
            self.assertEqual(c._validated(db.execute(c._TOTALS, (1, 1)*3).fetchall(), SCOPE),
                             reference(FIXTURE, SCOPE))
            for mutation in (
                    "INSERT INTO dimension VALUES (1,1,1,111)",
                    "DELETE FROM dimension WHERE tenant=1 AND dept=1 AND sku=1",
                    "INSERT INTO credits VALUES (1,1,0,0,1,50)",
                    "INSERT INTO credits VALUES (1,1,9999,1,1,50)",
                    "UPDATE credits SET cents=NULL WHERE tenant=1 AND dept=1 AND line_id=0",
                    "UPDATE facts SET cost=NULL WHERE tenant=1 AND dept=1 AND line_id=0",
                    "UPDATE facts SET line_id=1 WHERE tenant=1 AND dept=1 AND line_id=0",
                    "UPDATE facts SET line_id=NULL WHERE tenant=1 AND dept=1 AND line_id=0"):
                with self.subTest(mutation=mutation):
                    db.execute("BEGIN")
                    db.execute(mutation)
                    rows = db.execute(c._TOTALS, (1, 1)*3).fetchall()
                    with self.assertRaisesRegex(c.Rejected, "reconcile"):
                        c._validated(rows, SCOPE)
                    db.execute("ROLLBACK")

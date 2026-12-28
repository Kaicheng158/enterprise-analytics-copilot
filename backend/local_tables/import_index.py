"""Worker-local indexes for large imports. No disk databases or uploaded SQL."""
from collections import Counter
from decimal import Decimal
import sqlite3


def _memory():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA temp_store=MEMORY")
    return db


class Fingerprints:
    """Use whole row digests, including beyond the inline set's working range.

    One in-memory B-tree per large sheet avoids the Python object and
    hash-table resize peaks. Keep the simpler path for small sheets.
    """

    INLINE = 131_072

    def __init__(self):
        self.first = set()
        self.db = None

    def repeated(self, token):
        if self.db is None:
            if token in self.first:
                return True
            if len(self.first) < self.INLINE:
                self.first.add(token)
                return False
            self.db = _memory()
            self.db.execute("CREATE TABLE seen(token BLOB PRIMARY KEY) WITHOUT ROWID")
            self.db.executemany("INSERT INTO seen VALUES (?)", ((t,) for t in self.first))
            self.first.clear()
        return not self.db.execute(
            "INSERT INTO seen VALUES (?) ON CONFLICT(token) DO NOTHING", (token,)
        ).rowcount

    def close(self):
        self.first.clear()
        if self.db is not None:
            self.db.close()
            self.db = None


class OrderIndex:
    """Exact distinct client/order pairs, including unsorted multi-line orders.

    Decimal is serialized as TEXT and added only in Python. The insertion
    sequence is retained so summation order stays the same. The primary
    index also counts an invoice shared by several customers exactly once.
    """

    def __init__(self):
        self.db = None
        self.frequency = Counter()

    def add(self, invoice, buyer, group, sale, units):
        if self.db is None:
            self.db = _memory()
            self.db.execute(
                "CREATE TABLE orders(invoice TEXT NOT NULL, buyer TEXT NOT NULL, "
                "amount TEXT, units TEXT, region TEXT, PRIMARY KEY(invoice, buyer))"
            )
        key = (invoice, buyer or "")
        new = self.db.execute(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?) ON CONFLICT(invoice, buyer) DO NOTHING",
            (*key, str(Decimal(0) + sale), str(Decimal(0) + units), group),
        ).rowcount
        if new:
            if buyer:
                self.frequency[buyer] += 1
            return bool(group)
        total, count, previous = self.db.execute(
            "SELECT amount, units, region FROM orders WHERE invoice=? AND buyer=?", key
        ).fetchone()
        self.db.execute(
            "UPDATE orders SET amount=?, units=?, region=? WHERE invoice=? AND buyer=?",
            (str(Decimal(total) + sale), str(Decimal(count) + units), group, *key),
        )
        return bool(group and previous in (None, group))

    def conflicts(self):
        if not self.frequency:
            return 0
        return self.db.execute(
            "SELECT COUNT(*) FROM (SELECT invoice FROM orders WHERE buyer <> '' "
            "GROUP BY invoice HAVING COUNT(*) > 1)"
        ).fetchone()[0]

    def values(self):
        if self.db is not None:
            try:
                for amount, units, group in self.db.execute(
                    "SELECT amount, units, region FROM orders ORDER BY rowid"
                ):
                    yield Decimal(amount), Decimal(units), group
            finally:
                self.db.close()
                self.db = None

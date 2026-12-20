"""Real chart check for mixed-scale, fractional source quantities."""

from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.verify_tables import isolated, running, LocalSession, chrome


def run():
    with isolated() as profile, running(profile), TemporaryDirectory() as d:
        source = Path(d) / "units.csv"
        source.write_text(
            "Date,SKU,List Price,Units\n2025-01-01,One,20,1.12345678901\n2025-02-01,One,20,10\n"
        )
        rc, rows = chrome(
            LocalSession(),
            dict(file=str(source), indexes=[], narrow=False, questions=["Volume", "by item"]),
        )
        assert not rc and rows[-1]["stage"] == "done" and len(rows) == 3
        a = next(p for p in rows[0]["panels"] if p["key"] == "units.month")
        b = next(p for p in rows[1]["panels"] if p["key"] == "units.item")
        assert a["ok"] and b["ok"] and "Δ +8.87654321099" in a["detail"]
        assert a["values"] == ["1.12345678901", "10.00"] and b["values"] == ["11.12345678901"]
        print("T2 precision Chrome 2/2")


if __name__ == "__main__":
    run()

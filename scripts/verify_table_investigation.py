"""Run the T2 scope journey in a fresh isolated Studio."""

from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.verify_tables import isolated, running, chrome, LocalSession


def run():
    with isolated() as profile, running(profile), TemporaryDirectory() as d:
        source = Path(d) / "events.csv"
        source.write_text(
            """Region,Date,Revenue
North,2023-12-01,99
South,2023-12-01,11
North,2024-01-01,40
North,2024-02-07,10
South,2024-01-06,100
South,2024-02-04,70
"""
        )
        rc, rows = chrome(
            LocalSession(),
            dict(
                file=str(source),
                indexes=[],
                narrow=True,
                questions=[
                    "North revenue in 2024",
                    "East revenue",
                    "South呢",
                    "所有地区呢",
                    "哪个地区下降最多",
                    "North呢",
                    "改成2023年",
                ],
                refusals=[1],
            ),
        )
        if rc:
            print("failed", [r.get("stage") for r in rows])
        assert not rc and len(rows) == 8 and rows[-1]["stage"] == "done"
        for actual, expected in zip(
            rows[:-1], [[40, 10], None, [100, 70], [170, 50], [-30, -30], [40, 10], [99]], strict=True
        ):
            if expected is None:
                assert actual.get("refused")
            else:
                assert actual["width"] and len(actual["panels"]) == 1
                panel = actual["panels"][0]
                assert panel["ok"] and list(map(float, panel["values"])) == expected
        assert rows[4]["panels"][0]["labels"] == ["North", "South"]
        print("T2 Chrome 7/7")


if __name__ == "__main__":
    run()

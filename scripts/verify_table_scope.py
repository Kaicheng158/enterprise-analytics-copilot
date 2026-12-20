"""Exercise bilingual scope changes with independent synthetic expectations."""

from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.verify_tables import isolated, running, LocalSession, chrome


def run():
    with isolated() as profile, running(profile), TemporaryDirectory() as d:
        f = Path(d) / "quarters.csv"
        f.write_text(
            "Date,Region,Revenue\n"
            + "".join(
                f"{year}-{m:02d}-01,{g},{v+(year-2023)*k+m}\n"
                for year in [2023, 2024]
                for m in range(1, 13)
                for g, v, k in [("East", 70, -1), ("West", 10, 5)]
            )
        )
        rc, rows = chrome(
            LocalSession(),
            dict(
                file=str(f),
                indexes=[],
                narrow=True,
                questions=[
                    "West revenue Q2 2024 vs Q2 2023",
                    "东部呢",
                    "South revenue",
                    "西区呢",
                    "2024年第四季度收入",
                    "同比呢",
                    "Monthly revenue by all regions in 2024",
                    "西部呢",
                ],
                refusals=[2],
            ),
        )
        assert not rc and len(rows) == 9 and rows[-1]["stage"] == "done"
        for row, expected in zip(rows[:6], [[15], [-3], None, [15], [25, 26, 27], [15]], strict=True):
            if expected is None:
                assert row["refused"]
            else:
                p = row["panels"][0]
                assert row["width"] and p["ok"] and list(map(float, p["values"])) == expected
        print("T3 scope 6/6")
        panels = rows[6]["panels"]
        assert len(panels) == 3 and rows[6]["width"] and all(p["ok"] for p in panels)
        assert panels[0]["labels"] == ["East", "West"] and panels[0]["counts"] == [12, 12]
        for panel, area in zip(panels[1:], ("East", "West"), strict=True):
            assert area in panel["heading"] and panel["counts"] == [1] * 12
            assert panel["labels"] == [f"2024-{m:02d}" for m in range(1, 13)]
        assert list(map(float, panels[0]["values"])) == [906, 258]
        assert list(map(float, panels[1]["values"])) == list(range(70, 82))
        assert list(map(float, panels[2]["values"])) == list(range(16, 28))
        west = rows[7]["panels"]
        assert len(west) == 1 and west[0]["ok"] and rows[7]["width"]
        assert west[0]["labels"] == panels[2]["labels"] and "West" in rows[7]["narrative"]
        assert list(map(float, west[0]["values"])) == list(range(16, 28))
        print("T3 monthly drill 2/2")


if __name__ == "__main__":
    run()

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
                ],
                refusals=[2],
            ),
        )
        assert not rc and len(rows) == 7 and rows[-1]["stage"] == "done"
        for row, expected in zip(rows[:-1], [[15], [-3], None, [15], [25, 26, 27], [15]], strict=True):
            if expected is None:
                assert row["refused"]
            else:
                p = row["panels"][0]
                assert row["width"] and p["ok"] and list(map(float, p["values"])) == expected
        print("T3 scope 6/6")


if __name__ == "__main__":
    run()

"""C3 transfer. Generate unseen quantities and fees outside the product planner."""
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.verify_table_brief import workbook
from tests.test_equivalence import ask, read, variants, SECOND_SEED, reports


class TransferTests(TestCase):
    def test_independent_domains(self):
        rng = Random(SECOND_SEED + 23)
        rows = [["Market","Season","Units","TotalStorageCost","Utilization","TurnoverRate"]]
        rates = [["Origin","Market","TransportMode","Units","InboundCost","DelayDays","Duty"]]
        traffic = [["Carrier","Prime","DeliveryCost","ActualDeliveryDays","OnTime","Rating"]]
        for j in range(28):
            place = ("Coast","Ridge")[j%2]
            rows.append([place, ("Light","Peak")[j%3==0],rng.randrange(2,12),rng.randrange(5,250),
                         ".44",rng.randrange(1,8)])
            rates.append(["Depot",place,"Truck",rng.randrange(1,13),rng.randrange(13,80),
                          rng.randrange(3),rng.randrange(9)])
            traffic.append([("T","F")[j%4==0],j%2,rng.randrange(3,57),rng.randrange(1,8),int(j%3==0),4])
        for sheet in [rows,rates,traffic]:
            items = sheet[1:]
            rng.shuffle(items)
            sheet[1:] = items
        with TemporaryDirectory() as d:
            path = Path(d)/"work.xlsx"
            workbook(path,[traffic,rates,rows])
            data = read(path,[0,1,2])
        cases = [
            ("配送：评估 Prime 的配送成本、距离和时效", "delivery.service", "Prime",
             sum(r[2] for r in traffic[1:] if r[1]),["distance"]),
            ("仓储：分析不同市场的旺淡季成本和利用率", "storage.season_market","Ridge × Light",
             sum(r[3] for r in rows[1:] if r[:2]==["Ridge","Light"]),[]),
            ("运输：对比起运地和目的国运输模式、关税和延误率", "duty.route","Depot × Coast × Truck",
             sum(r[-1] for r in rates[1:] if r[1]=="Coast"),[]),
        ]
        rng.shuffle(cases)
        for prompt in variants([x[0] for x in cases]):
            with self.subTest(prompt=prompt):
                result=ask(data,prompt)
                for part,(_,key,tag,value,missing) in zip(result["sections"],cases,strict=True):
                    self.assertEqual(part["missing"],missing)
                    panels={p["metric"]+"."+p["by"]:p for r in reports(part) for p in r["panels"]}
                    self.assertEqual({r[0]:r[1] for r in panels[key]["rows"]}[tag], f"{value}.00")

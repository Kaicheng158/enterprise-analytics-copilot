"""Shipping rates cannot substitute for additive charges. Topic headings are not filters."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables.engine import analyze, schema
from backend.local_tables.brief import investigate_brief
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import inputs


class OperationsTests(TestCase):
    def test_supplemental_rate(self):
        from scripts.verify_table_brief import workbook
        for fmt in ("csv", "xlsx"):
            with self.subTest(fmt=fmt), TemporaryDirectory() as d:
                path = Path(d)/("test."+fmt)
                lines = [["TransportMode","TotalLandedCost","Units","Cost per unit (USD)"],
                         ["Train","60","10","6"],["Train","16","2","7"]]
                if fmt == "xlsx":
                    workbook(path,[lines])
                else:
                    path.write_text("\n".join(",".join(row) for row in lines))
                result = analyze(path,[0],lambda *_:None)
                self.assertEqual(result["currency"],"USD")
                self.assertEqual(result["issues"]["unit_cost_gap"],1)
                values = {p["metric"]:p["value"] for p in result["panels"] if p["by"]=="mode"}
                self.assertEqual(values["unit_inbound"],"6.33")
                self.assertEqual(values["inbound"],"76.00")
        for extra in (["CostPerUnit (USD)"],["UnitCost (USD cents)","TotalShippingCost"],
                      ["UnitCostUSD","TotalLandedCostEUR"],["Price","CostPerUnit"]):
            with self.subTest(extra=extra), self.assertRaises(Stop):
                schema(["Units",*extra])

    def test_operations(self):
        with TemporaryDirectory() as d:
            f, indexes, *_ = list(inputs(Path(d)))[3]
            data = analyze(f,indexes,lambda *_:None)
        topics = """仓储运营：比较不同市场的旺季和淡季存储成本、周转率与利用率。
        配送：对照 Prime 配送成本、距离、时效和满意度，评估承运商。
        进口运输：按起运地、目的国和运输模式核对关税、成本、延误和利润率。
        Data structure
        Source_Key
        └──▶ Storage [Source_Key]"""
        report = investigate_brief(data, topics)
        sections = report["sections"]
        self.assertEqual(len(sections),3)
        self.assertEqual([s["missing"] for s in sections],[[],["distance"],["realized_profit"]])
        for step, keys in zip(sections,["storage.season util.season_market turnover.season_market",
                "duration.service balanced.carrier score.service", "unit_inbound.route delay.route duty.route"],strict=True):
            panels=step["report"]["panels"] + step["extra"]["report"]["panels"]
            self.assertTrue(set(keys.split()) <= {p["metric"]+"."+p["by"] for p in panels})
        for modified in (topics.replace("对照", "只看东部"), topics+"\nExclude West",
                         topics.replace("不同市场","美国市场"), topics.replace("不同市场","2022年")):
            with self.subTest(task=modified), self.assertRaises(Stop):
                investigate_brief(data, modified)

    def test_component_basis_and_unknown_scopes(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "charges.csv"
            path.write_text(
                "Origin,Market,TransportMode,Units,InboundCost,FuelSurcharge,DelayDays\n"
                "Source,Hub,Rail,3,120,12,1\nSource,Hub,Rail,5,80,18,6\n"
            )
            result = analyze(path, [0], lambda *_:None)
        title = "Shipping: compare origin and destination by mode and duty"
        root = investigate_brief(result, title)
        part = root["sections"][0]
        self.assertIn("unbound", part["missing"])
        evidence = {p["metric"]:p for p in part["report"]["panels"] if p["by"] == "route"}
        self.assertEqual(evidence["surcharge_pct"]["rows"][0][1:], ["15.00",2,"3000.00","200.00"])
        self.assertEqual(evidence["surcharge"]["value"],"30.00")
        self.assertEqual(evidence["unit_inbound"]["value"],"25.00")
        follow = investigate_brief(result, "#1 more details", root["context"], prior_report=root)
        self.assertEqual(follow["panels"],part["report"]["panels"])
        with self.assertRaises(Stop):
            investigate_brief(result, "#1 more details", root["context"],
                              prior_report=dict(root, context={}))
        for suffix in (" and turnover", " and Prime", " excluding air", " only",
                       " and satisfaction", " by market in 2024", " and 超龄罚金"):
            with self.subTest(suffix=suffix), self.assertRaises(Stop):
                investigate_brief(result, title+suffix)

    def test_late_fraction_and_distinct_transport_subtypes(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "legs.csv"
            path.write_text(
                "Origin,Market,TransportMode,Units,InboundCost,DelayDays\n"
                "A,B,Ocean Cargo,1,8,3\nA,B,Ocean Cargo,2,4,0\n"
                "A,B,Air,1,10,0\nA,B,Express Air,2,20,5\n"
            )
            data = analyze(path,[0],lambda *_:None)
        section = investigate_brief(data, "进口运输：对照起运地和目的地空运、海运及快递延误率。")["sections"][0]
        self.assertEqual(section["missing"],[])
        evidence = {p["metric"]:p for p in section["extra"]["report"]["panels"]}
        self.assertEqual(evidence["late_pct"]["value"],"50.00")
        self.assertEqual(evidence["delay"]["value"],"2.00")
        self.assertEqual({r[0]:r[1] for r in evidence["late_pct"]["rows"]},
                         {"Ocean Cargo":"50.00","Express Air":"100.00","Air":"0.00"})
        other = investigate_brief(data,"进口运输：对照起运地和目的地陆运和快递的延误率。")
        self.assertEqual(other["sections"][0]["missing"],["mode"])

    def test_long_storage_component_not_readded(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "warehouse.csv"
            path.write_text(
                "Market,Season,TotalStorageCost,StorageFee,LongTermStorageFee,Units\n"
                "North,Quiet,30,20,10,2\nNorth,Busy,50,40,10,4\n"
            )
            result = analyze(path, [0], lambda *_:None)
        block = investigate_brief(result,"仓储：对比旺淡季存储成本结构、超龄罚金和边际贡献。")["sections"][0]
        self.assertEqual(block["missing"],["marginal"])
        costs = {p["metric"]:p["value"] for p in block["report"]["panels"]}
        self.assertEqual([costs[k] for k in ("storage","part_1","long_storage")],["80.00","60.00","20.00"])
        self.assertNotIn("cost_gap",result["issues"])

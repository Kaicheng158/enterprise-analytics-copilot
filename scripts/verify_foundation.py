"""F1 synthetic gates. One new 8836 instance per format. Never accept an existing profile."""
import argparse
import json
from pathlib import Path
import time
from uuid import uuid4


def upload(client, pid, rows, fmt, name, columns, status=201):
    from scripts.studio_restart_checks import Fixtures, data

    meta = Fixtures.metadata(filename=name+"."+fmt, name=name, columns=columns)
    return client.call("/product-api/v2/projects/"+pid+"/datasets", data["encode"](rows, fmt),
                       headers={"Content-Type": "application/octet-stream", "X-Dataset-Metadata": meta},
                       expected=(status,))


def mapping(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import Fixtures, Session, project, data, counts

    pid = project(owner, "Mapping")
    root = "/product-api/v2/projects/"+pid
    inspect = root+"/studio-inspect/"+fmt
    rows = [["Value", "月份", "城市"], ["11.00", "2024-01-01", "East"], ["12.50", "2024-02-01", "East"]]
    raw = data["encode"](rows, fmt)
    assert owner.call(root)["used_bytes"] == 0
    owner.call(inspect, raw, headers={"X-CSRF-Token": "wrong"}, expected=(401, 403))
    Session(Fixtures, "second@example.com").call(inspect, raw, expected=(404,))
    owner.call(inspect, b"\0\xff", expected=(422,))
    fields = owner.call(inspect, raw)["fields"]
    assert [f["role"] for f in fields] == ["", "date", ""] and not any(f["unit"] for f in fields)
    assert fields[-1]["sample"] == "East" and owner.call(root)["used_bytes"] == 0
    assert not owner.call(root+"/datasets")["revisions"]
    steps.append("inspect")
    columns = [dict(name="Value", kind="money", role="revenue", required=True, unit="CNY"),
               dict(name="月份", kind="date", role="date", required=True),
               dict(name="城市", kind="text", role="region", required=True)]
    for invalid in (dict(unit=None), dict(kind="text"), dict(role="region"), dict(role=None)):
        upload(owner, pid, rows, fmt, "Sales", [dict(columns[0], **invalid), *columns[1:]], 422)
    assert not owner.call(root+"/datasets")["revisions"]
    counts(profile, 0)
    steps.append("reject")
    item = upload(owner, pid, rows, fmt, "Sales", columns)
    body = dict(id=str(uuid4()), revision=item["dataset_revision_id"], question="销售趋势")
    report = owner.call(root+"/studio", body)
    source, = report["sources"]
    assert source["currency"] == "CNY" and source["regions"] == ["East"]
    assert source["totals"] == ["1100", "1250"] and len(source["receipts"]) == 2
    assert owner.call(root+"/studio/"+body["id"]) == report
    counts(profile, 1)
    steps.append("mapped")


def pair_data(role, period="2024-01", unit="USD", duplicate=False):
    columns = [dict(name="order_id", kind="text", role="order_id", required=True),
               dict(name="date", kind="date", role="date", required=True),
               dict(name=role, kind="money", role=role, required=True, unit=unit)]
    items = [("001", "10.00"), ("B", "2.00")] if role == "due" else [("001", "9.99"), ("C", "1.00")]
    items.append(("D", "5.00"))
    if duplicate:
        items.append(("001", "1.00"))
    rows = [["order_id", "date", role]] + [[k, period+f"-{n:02d}", v] for n, (k, v) in enumerate(items, 1)]
    return rows, columns


def pairs(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import Fixtures, Session, project, counts
    pid = project(owner, "Pair")
    root = "/product-api/v2/projects/"+pid
    call = owner.call
    path = root+"/reconciliation"

    def add(name, role, project_id=pid, **options):
        rows, cols = pair_data(role, **options)
        return upload(owner, project_id, rows, fmt, name, cols)["dataset_revision_id"]

    a, b = add("Orders", "due"), add("Paid", "paid")
    req = dict(id=str(uuid4()), orders=a, settlements=b)
    record = root+"/studio/"+req["id"]
    outsider = Session(Fixtures, "outsider@example.com")
    outsider.call(path, req, expected=(404,))
    call(path, req, headers={"X-CSRF-Token":"bad"}, expected=(401, 403))
    foreign = add("Foreign", "paid", project(owner, "Foreign"))
    call(path, dict(req, settlements=foreign), expected=(404,))
    counts(profile, 0)
    steps.append("isolation")
    for ref, why in [(a, "side"), (add("Dups", "paid", duplicate=True), "duplicate"),
                     (add("Money", "paid", unit="CNY"), "currency"),
                     (add("Period", "paid", period="2024-02"), "period")]:
        assert call(path, dict(req, settlements=ref), expected=(422,))["detail"] == why
    counts(profile, 0)
    steps.append("preflight")
    report = call(path, req)
    result = report["reconciliation"]
    assert result["counts"] == dict(equal=1, changed=1, orders=1, settlements=1)
    assert (result["due"], result["paid"], result["delta"]) == ("1700", "1599", "-101")
    assert [r["delta"] for r in result["rows"]] == ["-1", "-200", "100", "0"]
    assert result["rows"][0]["key"] == "001" and result["rows"][0]["paid"]["line"] == 2
    assert result["rows"][1]["paid"] is None and result["rows"][2]["due"] is None
    assert [s["id"] for s in report["sources"]] == [a, b]
    assert all(len(s["receipts"]) == 2 for s in report["sources"])
    steps.append("crossfoot")
    assert call(record) == call(path, req) == report
    assert call(root+"/studio")["ids"] == [req["id"]]
    outsider.call(record, expected=(404,))
    call(record, dict(action="pin", version=1), expected=(409,))
    call(path, dict(req, orders=b), expected=(409,))
    counts(profile, 2)
    steps.append("reopen")
    expired, live = (a, b) if fmt == "csv" else (b, a)
    call(root+"/retention/"+expired, dict(action="expire", confirm_revision=expired))
    assert call(root+"/studio")["ids"] == []
    assert call(root+"/datasets/"+live)["state"] == "ready"
    call(record, expected=(404, 409))
    call(path, req, expected=(404, 409))
    steps.append("deny")


def pair_ui(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import counts, data, PASSWORD
    from tempfile import TemporaryDirectory
    import subprocess

    with TemporaryDirectory() as tmp:
        files = []
        for role in ("due", "paid"):
            p = Path(tmp)/(role+"."+fmt)
            p.write_bytes(data["encode"](pair_data(role)[0], fmt))
            files.append(str(p))
        config = dict(files=files, narrow=fmt=="xlsx", pair=True)
        result = subprocess.run(["node", "scripts/monthly_brief_browser.cjs", tmp, "studio-f1"],
                                text=True, capture_output=True, timeout=345,
                                input=json.dumps(dict(pwd=PASSWORD, studio=config))+"\n")
        for line in result.stdout.splitlines():
            if "step" in json.loads(line):
                steps.append(json.loads(line)["step"])
        if result.returncode:
            print(result.stderr[-180:], flush=True)
        assert result.returncode == 0 and steps == ["pair", "history"]
        counts(profile, 2)


def revoked(profile, owner, fmt, steps):
    """Retire one task grant only. Both files must still be readable."""
    from scripts.studio_restart_checks import project
    pid = project(owner, "Grant")
    root = "/product-api/v2/projects/"+pid
    path = root+"/reconciliation"
    refs = []
    for role in ("due", "paid"):
        rows, columns = pair_data(role)
        refs.append(upload(owner, pid, rows, fmt, role, columns)["dataset_revision_id"])
    req = dict(id=str(uuid4()), orders=refs[0], settlements=refs[1])
    result = owner.call(path, req)
    target = result["sources"][int(fmt=="xlsx")]["task"]
    with profile.connections() as c, c.transaction():
        assert c.execute("""UPDATE product_auth.project_task_bindings SET state='revoked',
                           revoked_at=clock_timestamp(), updated_at=clock_timestamp()
                           WHERE project_id=%s AND execution_id=%s AND state='active'""",
                         (pid, target)).rowcount == 1
    assert all(owner.call(root+"/datasets/"+ref)["state"] == "ready" for ref in refs)
    assert owner.call(root+"/studio")["ids"] == []
    owner.call(root+"/studio/"+req["id"], expected=(404,409))
    steps.append("revoked")
    owner.call(path, req, expected=(404,409))
    with profile.connections() as c:
        assert c.execute("SELECT count(*) FROM agent_runtime.executions").fetchone() == (2,)
    steps.append("no_replay")


def period(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import project, counts
    pid = project(owner, "Investigation")
    base = "/product-api/v2/projects/"+pid
    url = base+"/studio"
    call = owner.call
    def start(n, change=None, gap=False):
        rows = [["region", "revenue", "date"]]
        for i in range(n):
            if gap and i == 1:
                continue
            for region, amount in (("A", 60), ("B", 40)):
                if i in (change or []):
                    amount += 60 if region == "A" else -10
                rows.append([region, str(amount), f"{2023+i//12}-{1+i%12:02d}-01"])
        revision = upload(owner, pid, rows, fmt, "Sales", None)["dataset_revision_id"]
        result = call(url, dict(id=str(uuid4()), revision=revision, question="全期销售额异常"),
                      expected=(422,) if gap else (200,))
        if gap:
            assert result["detail"] == "coverage"
            return
        source, = result["sources"]
        review = source["reviews"]["-1"]
        assert review["revision"] == revision and review["task"] == source["task"]
        return result, review

    start(12, gap=True)
    counts(profile, 0)
    steps.append("gap")
    assert start(4)[1]["status"] == "short"
    assert start(12)[1]["status"] == "quiet"
    steps.append("insufficient")
    assert start(24, [3, 15])[1]["status"] == "repeat"
    steps.append("echo")
    result, report = start(12, [11])
    assert report["trace"] == ["scan", "breakdown", "stop"]
    assert report["hits"] == [dict(index=11, delta="5000", parts=["6000", "-1000"], echo=[])]
    item = url+"/"+result["doc"]["id"]
    scope = call(item, dict(action="ask", question="A 销售趋势", version=1))
    checked = call(item, dict(action="ask", question="有反例吗", version=2))
    assert checked["sources"][0]["reviews"]["0"]["hits"][0]["delta"] == "6000"
    assert scope["doc"]["focus"]["r"] == checked["doc"]["focus"]["r"] == 0
    assert checked["doc"]["focus"]["topic"] == "counter"
    assert call(item) == checked
    counts(profile, 4)
    steps.append("follow")
    ref = report["revision"]
    call(base+"/retention/"+ref, dict(action="expire", confirm_revision=ref))
    call(item, expected=(404, 409))
    assert result["doc"]["id"] not in call(url)["ids"]
    steps.append("expired")


def review(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import counts
    from scripts.studio_checks import chrome_journey
    chrome_journey(profile, fmt, steps, "review")
    counts(profile, 3)
    steps.append("screen")


def browser(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import counts
    from scripts.studio_checks import chrome_journey

    chrome_journey(profile, fmt, steps, "studio-f1")
    counts(profile, 2)


def headers(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import project, counts, data
    from scripts.verify_header_upgrade import column_rows, snapshot

    for zh in (False, True):
        lang = "zh" if zh else "en"
        pid = project(owner, "Columns "+lang)
        root = "/product-api/v2/projects/"+pid
        before = snapshot(profile)
        names = ["应结金额（澳元）", "实付金额（美元）", "实付金额", "应结金额", "实付金额（美元/欧元）",
                 "金额甲", "金额乙"] if zh else [
                     "amount_due (AUD)", "paid (USD)", "paid", "due", "paid (USD/EUR)",
                     "Invoice value", "Remittance"]
        for i, (role, currency) in enumerate([("due","USD"), ("paid","EUR"), ("due","USD"),
                                                ("paid","USD"), ("paid","USD")]):
            rows, columns = column_rows(names[i], "10.00", role, currency, zh)
            result = upload(owner, pid, rows, fmt, "Blocked", columns, 422)
            assert result["detail"]["code"] == "product_contract_invalid"
            assert snapshot(profile) == before
            counts(profile, 2 if zh else 0)
        # Omission of semantic roles cannot relabel a currency on a legacy money field.
        rows, columns = column_rows(names[0], "10.00", "due", zh=zh)
        for col in columns:
            del col["role"]
        upload(owner, pid, rows, fmt, "Legacy", columns, 422)
        peek = owner.call(root+"/studio-inspect/"+fmt, data["encode"](rows, fmt))
        assert peek["fields"][-1]["issue"] == "unsupported"
        assert not owner.call(root+"/datasets")["revisions"] and snapshot(profile) == before
        steps.append(lang+"_guard")
        refs = []
        for i, (role, raw) in enumerate([("due", "10.00"), ("paid", "9.99")]):
            rows, columns = column_rows(names[i+5], raw, role, zh=zh)
            peek = owner.call(root+"/studio-inspect/"+fmt, data["encode"](rows, fmt))
            field = peek["fields"][-1]
            assert not (field["role"] or field["unit"] or field["issue"])
            result = upload(owner, pid, rows, fmt, "Asset"+str(i), columns)
            refs.append(result["dataset_revision_id"])
        request = dict(id=str(uuid4()), orders=refs[0], settlements=refs[1])
        result = owner.call(root+"/reconciliation", request)
        assert result["reconciliation"]["delta"] == "-1"
        assert owner.call(root+"/studio/"+request["id"]) == result
        counts(profile, 4 if zh else 2)
        steps.append(lang+"_unknown")


def measure_names(zh):
    if zh:
        return ["运营成本（美元）", "净利润", "销售数量", "单价", "退货率", "满意度评分"]
    return ["Operating Cost (USD)", "Net profit", "Sales Quantity", "Unit price",
            "Return rate", "Satisfaction score"]


def measures(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import counts, data, project
    from scripts.verify_header_upgrade import snapshot
    from scripts.verify_measure_upgrade import sample

    pid = project(owner, "Measures")
    root = "/product-api/v2/projects/"+pid
    before = snapshot(profile)
    for lang in ("en", "zh"):
        for i, name in enumerate(measure_names(lang == "zh")):
            rows, columns = sample(name)
            fields = owner.call(root+"/studio-inspect/"+fmt, data["encode"](rows, fmt))["fields"]
            assert fields[1]["incompatible_amount"] and not fields[1]["role"]
            reply = upload(owner, pid, rows, fmt, "Blocked", columns, 422)
            assert reply["detail"]["code"] == "product_contract_invalid"
            assert before == snapshot(profile)
            counts(profile, 0)
            steps.append(lang+str(i))
    assert not owner.call(root+"/datasets")["revisions"]
    for i, name in enumerate(("Sales", "Ledger value")):
        rows, columns = sample(name)
        item = upload(owner, pid, rows, fmt, "Allowed"+str(i), columns)
        body = dict(id=str(uuid4()), revision=item["dataset_revision_id"], question="Sales trend")
        report = owner.call(root+"/studio", body)
        assert report["sources"][0]["totals"] == ["400", "500"]
        assert owner.call(root+"/studio/"+body["id"]) == report
        counts(profile, i+1)
        steps.append("allowed"+str(i))


def amounts(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import counts, project
    from scripts.verify_header_upgrade import column_rows, snapshot
    from tests.test_money_headers import cases, money_rows

    pid = project(owner, "Basis")
    root = "/product-api/v2/projects/" + pid
    before = snapshot(profile)
    for i, (label, role, unit, allowed) in enumerate(cases()):
        if allowed:
            continue
        rows, cols = money_rows(label, role, unit)
        result = upload(owner, pid, rows, fmt, "Blocked", [c.model_dump() for c in cols], 422)
        assert result["detail"]["code"] == "product_contract_invalid"
        assert before == snapshot(profile)
        counts(profile, 0)
        steps.append(i)
    assert len(steps) == 56
    rows, cols = column_rows("Amount Due", "18.75", "due")
    rows[0][-1] = "Amount Due (USD cents)"
    refused = upload(owner, pid, rows, fmt, "Mismatch", cols, 422)
    assert refused["detail"]["code"] == "product_file_invalid"
    assert before == snapshot(profile)
    counts(profile, 0)
    assert not owner.call(root+"/datasets")["revisions"]
    steps.append("mismatch")

    for i, unit in enumerate(("CNY", "EUR", "USD")):
        refs = []
        for side, header, value in (
            ("due", unit+"AmountDue", "9.00"),
            ("paid", "已支付金额（人民币元）" if unit == "CNY" else unit+"AmountPaid", "8.75"),
        ):
            rows, cols = column_rows(header, value, side, unit)
            item = upload(owner, pid, rows, fmt, side+unit, cols)
            refs.append(item["dataset_revision_id"])
        body = dict(id=str(uuid4()), orders=refs[0], settlements=refs[1])
        report = owner.call(root+"/reconciliation", body)
        assert report["reconciliation"]["delta"] == "-25"
        assert owner.call(root+"/studio/"+body["id"]) == report
        counts(profile, (i+1)*2)
        steps.append(unit)


def money_ui(profile, owner, fmt, steps):
    header_ui(profile, owner, fmt, steps, basis=True)


def header_ui(profile, owner, fmt, steps, *, basis=False):
    from scripts.studio_restart_checks import data, counts, PASSWORD
    from scripts.verify_header_upgrade import column_rows, snapshot
    from tempfile import TemporaryDirectory
    import subprocess

    zh = fmt == "xlsx"
    names = ["应结金额（澳元）", "实付金额", "应结金额", "实付金额（美元/欧元）", "实付金额（美元）",
             "金额甲", "金额乙"] if zh else ["amount_due (AUD)", "paid", "due", "paid (USD/EUR)",
                                          "amount_paid (USD)", "Invoice value", "Remittance"]
    with TemporaryDirectory() as tmp:
        files = []
        if basis:
            conflicts = (["应结金额（万元）", "应结金额（分）", "EURAmountDue", "已支付金额"]
                         if zh else ["Amount Due (USD thousands)", "AmountDueCents", "AUDAmountDue", "USDPaidAmount"])
            for i, label in enumerate(conflicts):
                rows, _ = column_rows(label, "10.00", "due", zh=zh)
                path = Path(tmp)/("conflict"+str(i)+"."+fmt)
                path.write_bytes(data["encode"](rows, fmt))
                files.append(str(path))
        from scripts.verify_measure_upgrade import sample
        for i, label in enumerate(measure_names(zh)):
            rows, _ = sample(label)
            path = Path(tmp)/(f"metric{i}."+fmt)
            path.write_bytes(data["encode"](rows, fmt))
            files.append(str(path))
        for i, name in enumerate(names):
            rows, _ = column_rows(name, "9.99" if i in (1, 3, 4, 6) else "10.00", "due", zh=zh)
            path = Path(tmp)/(f"source{i}."+fmt)
            path.write_bytes(data["encode"](rows, fmt))
            files.append(str(path))
        result = subprocess.run(["node", "scripts/monthly_brief_browser.cjs", tmp, "studio-f1"],
                                text=True, capture_output=True, timeout=345,
                                input=json.dumps(dict(pwd=PASSWORD, studio=dict(files=files, narrow=zh,
                                                 headers=True, measures=6, basis=basis)))+"\n")
        for line in result.stdout.splitlines():
            if "step" in json.loads(line):
                steps.append(json.loads(line)["step"])
        if result.returncode:
            print(result.stderr[-180:], flush=True)
        assert result.returncode == 0 and steps == (["basis"] if basis else []) + ["conflicts", "unknown", "direction"]
        assert snapshot(profile)[:5] == (2, 2, 2, 3, 1)
        counts(profile, 2)


def main():
    from scripts.studio_restart_checks import fresh, Web, Session, Fixtures
    from scripts import studio_state

    parser = argparse.ArgumentParser()
    modes = {"mapping": mapping, "browser": browser, "pairs": pairs, "pair-ui": pair_ui,
             "headers": headers, "header-ui": header_ui, "measures": measures,
             "amounts": amounts, "money-ui": money_ui,
             "revoked": revoked, "period": period, "review": review}
    parser.add_argument("gate", choices=modes)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    failed = False
    with args.out.open("x") as out:
        for fmt in ("csv", "xlsx"):
            start, steps = time.monotonic(), []
            row = dict(gate=args.gate, fmt=fmt, steps=steps)
            try:
                studio_state.free(8836)
                with fresh() as profile:
                    web = Web(profile.root)
                    try:
                        web.start()
                        modes[args.gate](profile, Session(Fixtures), fmt, steps)
                    finally:
                        web.stop()
            except Exception as error:
                import traceback
                failed = True
                row["error"] = type(error).__name__
                print([(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)])
            row["seconds"] = round(time.monotonic()-start, 3)
            print(json.dumps(row), file=out, flush=True)
            print(row, flush=True)
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()

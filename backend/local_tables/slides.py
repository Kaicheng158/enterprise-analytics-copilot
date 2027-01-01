"""Self-contained DrawingML snapshots. No macros, formulas, external objects or URLs."""

from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape
from decimal import Decimal as D
import re

from .reader import Stop, check
from .requirements import history_view

NS = "http://schemas.openxmlformats.org/"
REL = NS + "officeDocument/2006/relationships"
P = NS + "presentationml/2006/main"
A = NS + "drawingml/2006/main"
ATTR = f'xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{REL}"'
TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name="Canvas"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'


def relationships(*pairs):
    body = "".join(
        f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{target}"/>'
        for i, (kind, target) in enumerate(pairs, 1)
    )
    return f'<Relationships xmlns="{NS}package/2006/relationships">{body}</Relationships>'


def draw(text, idx, x, y, w, h, size, color, fill=None):
    def emu(px):
        return round(px * 9525)

    check(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", str(text)), "format")
    value = escape(str(text))
    background = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
    return f"""<p:sp><p:nvSpPr><p:cNvPr id="{idx}" name="Evidence {idx}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
<p:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{background}<a:ln><a:noFill/></a:ln></p:spPr>
<p:txBody><a:bodyPr anchor="ctr" lIns="0" rIns="0" tIns="0" bIns="0"><a:normAutofit/></a:bodyPr><a:lstStyle/>
<a:p><a:r><a:rPr lang="en-US" sz="{size*100}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="Arial"/></a:rPr><a:t>{value}</a:t></a:r></a:p></p:txBody></p:sp>"""


def unit(p, currency):
    m = p["metric"]
    if p.get("rate") or m.endswith("_pct") or m.startswith("wape_"):
        return "%"
    if m in (
        "units",
        "orders",
        "people",
        "active",
        "new",
        "repeat",
        "observed_units",
        "modeled_units",
        "residual",
    ):
        return "count"
    if m in ("duration", "delay"):
        return "days"
    if m in ("balanced", "budget"):
        return "points"
    if m in ("score", "turnover", "util") or m.startswith("driver_"):
        return "source scale"
    return currency if currency != "¤" else "source amount"


def method_advice(box, entry, revision, index, total):
    """Render the saved answer even when the file cannot support a backtest."""
    report = entry["report"]
    zh = bool(re.search(r"[\u3400-\u9fff]", entry["text"]))
    lang = int(zh)
    title = "预测方法建议" if zh else "FORECAST METHOD GUIDANCE"
    box("", 0, 0, 1280, 720, 1, "000000", "F4F7FB")
    box("", 0, 0, 1280, 9, 1, "000000", "2259CE")
    box(f"STUDIO     /     {title}                      {index:02} / {total:02}", 54, 30, 1170, 35, 14, "2259CE")
    box(entry["text"], 54, 75, 1170, 85, 26, "132B50")

    # A guidance page contains historical errors only. Never substitute a projection
    # for an error panel, or line up errors by their independent ranking positions.
    methods = {p["metric"]: p for p in report["panels"] if p["by"] == "method"}
    mae = next((methods[k] for k in ("mae_gross", "mae_net") if k in methods), None)
    notes = report["insights"]
    height = 448 / max(len(notes), 1)
    for i, pair in enumerate(notes):
        box(pair[lang], 54, 174 + i*height, 620 if mae else 1165, height - 6,
            17 if i == 0 else 15, "132B50" if i == 0 else "37577A")
    if mae:
        gross = mae["metric"] == "mae_gross"
        metric = ("Gross sales", "正向销售额") if gross else ("Net amount", "净交易额")
        heading = "历史回测误差" if zh else "Historical backtest errors"
        box("", 705, 175, 520, 445, 1, "000000", "FFFFFF")
        box(f"{heading} · {metric[lang]}", 725, 191, 480, 50, 16, "132B50")
        units = unit(mae, report["currency"])
        if zh and units == "source amount":
            units = "原表单位"
        relative = methods.get("wape_gross" if gross else "wape_net", {})
        rates = {row[0]: row[1] for row in relative.get("rows", []) if row[1] is not None}
        box("方法" if zh else "Method", 725, 252, 208, 40, 14, "37577A")
        box(f"MAE · {units}", 935, 252, 162, 40, 13, "37577A")
        if rates:
            box("WAPE", 1100, 252, 108, 40, 13, "37577A")
        names = {"last": ("Last value", "末值"), "mean7": ("7-day mean", "近七日均值"),
                 "week": ("Same day last week", "上周同日"),
                 "weekday8": ("8-week weekday mean", "八周同星期均值")}
        rows = sorted((row for row in mae["rows"] if row[1] is not None), key=lambda row: D(row[1]))
        step = 220 / max(len(rows), 1)
        for i, (method, error, *_) in enumerate(rows):
            y = 300 + i * step
            box(names[method][lang] if method in names else method, 725, y, 208, step, 13, "132B50")
            box(error, 935, y, 162, step, 13, "132B50")
            if rates:
                box(rates[method] + "%" if method in rates else "—", 1100, y, 108, step, 13, "132B50")
        box("误差越小，历史表现越好。未来表现仍需验证。" if zh else
            "Lower errors indicate better historical performance. Future accuracy remains uncertain.",
            725, 534, 480, 66, 13, "37577A")
    box(f"Revision {revision}   /   {report['rows']} input rows   /   local snapshot",
        54, 655, 1165, 34, 13, "37577A")


def page(entry, revision, index, total):
    report = entry["report"]
    parts = []

    def box(*args, **kw):
        parts.append(draw(args[0], len(parts) + 2, *args[1:], **kw))

    if report["topic"] == "forecast" and report.get("guidance") == "forecast-method-v1":
        method_advice(box, entry, revision, index, total)
        return slide(parts)
    if report["topic"] == "gap":
        box("STUDIO     /     EVIDENCE GAP", 54, 36, 1160, 58, 20, "2259CE")
        box(entry["text"], 54, 110, 1160, 205, 28, "132B50")
        reason = {
            "method": "Cannot meet method requirements. / 无法满足方法要求。",
            "method_target": "Specify the forecast. / 请指定预测项。",
            "cancelled": "Forecast cancelled. / 预测已取消。",
            "scope": "Scope cannot be verified. Resubmit. / 无法核对筛选范围，请重提。",
            "review": "Earlier forecast needs a new request. / 请重新提交旧预测问题。",
            "revised": "Replaced by a later request. / 后续请求已更正此项。",
        }.get(report.get("reason"), "Check scope and source fields. / 请核对范围和字段。")
        box("Not verified. " + reason, 54, 340, 1160, 85, 22, "37577A")
        box(f"Revision {revision}   /   {index} of {total}", 54, 655, 1165, 34, 13, "37577A")
        return slide(parts)
    panels = report["panels"]
    preferred = {
        "outlook": "mae_gross",
        "drivers": "profit_delta",
        "service": "balanced",
        "business": "sales",
        "profiles": "per_buyer",
        "seasonality": "unit_storage",
        "routes": "unit_inbound",
    }
    p = next((x for x in panels if x["metric"] == preferred.get(report["topic"])), panels[0])
    if report.get("coverage") and p["by"] == "method" and p["metric"] == "mae_gross":
        errors = [D(r[1]) for r in p["rows"] if r[1] is not None]
        winners = [r[0] for r in p["rows"] if r[1] is not None and D(r[1]) == min(errors)]
        if len(winners) == 1:
            # Keep a tied comparison intact. Never use future values to rank methods.
            wanted = "projection_" + winners[0] + "_gross"
            p = next((s for s in panels if s["metric"] == wanted), p)
    rows = [row for row in p["rows"] if row[1] is not None]
    if report["topic"] == "comparison" and p["by"] == "item" and report.get("focus"):
        rows.sort(key=lambda x: D(x[1]), reverse=report["focus"]["order"] == "high")
    if p["by"] == "method":
        rows.sort(key=lambda x: D(x[1]) if p["metric"].startswith(("mae_", "wape_")) else -D(x[1]))
    rank = p.get("ranking")
    selected = rows[:6] if rank or len(rows) <= 6 else [*rows[:3], *rows[-3:]]
    peak = max([abs(D(x[1])) for x in selected] + [D(".01")])
    box("", 0, 0, 1280, 720, 1, "000000", "F4F7FB")
    box("", 0, 0, 1280, 9, 1, "000000", "2259CE")
    box(
        "STUDIO     /     "
        + report["topic"].upper()
        + f"                       {index:02} / {total:02}",
        54,
        30,
        1170,
        35,
        14,
        "2259CE",
    )
    box(entry["text"], 54, 75, 1170, 85, 26, "132B50")
    desc = (
        p["metric"].replace("_", " ")
        + "   /   "
        + p["by"].replace("_", " ")
        + "   /   "
        + unit(p, report["currency"])
    )
    focus = report.get("focus", {})
    if focus.get("scope"):
        desc += "   /   " + focus["scope"][0]
    if p.get("label"):
        desc += "   /   " + p["label"]
    if p.get("change"):
        desc += "   /   Δ"
    if rows:
        if p["by"] in ("month", "quarter", "future", "year"):
            delta = D(rows[-1][1]) - D(rows[0][1])
            desc += f"    |    First to last Δ {delta:+}"
        elif p["by"] == "method" and p["metric"].startswith(("mae_", "wape_")):
            desc += "    |    Lower error is better"
        elif p["by"] == "frequency" or p["by"] == "band":
            desc += "    |    Positive lines only for order counts"
    box(desc, 54, 160, 1170, 45, 19, "132B50")
    box("", 715, 216, 2, 308, 1, "000000", "94A8C6")
    for i, row in enumerate(selected):
        y = 218 + i * 51
        v = D(row[1])
        width = float(abs(v) / peak) * 271
        box(row[0], 55, y, 360, 46, 15, "152D53")
        if width:
            box(
                "",
                716 - width if v < 0 else 716,
                y + 13,
                width,
                19,
                1,
                "000000",
                "C94F36" if v < 0 else "235CCF",
            )
        box(row[1], 1010, y, 216, 46, 15, "152D53")
    note = f"Showing {len(selected)} of {p['groups']} groups · one chart of {len(panels)}"
    if rank:
        note += " · " + ("lowest first" if rank["order"] == "low" else "highest first")
        if rank["ties"] > 1:
            note += f" · {rank['ties']} tied for first"
    elif len(rows) > 6:
        note += " · first and last three values"
    if scope := report.get("scope"):
        note += f" · {scope['op']} {scope['group']} · {scope['rows']} rows"
        if "orders" in scope:
            note += f" · {scope['orders']} orders"
    box(note, 55, 538, 1170, 30, 13, "37577A")
    note = "Observed data only. Association does not establish cause."
    if report.get("coverage"):
        a, b, c, d, e, f = report["coverage"]
        note = f"History {a} to {b} · test {e} to {f} · scenarios {report['forecast'][0]}–{report['forecast'][1]} are not actuals."
    elif report["topic"] in ("profiles", "orders"):
        note = "Order counts use positive lines and complete references. Check shared IDs and anonymous lines before targeting buyers."
    elif report["topic"] in ("region", "item"):
        note = "Compare reversal rates and sales volume before reallocating resources. A ranking does not establish cause."
    elif report.get("issues"):
        note = "Check source limitations in Studio before acting. No causal or profit guarantee."
    if report.get("ranking_limits"):
        note = " ".join([*(pair[0] for pair in report["ranking_limits"]), note])
    if report.get("inquiry"):
        findings = " ".join(pair[0] for pair in report["inquiry"])
        # Keep every limitation intact. The summary export in Studio carries
        # the full investigation when a long note cannot fit on this slide.
        if len(findings) + len(note) > 620:
            findings = (report["inquiry"][0][0] if len(report["inquiry"][0][0]) + len(note) <= 490
                        else "") + " See the analysis summary for all checks before acting."
        box(findings + " " + note, 55, 571, 1165, 78, 11, "132B50")
    else:
        box(note, 55, 583, 1165, 54, 15, "132B50")
    box(
        f"Revision {revision}   /   {report['rows']} input rows   /   local snapshot   /   reopen Studio for full evidence",
        55,
        655,
        1165,
        34,
        13,
        "37577A",
    )
    return slide(parts)


def slide(parts):
    return f'<p:sld {ATTR}><p:cSld><p:spTree>{TREE}{"".join(parts)}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'


def theme():
    colors = "".join(
        f'<a:{name}><a:srgbClr val="{color}"/></a:{name}>'
        for name, color in zip(
            "dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink".split(),
            "132B50 FFFFFF 37577A F4F7FB 235CCF C94F36 368578 6B49A2 4798C8 E49443 2259CE 6B49A2".split(),
        )
    )
    fonts = "".join(
        f'<a:{tag}><a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/></a:{tag}>'
        for tag in ("majorFont", "minorFont")
    )
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = f'<a:ln w="12700">{fill}<a:prstDash val="solid"/></a:ln>'
    style = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    return f'<a:theme xmlns:a="{A}" name="Studio"><a:themeElements><a:clrScheme name="Studio">{colors}</a:clrScheme><a:fontScheme name="Studio">{fonts}</a:fontScheme><a:fmtScheme name="Studio"><a:fillStyleLst>{fill*3}</a:fillStyleLst><a:lnStyleLst>{line*3}</a:lnStyleLst><a:effectStyleLst>{style*3}</a:effectStyleLst><a:bgFillStyleLst>{fill*3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>'


def snapshots(turns):
    """Mask replaced sections only along their signed ancestor chain."""
    replaced = {}
    rescaled = {}
    for item in turns.values():
        indices = item["report"].get("changed_forecasts")
        scope = item["report"].get("changed_scope")
        if not indices and not scope:
            continue
        key = item["previous"]
        for _ in range(len(turns)):
            if not key:
                break
            check(key in turns, "changed")
            replaced.setdefault(key, set()).update(indices or [])
            rescaled.setdefault(key, set()).update(scope or [])
            key = turns[key]["previous"]
        else:
            raise Stop("changed")
    result = []
    for key, entry in turns.items():
        report = history_view(entry["report"])
        indices = replaced.get(key, set()) if report is entry["report"] else set()
        scopes = rescaled.get(key,set()) if report is entry["report"] else set()
        if (indices or scopes) and report["topic"] == "brief":
            sections = list(report["sections"])
            for i in indices | scopes:
                old = sections[i]
                if i in scopes or (old["report"] or {}).get("topic") == "outlook":
                    sections[i] = dict(text=old["text"], report=None, missing=["revised"], extra=None)
            report = dict(report, sections=sections)
        elif scopes or (indices and report["topic"] == "outlook"):
            index = report["context"].get("detail_index")
            if index is None or index in scopes or index in indices:
                report = dict(topic="gap", reason="revised")
        result.append(dict(entry, report=report))
    return result


def export(entries, revision):
    expanded = []
    for entry in entries:
        if entry["report"]["topic"] != "brief":
            expanded.append(entry)
            continue
        for i, section in enumerate(entry["report"]["sections"], 1):
            text = f'#{i} · {section["text"]}'
            if section["report"]:
                expanded.append(dict(text=text, report=section["report"]))
            if section["missing"]:
                expanded.append(dict(text=text + " · " + ", ".join(section["missing"]), report={"topic": "gap", "reason": section["missing"][0]}))
            if section["extra"]:
                extra = section["extra"]
                expanded.append(dict(text=f'#{i} · {extra["text"]}', report=extra["report"]))
    entries = expanded
    check(0 < len(entries) <= 128, "quota")
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as z:
        overrides = []

        def add(path, xml, kind=None):
            if kind:
                overrides.append(
                    f'<Override PartName="/{path}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.{kind}+xml"/>'
                )
            z.writestr(path, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + xml)

        add("_rels/.rels", relationships(("officeDocument", "ppt/presentation.xml")))
        ids = ""
        rels = [("slideMaster", "slideMasters/slideMaster1.xml")]
        for i, entry in enumerate(entries, 1):
            add(f"ppt/slides/slide{i}.xml", page(entry, revision, i, len(entries)), "slide")
            add(
                f"ppt/slides/_rels/slide{i}.xml.rels",
                relationships(("slideLayout", "../slideLayouts/slideLayout1.xml")),
            )
            ids += f'<p:sldId id="{255+i}" r:id="rId{i+1}"/>'
            rels.append(("slide", f"slides/slide{i}.xml"))
        add("ppt/_rels/presentation.xml.rels", relationships(*rels))
        add(
            "ppt/presentation.xml",
            f'<p:presentation {ATTR}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
            "presentation.main",
        )
        empty = f"<p:cSld><p:spTree>{TREE}</p:spTree></p:cSld>"
        add(
            "ppt/slideLayouts/slideLayout1.xml",
            f'<p:sldLayout {ATTR} type="blank">{empty}</p:sldLayout>',
            "slideLayout",
        )
        add(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            relationships(("slideMaster", "../slideMasters/slideMaster1.xml")),
        )
        add(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            relationships(
                ("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml")
            ),
        )
        add("ppt/theme/theme1.xml", theme())
        overrides.append(
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        )
        color = '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        add(
            "ppt/slideMasters/slideMaster1.xml",
            f'<p:sldMaster {ATTR}>{empty}{color}<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
            "slideMaster",
        )
        add(
            "[Content_Types].xml",
            f'<Types xmlns="{NS}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>{"".join(overrides)}</Types>',
        )
    return stream.getvalue()

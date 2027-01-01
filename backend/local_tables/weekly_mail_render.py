"""Bilingual, self-contained email bodies for the synthetic weekly schedule.

Only a pre-authorized summary may be passed as report. No raw rows, contact
addresses, verification links, tracking resources or attachments are needed.
"""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from html import escape
import re


_NOTICE = {
    "register": ("验证注册邮箱", "Verify your registration email",
                 "请在注册页面输入下方验证码。注册后可自行选择是否订阅周报和风险提醒。",
                 "Enter this code when creating your account. Weekly reports and alerts are optional."),
    "verify": ("确认收件邮箱", "Verify your email",
               "在通知设置中输入下方验证码，确认此邮箱可以接收通知。",
               "Enter this code in Notifications to confirm your email address."),
    "report": ("经营周报", "Weekly business report",
               "周报已生成。请登录工作台查看指标变化和需要关注的商品。",
               "Your report is ready. Sign in to review the changes and products to check."),
    "risk": ("经营风险提醒", "Risk alert",
             "本周发现新的亏损风险。请在下次补货前登录工作台核对。",
             "A new loss risk was detected. Check the report before reordering."),
    "recovered": ("经营风险已解除", "Risk update",
                  "本周已无商品达到此前的风险阈值。请核对变化，暂不能据此判断原因。",
                  "No products met the risk threshold this week. Review changes before drawing conclusions."),
    "reminder": ("请更新本周数据", "Time to upload your spreadsheet",
                 "请在「每周分析」中上传最近两个完整周的销售明细，核对销售额、退款和成本。",
                 "Upload the last two complete weeks of sales data in Weekly analysis to review sales, refunds and costs."),
    "incomplete": ("周报待补齐数据", "Incomplete weekly data",
                   "数据未覆盖完整周期。请补齐缺少的记录，再运行每周分析。",
                   "The data does not cover both weeks. Fill in the missing records and run the check again."),
    "stale": ("周报等待数据更新", "Waiting for the latest data",
              "销售数据尚未更新到上周末。请等数据到齐后重新运行每周分析。",
              "The source has not caught up to Sunday. Run the check again when the data is ready."),
    "unavailable": ("周报暂时无法生成", "Weekly report unavailable",
                    "暂时无法读取销售数据。请核对数据源和访问权限后重试。",
                    "Sales data could not be read. Check the connection and permissions, then retry."),
}

_TABLE = 'cellpadding="0" cellspacing="0" border="0" width="100%"'
_FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',Arial,sans-serif"
_URL = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/studio/(?:#[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})?")


def _range(end, zh):
    first = end - timedelta(days=6)
    if zh:
        right = (str(end.year) + " 年 " if first.year != end.year else "") + f"{end.month} 月 {end.day} 日"
        return f"{first.year} 年 {first.month} 月 {first.day} 日 – {right}"
    return f"{first:%d %b %Y} – {end:%d %b %Y}"


def _money(value):
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]{1,20}\.\d{2}", value, re.ASCII):
        raise ValueError("Invalid weekly amount")
    return Decimal(value)


def _units(value):
    if type(value) is not int or not 0 <= value < 10**20:
        raise ValueError("Invalid weekly count")
    return Decimal(value)


def _summary(report, end, t, risk_only):
    """Compute exact deltas from stored aggregates. Never show ratios over a loss or zero."""
    if (report["currency"] != "AUD" or report["end"] != end.isoformat()
            or report["start"] != (end - timedelta(days=13)).isoformat()):
        raise ValueError("Unexpected reporting period or currency")
    text, rows = [], []
    labels = [t("指标", "Metric"), t("本周", "This week"), t("较上周", "Change")]
    for key, label in (("contribution", t("贡献额", "Contribution")),
                       ("sales", t("退款前销售额", "Sales before refunds")),
                       ("units", t("发货件数", "Units shipped"))):
        number, fmt = (_units, ",.0f") if key == "units" else (_money, ",.2f")
        current, prior = (number(report[p][key]) for p in ("current", "prior"))
        delta = current - prior
        signed = format(delta, ("+" if delta else "") + fmt)
        ratio = ""
        if prior > 0:
            percent = (delta * 100 / prior).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            ratio = f"{percent:+.1f}%" if percent else "0.0%"
        color = "#167263" if delta > 0 else "#A44121" if delta < 0 else "#536881"
        previous = t("上周 ", "Prior ") + format(prior, fmt)
        amount = format(current, fmt)
        text.append(f"{label}  {amount}  ·  {previous}  ·  {signed}" + (f" ({ratio})" if ratio else ""))
        rows.append(f"""
<tr>
  <td style="border-bottom:1px solid #E4EBF2;padding:12px 3px 12px 0;font-size:14px">{label}</td>
  <td align="right" style="border-bottom:1px solid #E4EBF2;padding:12px 0;font-size:17px">
    <b>{amount}</b><br><span style="font-size:12px;color:#526982">{previous}</span></td>
  <td align="right" style="border-bottom:1px solid #E4EBF2;padding:12px 0;font-size:15px;color:{color}">
    <b>{ratio or signed}</b>{f'<br><span style="font-size:12px">{signed}</span>' if ratio else ''}</td>
</tr>""")

    blocks = [f"""<table {_TABLE} style="table-layout:fixed;color:#1C3854;line-height:1.4;overflow-wrap:anywhere">
<tr style="color:#546E89;font-size:12px">
  <th align="left" width="34%">{labels[0]} · AUD</th>
  <th align="right" width="36%">{labels[1]}</th>
  <th align="right" width="30%">{labels[2]}</th>
</tr>{''.join(rows)}</table>"""]
    text.insert(0, t("本周经营指标 · AUD", "Week in numbers · AUD"))
    findings = sorted(report["findings"], key=lambda item: item["kind"] != "risk")
    for item in findings:
        risk = item["kind"] == "risk"
        if risk_only and not risk:
            continue
        product = item["product"]
        if not isinstance(product, str) or not product.isprintable() or not product.strip():
            raise ValueError("Invalid product name")
        units = _units(item["units"])
        if risk:
            color, bg = "#A34726", "#FFF4EB"
            title = t("亏损风险", "Loss risk")
            amount = _money(item["contribution"])
            detail = t(f"发货 {units:,} 件，贡献额为 {amount:,.2f} 澳元。补货前核对退款和单件成本。",
                       f"{units:,} units shipped with AUD {amount:,.2f} contribution. Check refunds and unit costs before reordering.")
        elif item["kind"] == "opportunity":
            color, bg = "#116859", "#EDF8F4"
            title = t("增长机会", "Growth opportunity")
            amount = _money(item["impact"])
            detail = t(f"发货 {units:,} 件，贡献额比上周增加 {amount:,.2f} 澳元。增加备货前请核对库存和需求。",
                       f"{units:,} units shipped. Contribution grew by AUD {amount:,.2f}. Check inventory and demand before buying more.")
        else:
            raise ValueError("Unknown finding")
        text.extend(["", f"{title}  ·  {product}", detail])
        blocks.append(f"""<div style="background-color:{bg};border-left:3px solid {color};border-radius:5px;
padding:13px 16px;margin-top:14px;overflow-wrap:anywhere">
<b style="color:{color};font-size:15px">{title} &nbsp;·&nbsp; {escape(product)}</b>
<p style="margin:4px 0 0;font-size:14px;line-height:1.65;color:#27435C">{detail}</p></div>""")
    if not findings and not risk_only:
        message = t("本周没有符合筛选条件的风险或机会。", "No risks or opportunities met the criteria this week.")
        blocks.append(f'<p style="font-size:14px">{message}</p>')
        text.extend(["", message])
    formula = t("贡献额 = 退款前销售额 − 已结算退款 − 净变动成本。未扣除固定成本。",
                "Contribution = sales before refunds − settled refunds − net variable costs. Fixed costs are excluded.")
    text.extend(["", formula])
    blocks.append(f'<p style="margin:16px 0 0;font-size:12px;line-height:1.6;color:#526982">{formula}</p>')
    return "\n".join(text), "".join(blocks)


def render(kind, *, lang="zh", end="", report=None, code="", url="", alert=False, sample=False):
    """Return a private subject and equivalent text/plain and text/html bodies."""
    if kind not in _NOTICE or lang not in ("zh", "en") or type(alert) is not bool:
        raise ValueError("Unsupported email settings")
    if type(sample) is not bool or (sample and kind != "report"):
        raise ValueError("Only reports can be sampled")
    zh = lang == "zh"

    def t(cn, en):
        return cn if zh else en

    verify = kind in ("verify", "register")
    cn, en, zh_intro, en_intro = _NOTICE[kind]
    title, intro = t(cn, en), t(zh_intro, en_intro)
    if kind == "report" and alert:
        title = t("经营周报与风险提醒", "Weekly report and risk alert")
        intro = t("本周有新的经营风险，请登录工作台核对。", "A new risk was flagged. Sign in to review it.")
    if sample:
        title += t(" · 样信", " · Sample")
        if report is None:
            intro = t("当前仅发送通知。如需试收经营数字和商品名称，请在通知设置中开启「附上经营数据摘要」，再发送样信。",
                      "This sample is notice only. Choose “Include business figures” in Notifications and send another sample to preview the numbers and products.")
    demo = t("合成数据演示", "Synthetic demo")
    if kind == "register":
        demo = t("账号注册", "Account registration")
    subject = f"Analytics Copilot · {title}"
    period = ""
    body = html = ""
    if verify:
        if not re.fullmatch(r"[0-9]{6}", code):
            raise ValueError("Invalid verification code")
        footer = t("验证码 10 分钟内有效，请勿转发。若非本人操作，请忽略此邮件。",
                   "This code expires in 10 minutes. Do not share it. If you did not request it, ignore this email.")
        body = code
        html = f'<div style="font-size:30px;letter-spacing:6px;font-weight:bold;text-align:center">{code}</div>'
    else:
        footer = t("你已开启邮件通知。如需修改或停用，请前往工作台的「每周分析 → 分析设置 → 每周提醒」。",
                   "You opted in to email. Change or turn off delivery in Studio under Weekly analysis → Analysis settings → Weekly reminders.")
        if sample:
            footer = t("这封一次性周报样信使用合成数据，不会为你开通定期邮件。",
                       "This one-time sample uses synthetic data. You have not been subscribed to recurring emails.")
        if not end and kind in ("risk", "report") and report is not None:
            end = report["end"]
        last = date.fromisoformat(end) if end else None
        if last:
            period = _range(last, zh)
        if kind in ("risk", "report") and report is not None:
            body, html = _summary(report, last, t, kind == "risk")
            intro = t("发现新的亏损风险，请先核对相关商品。", "A new loss risk needs your attention.") if (
                kind == "risk" or alert) else ""

    plain = ["Analytics Copilot  ·  " + demo, "", title]
    if period:
        plain.append(period)
    if intro:
        plain.append(intro)
    if body:
        plain.extend(["", body])
    cta = ""
    if sample and code != "":
        # Existing local accounts may verify delivery with one synthetic sample.
        # Keep this separate from registration codes and recurring messages.
        if (not alert or report is None or url or type(code) is not str
                or not re.fullmatch(r"[0-9]{6}", code)):
            raise ValueError("Invalid sample verification")
        label = t("通知收件验证码", "Notification email verification code")
        notice = t("此验证码仅用于验证通知收件邮箱，10 分钟内有效，不会更改登录方式。请勿转发。若非本人操作，请忽略。",
                   "This code only verifies your notification email. It expires in 10 minutes and does not change your sign-in. "
                   "Do not forward it. Ignore it if you did not request it.")
        plain.extend(["", label, code, notice])
        html += f"""<div style="margin-top:20px;padding:16px;background-color:#F1F6FD;border-radius:8px">
<b style="font-size:14px">{label}</b>
<div style="margin:8px 0;font-size:26px;letter-spacing:5px;font-weight:bold">{code}</div>
<div style="font-size:13px;line-height:1.6;color:#415975">{notice}</div></div>"""
    if url and not verify:
        match = _URL.fullmatch(url)
        if not match or int(match[1]) > 65535:
            raise ValueError("Invalid Studio link")
        label = t("打开工作台", "Open Studio")
        plain.extend(["", label, url])
        cta = f"""<div style="margin-top:20px"><a href="{escape(url)}" target="_blank" rel="noopener noreferrer"
style="display:inline-block;background-color:#1D3B58;border-radius:8px;padding:12px 22px;color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:bold">{label} &nbsp; →</a></div>"""
    plain.extend(["", footer])
    heading = f'<div style="font-size:13px;color:#466788;margin-bottom:5px">{period}</div>' if period else ""
    note = f'<p style="font-size:14px;line-height:1.6;margin:8px 0 0;color:#415975">{intro}</p>' if intro else ""
    markup = f"""<!doctype html>
<html lang="{'zh-CN' if zh else 'en'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title></head>
<body style="margin:0;background-color:#F1F5FA;color:#1B354F;{_FONT}">
<table role="presentation" {_TABLE} style="background-color:#F1F5FA">
<tr><td align="center" style="padding:18px 8px">
<table role="presentation" {_TABLE} style="max-width:636px;table-layout:fixed;border:1px solid #DFE8F2;border-radius:16px;background-color:#FFFFFF;{_FONT};color:#1B354F">
<tr><td style="padding:19px 5%">
<table role="presentation" {_TABLE}><tr><td style="font-size:15px;color:#1B354F">
<span style="display:inline-block;text-align:center;width:19px;height:19px;border:3px solid #7096C5;border-radius:50%;color:#EB955A;font-size:17px;line-height:19px;vertical-align:middle">●</span>
<b>Analytics Copilot</b></td>
<td align="right" style="font-size:12px;color:#576D86">{demo}</td></tr></table>
</td></tr>
<tr><td align="left" style="background-color:#F1F6FD;background-image:linear-gradient(110deg,#EDF5FF,#F6F8FC 60%,#FFF2E6);padding:21px 5%">
{heading}<h1 style="font-size:23px;line-height:1.35;letter-spacing:-.4px;text-wrap:balance;margin:0;color:#193653">{title}</h1>{note}
</td></tr>
{f'<tr><td align="left" style="padding:22px 5%">{html}{cta}</td></tr>' if html or cta else ''}
<tr><td align="left" style="border-top:1px solid #E4EBF2;padding:17px 5%;font-size:12px;color:#546A82;line-height:1.6">{footer}</td></tr>
</table></td></tr></table></body></html>"""
    return subject, "\n".join(plain), markup

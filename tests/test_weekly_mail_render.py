"""Public synthetic fixtures for MON-08. No delivery, browser session or live data."""

from datetime import date
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from html.parser import HTMLParser
from unittest import TestCase

from backend.local_tables.weekly_feed import _report
from backend.local_tables.weekly_mail_render import render
from tests.test_weekly_feed import periods


END = date(2026, 1, 18)
URL = "http://127.0.0.1:18850/studio/#00000000-0000-0000-0000-000000000001"


class Content(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags, self.links, self.text = [], [], []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for key, value in attrs:
            if key in ("href", "src"):
                self.links.append(value)

    def handle_data(self, data):
        self.text.append(data)


class WeeklyMailRenderTests(TestCase):
    def setUp(self):
        self.report = _report(list(periods()), END)

    def test_agreement_across_parts_and_locales(self):
        for lang in ("zh", "en"):
            sub, plain, html = render("report", lang=lang, report=self.report, alert=True, url=URL)
            page = Content(html)
            self.assertEqual(page.links, [URL])
            self.assertIn("风险" if lang == "zh" else "risk", sub)
            for value in ("Cloud Tote", "Day Pack", "140", "-210.00", "861.00", "609.00",
                          "+252.00", "+41.4%", "4,830.00", "+13.1%", "+12.1%", "259", "231",
                          "合成数据演示" if lang == "zh" else "Synthetic demo",
                          "每周分析 → 分析设置 → 每周提醒" if lang == "zh"
                          else "Weekly analysis → Analysis settings → Weekly reminders",
                          "未扣除固定成本" if lang == "zh" else "Fixed costs are excluded"):
                self.assertIn(value, plain)
                self.assertIn(value, "".join(page.text))
                self.assertNotIn(value, sub)
            self.assertLess(html.index("Cloud Tote"), html.index("Day Pack"))
            self.assertIn("2026 年 1 月 12 日" if lang == "zh" else "12 Jan 2026", html)
            self.assertNotIn("2026-01-05", plain)

    def test_sample_has_risk_and_does_not_claim_subscription(self):
        for lang in ("zh", "en"):
            sub, text, html = render("report", lang=lang, report=self.report, alert=True, sample=True)
            self.assertIn("样信" if lang == "zh" else "Sample", sub)
            self.assertIn("风险" if lang == "zh" else "risk", sub)
            for source in (text, html):
                self.assertIn("一次性周报样信" if lang == "zh" else "one-time sample", source)
                self.assertIn("不会为你开通定期邮件" if lang == "zh" else "not been subscribed", source)
                self.assertNotIn("已开启" if lang == "zh" else "opted in", source)
                self.assertIn("-210.00", source)
            self.assertFalse(Content(html).links)
        _, text, html = render("report", alert=True, sample=True, end=END.isoformat())
        for source in (text, html):
            self.assertIn("仅发送通知", source)
            self.assertNotIn("本周有新的经营风险", source)
            self.assertNotIn("Cloud Tote", source)
        with self.assertRaises(ValueError):
            render("verify", code="123456", sample=True)

    def test_one_time_mailbox_proof_follows_synthetic_report(self):
        for lang in ("zh", "en"):
            args = dict(lang=lang, report=self.report, sample=True, alert=True)
            original = render("report", **args)
            subject, text, html = render("report", code="001234", **args)
            self.assertEqual(subject, original[0])
            self.assertNotIn("001234", subject)
            self.assertFalse(Content(html).links)
            self.assertEqual(text.splitlines().count("001234"), 1)
            for source in (text, "".join(Content(html).text)):
                self.assertEqual(source.count("001234"), 1)
                self.assertLess(source.index("Cloud Tote"), source.index("001234"))
                for message in (("仅用于验证通知收件邮箱", "10 分钟", "请勿转发", "不会更改登录", "不会为你开通定期邮件")
                                if lang == "zh" else ("only verifies", "10 minutes", "Do not forward",
                                                      "does not change your sign-in", "not been subscribed")):
                    self.assertIn(message, source)
            self.assertNotIn("001234", "".join(original))

    def test_sample_code_strictly_limited_to_detailed_link_free_preview(self):
        args = dict(sample=True, alert=True, report=self.report)
        for code in ("00123", "0012345", "12<34>", "１２３４５６", "001234\\n", None, 123456, False):
            with self.assertRaises(ValueError):
                render("report", code=code, **args)
        for change in (dict(url=URL), dict(report=None), dict(alert=False)):
            with self.assertRaises(ValueError):
                render("report", code="001234", **(args | change))
        for kind in ("report", "risk"):
            self.assertNotIn("001234", "".join(render(kind, report=self.report, alert=True, code="001234")))

    def test_verification_code_private_in_both_bodies(self):
        sub, plain, html = render("verify", code="001234", report=self.report, url=URL)
        self.assertNotIn("001234", sub)
        for source in (plain, html):
            self.assertEqual(source.count("001234"), 1)
            self.assertIn("10 分钟", source)
            self.assertNotIn(URL, source)
            self.assertNotIn("861", source)
        for bad in ("00123", "0012345", "12<34>", "１２３４５６", "001234\n"):
            with self.assertRaises(ValueError):
                render("verify", code=bad)

    def test_status_only_modes_never_replay_stale_numbers(self):
        for kind in ("report", "risk", "recovered", "reminder", "incomplete", "stale", "unavailable"):
            payload = None if kind in ("report", "risk") else self.report
            sub, plain, html = render(kind, end=END.isoformat(), report=payload, code="001234")
            for source in (sub, plain, html):
                for value in ("Cloud Tote", "Day Pack", "861.00", "210.00", "001234"):
                    self.assertNotIn(value, source)
            self.assertFalse(Content(html).links)
            self.assertIn("2026 年 1 月 12 日", plain)

    def test_risk_only_does_not_add_opportunities(self):
        _, plain, html = render("risk", report=self.report)
        for source in (plain, html):
            self.assertNotIn("Day Pack", source)
            self.assertIn("Cloud Tote", source)

    def test_no_growth_rate_over_nonpositive_base_and_no_floating_point_loss(self):
        self.report["current"].update(contribution="900719925474099.02", sales="200.00", units=0)
        self.report["prior"].update(contribution="-0.01", sales="0.00", units=0)
        self.report["findings"] = []
        _, plain, html = render("report", lang="en", report=self.report)
        self.assertNotIn("%", plain)
        self.assertNotIn("%", "".join(Content(html).text))
        for source in (plain, html):
            self.assertIn("900,719,925,474,099.02", source)
            self.assertIn("+900,719,925,474,099.03", source)
            self.assertIn("No risks or opportunities", source)

    def test_invalid_summary_or_mismatched_week_rejected(self):
        with self.assertRaises(ValueError):
            render("report", report=self.report, end="2026-01-25")
        self.report["current"]["sales"] = "NaN"
        with self.assertRaises(ValueError):
            render("report", report=self.report)
        with self.assertRaises(ValueError):
            render("unknown")

    def test_only_fixed_local_navigation_and_static_markup(self):
        name = '<img src="https://example.org/track"><script>alert(1)</script>'
        self.report["findings"][0]["product"] = name
        sub, plain, html = render("report", report=self.report, url=URL)
        self.assertNotIn(name, sub)
        self.assertIn(name, plain)
        self.assertNotIn(name, html)
        page = Content(html)
        self.assertIn(name, "".join(page.text))
        self.assertEqual(page.links, [URL])
        self.assertFalse(set(page.tags).intersection({"img", "script", "link", "svg", "iframe", "form"}))
        for bad in ("javascript:alert(1)", "//bad", URL + '" onclick="bad', URL + "\n", URL + "?key=bad",
                    "http://127.0.0.1:8000@bad/studio/", "http://127.0.0.1:99999/studio/"):
            with self.assertRaises(ValueError):
                render("report", url=bad)

    def test_multipart_utf8_round_trip(self):
        sub, plain, html = render("report", report=self.report)
        mail = EmailMessage(policy=policy.SMTP)
        mail["Subject"] = sub
        mail.set_content(plain)
        mail.add_alternative(html, subtype="html")
        received = BytesParser(policy=policy.default).parsebytes(mail.as_bytes())
        self.assertEqual(received["Subject"], sub)
        for fmt, original in (("plain", plain), ("html", html)):
            part = received.get_body(preferencelist=(fmt,))
            self.assertEqual(part.get_content().replace("\r\n", "\n").strip(), original)

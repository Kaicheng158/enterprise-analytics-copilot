"""Public synthetic rubric. Tests below use a recording opener, never a paid account."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from backend.local_tables import business_pulse, decision_scope, engine, live_studio, practice_access
from backend.local_tables.operating_fixture import workbook
from backend.local_tables.practice_access import PracticeAccess
from backend.local_tables.reader import Stop
from tests import test_model_access as fixture

QUESTIONS = (
    "我没时间逐项翻账，哪款货把店里的进账往下拽了？先查什么？",
    "Was it just one day?",
    "如果优先考虑利润呢？",
    "为什么？",
    "排除它之后呢？",
)


def proposal(i):
    return dict(task=("pulse", "stability", "refine", "refine", "refine")[i],
                metric=("sales", "none", "profit", "none", "none")[i],
                by="none" if i else "item", order="high" if i else "low",
                drivers=i in (0, 1, 3), decision=i == 0, checks=[] if i else ["units", "profit"])


def exercise(access, user, root, before, after):
    if not __debug__:
        raise RuntimeError("Assertions required")
    path = Path(root) / "synthetic-investigation.xlsx"
    path.write_bytes(workbook())
    digest = sha256(path.read_bytes()).digest()
    data = engine.analyze(path, [0], lambda *_: None)
    assert data["rows"] == 28

    def verify():
        assert sha256(path.read_bytes()).digest() == digest

    def recalc(filters):
        verify()
        return decision_scope.recalculate(path, [0], dict(sources=data["sources"], excluded=[]), filters)

    prior = None
    version = access.view(user)["version"]
    for index, question in enumerate(QUESTIONS):
        before(index)
        parent = prior["planning"]["receipt"] if prior else "start"
        revision = sha256(("operating-trial-v1/" + parent).encode() + digest).hexdigest()
        report = access.ask(user, version, "platform", data, question, revision, verify,
                            prior_report=prior, rescope=recalc)
        after(index, report, data)
        plan = report["planning"]
        assert plan["provider"] == "deepseek" and plan["model"] == "deepseek-flash"
        assert not report["focus"]["local"] and report["focus"]["followup"] is bool(index)
        assert report["focus"]["pulse"] == "fortnight"
        metric = "sales" if index < 2 else "profit"
        assert report["focus"]["metric"] == metric
        assert report["rows"] == (14 if index == 4 else 28)
        panel = report["panels"][0]
        assert panel["metric"] == metric and panel["by"] == "item"
        assert panel["value"] == ("-595.00", "-595.00", "-490.00", "-490.00", "210.00")[index]
        expected = {"A": "-875.00", "B": "280.00"} if index < 2 else {"A": "-700.00", "B": "210.00"}
        if index == 4:
            expected.pop("A")
            assert report["context"]["filters"]["item"] == ["exclude", "A"]
        assert {k: v for k, v, *_ in panel["rows"]} == expected
        notes = " ".join(note[1] for note in report["insights"])
        if index == 0:
            assert plan["plan"]["task"] == "pulse"
            assert "销量变化对应约 -700.00" in notes and "均价差异约 -175.00" in notes and "不能确定因果" in notes
            assert len(report["inquiry"]) >= 2 and report["focus"]["paired"]
        if index == 1:
            assert "7 组下降" in report["insights"][0][1] and "-750.00" in report["insights"][0][1]
        if index == 3:
            assert all(x in notes for x in ("-875.00", "成本变化 -175.00", "其余 1 款商品合计变化 +210.00"))
        prior = report


class PracticeDeepSeekTests(TestCase):
    def setUp(self):
        base = self.base = fixture.ModelAccessTests()
        self.addCleanup(base.doCleanups)
        base.setUp()
        tag = live_studio.owner_tag(base.profile, base.user.user_id)
        self.access = PracticeAccess(base.profile, base.access.platform, base.profile.root, tag)
        self.access.path = base.path
        self.addCleanup(self.access.close)

    def test_five_turn_changes_with_minimal_egress_and_shared_account_count(self):
        base = self.base
        self.assertFalse(business_pulse.request(QUESTIONS[0], None))

        def before(i):
            base.proposal = proposal(i)

        def after(i, report, data):
            self.assertEqual(len(base.requests), i + 1)
            self.assertEqual(base.access.view(base.user)["platform"]["remaining"], 4 - i)
            messages = json.loads(base.requests[-1].data)["messages"]
            self.assertEqual(len(messages), 2)
            self.assertEqual(messages[0]["content"], live_studio.PROMPT)
            self.assertEqual(json.loads(messages[1]["content"]),
                             {"question": QUESTIONS[i], "catalog": live_studio.catalog(data)})

        exercise(self.access, base.user, base.profile.root, before, after)

    def test_cannot_use_someone_elses_subscription_or_bind_a_standalone_fragment(self):
        base = self.base
        other = SimpleNamespace(user_id=uuid4(), session_id=uuid4())
        for user, text, reason in [(other, QUESTIONS[0], "live_off"),
                                   (base.user, QUESTIONS[1], "live_context")]:
            with self.assertRaisesRegex(Stop, reason):
                self.access.ask(user, self.access.view(user)["version"], "platform", base.data,
                                text, "0"*64, lambda: None)
        self.assertFalse(base.requests)
        self.assertEqual(self.access.view(other)["platform"]["remaining"], 0)
        self.assertEqual(self.access.view(base.user)["platform"]["remaining"], 5)

    def test_pairing_binds_private_paths_and_does_not_copy_or_issue_a_grant(self):
        base = self.base
        root = base.profile.root
        home = root / "fixed"
        home.mkdir(mode=0o700)
        p = SimpleNamespace(root=home, origin="http://127.0.0.1:18854", signing="fictional")
        location = home / "deepseek.json"
        secret = root / ".env"
        secret.write_text("DEEPSEEK_API_KEY=" + base.host)
        secret.chmod(0o600)
        mapping = dict(ledger_root=str(root), credentials_file=str(secret), account=self.access.account)
        with (patch.object(practice_access, "PRACTICE_HOME", home),
              patch.object(practice_access.StudioProfile, "load", return_value=p),
              patch.object(practice_access, "profile_port", return_value=8846),
              patch.object(practice_access, "ALLOWANCE", base.path)):
            with self.assertRaises(FileNotFoundError):
                practice_access.load_access(p)
            location.write_text(json.dumps(mapping))
            location.chmod(0o600)
            loaded = practice_access.load_access(p)
            self.addCleanup(loaded.close)
            self.assertEqual(loaded.account, self.access.account)
            self.assertEqual(loaded.ledger_root, root)
            self.assertEqual([location], list(home.iterdir()))
            self.assertNotIn(base.host, location.read_text())
            location.chmod(0o644)
            with self.assertRaises(ValueError):
                practice_access.load_access(p)
            location.chmod(0o600)
            location.write_text(json.dumps(dict(mapping, ledger_root=str(home))))
            with self.assertRaisesRegex(Stop, "live_off"):
                practice_access.load_access(p)
        self.assertFalse(base.requests)

    def test_follow_up_cannot_invent_a_new_objective_or_turn_a_ranking_into_a_change(self):
        base = self.base
        path = base.profile.root / "change.xlsx"
        path.write_bytes(workbook())
        data = engine.analyze(path, [0], lambda *_: None)
        version = self.access.view(base.user)["version"]

        def ask(text, task, metric, parent=None):
            base.proposal = dict(task=task, metric=metric, by="item" if task == "pulse" else "none",
                                 order="low" if task == "pulse" else "high", drivers=True,
                                 decision=False, checks=[])
            revision = sha256(str(len(base.requests)).encode()).hexdigest()
            return self.access.ask(base.user, version, "platform", data, text, revision, lambda: None,
                                    prior_report=parent, rescope=lambda filters: decision_scope.recalculate(
                                        path, [0], dict(sources=data["sources"], excluded=[]), filters))

        prior = ask("哪个商品拖累了利润？", "pulse", "profit")
        self.assertEqual(prior["panels"][0]["rows"][0][0], "A")
        for question in ("为什么？", "排除它"):
            with self.assertRaisesRegex(Stop, "live_metric"):
                ask(question, "refine", "sales", prior)
        with self.assertRaisesRegex(Stop, "live_ambiguous"):
            ask("哪个商品利润最高？", "pulse", "profit", prior)
        ranking = ask("哪个商品利润最高？", "refine", "profit", prior)
        self.assertNotIn("pulse", ranking["focus"])
        self.assertEqual(ranking["focus"]["order"], "high")
        self.assertEqual(ranking["panels"][0]["rows"][0][:2], ["B", "2310.00"])

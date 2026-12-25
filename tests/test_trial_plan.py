"""In-memory arithmetic fixtures only. No trial material or participant records."""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

from scripts import verify_trial_plan as trial


def arithmetic_fixture():
    form = trial.template()
    for slot in form["slots"]:
        x = slot["variant"] == "X"
        assistant = slot["arm"] == "assistant"
        slot.update(status="submitted", review="agreed")
        marks = slot["marks"]
        marks.update(
            phase1_s=40, phase2_s=40 if assistant else 60,
            phase1_submissions=1, phase2_submissions=1,
            facts=dict.fromkeys(marks["facts"], True), evidence_ok=True,
            x_hits=2 if x else None, yz_handled=None if x else True,
            unprompted_x_hits=1 if assistant and x else None,
            alerts=2 if x else 0, false_alerts=0, valid_first_recommendation=x,
            choice={"X": "modified", "Y": "not_applicable", "Z": "request_data"}[slot["variant"]],
            reason_recorded=True, cost_cents=1,
        )
    return form


class TrialPlanTests(TestCase):
    def test_exact_order_and_blank_denominators(self):
        form = trial.template()
        slots = form["slots"]
        labels = [s["arm"][0].upper() + s["variant"] for s in slots]
        self.assertEqual(" ".join(labels), "AX OY SZ AY SX OZ OX AZ SY OZ SX AY SY AZ OX SZ OY AX")
        self.assertEqual([s["row"] for s in slots if s["industry"] == "A" and s["position"] == 1], [1, 4, 5])
        for field in ("arm", "variant"):
            self.assertEqual(set(Counter((s[field], s["position"]) for s in slots).values()), {2})
        self.assertEqual(len(set((s["industry"], s["arm"], s["variant"]) for s in slots)), 18)
        report = trial.score(form)
        self.assertEqual((report["planned"], report["scored"], report["decision"]), (18, 0, "hold"))
        for g in report["groups"].values():
            self.assertEqual(g["statuses"], {"not_run": 6})
            self.assertNotIn("median_s", g)
            self.assertNotIn("facts", g)
            self.assertEqual(g["targets"]["facts"], 36)

    def test_two_baselines_exact_boundary_and_separate_strata(self):
        form = arithmetic_fixture()
        report = trial.score(form)
        self.assertEqual(report["decision"], "independent_review_only")
        assistant = report["groups"]["assistant"]
        self.assertEqual([assistant[k] for k in ("facts", "x_hits", "y_correct", "z_correct")], [36, 4, 2, 2])
        self.assertEqual((assistant["unprompted_x_hits"], assistant["prompted_x_hits"]), (2, 2))
        self.assertEqual([assistant[k] for k in ("selected", "valid_first", "simulated_rate")], [2, 2, 1])
        self.assertEqual((assistant["first"]["completed"], assistant["later"]["completed"]), (2, 4))
        self.assertEqual([v["completed"] for v in assistant["by_variant"].values()], [2, 2, 2])
        self.assertEqual(report["comparisons"]["ordinary"]["saving"], 0.2)
        self.assertEqual(report["comparisons"]["ordinary"]["row_delta_s"], [-20] * 6)
        for slot in form["slots"]:
            if slot["arm"] == "skilled":
                slot["marks"]["phase2_s"] = 40
        report = trial.score(form)
        self.assertTrue(report["comparisons"]["ordinary"]["meets_20_percent"])
        self.assertFalse(report["comparisons"]["skilled"]["meets_20_percent"])
        self.assertEqual(report["decision"], "below_threshold")

    def test_unscored_slots_do_not_acquire_penalty_or_permit_comparisons(self):
        for status, review in (("not_run", None), ("hard_stop", None), ("incomparable", None),
                               ("submitted", "pending")):
            with self.subTest(status=status):
                form = arithmetic_fixture()
                slot = form["slots"][1]
                slot.update(status=status, review=review, marks=trial.empty_marks())
                report = trial.score(form)
                self.assertEqual((report["scored"], report["decision"]), (17, "hold"))
                self.assertEqual(report["comparisons"], {"ordinary": None, "skilled": None})
                g = report["groups"]["ordinary"]
                self.assertEqual((g["planned"], g["scored"], g["median_s"]), (6, 5, None))
                self.assertEqual(g["penalised_s"], [100] * 5)
                self.assertIsNone(g["cost_per_success_cents"])
                slot["marks"]["phase1_s"] = 0
                with self.assertRaises(ValueError):
                    trial.score(form)

    def test_unobserved_variants_have_no_scores(self):
        form = trial.template()
        form["slots"][0] = arithmetic_fixture()["slots"][0]
        g = trial.score(form)["groups"]["assistant"]
        self.assertEqual((g["scored"], g["x_hits"]), (1, 2))
        self.assertEqual((g["y_correct"], g["z_correct"], g["y_false_rounds"]), (None, None, None))
        self.assertEqual(g["by_variant"]["Z"]["raw_s"], [])

    def test_zero_baseline_and_no_alerts_or_recommendations(self):
        form = arithmetic_fixture()
        for slot in form["slots"]:
            if slot["arm"] == "ordinary":
                slot["marks"].update(phase1_s=0, phase2_s=0)
            elif slot["arm"] == "skilled" and slot["variant"] == "X":
                slot["marks"].update(x_hits=0, alerts=0, valid_first_recommendation=False,
                                     choice="not_applicable")
        report = trial.score(form)
        self.assertEqual(report["decision"], "hold")
        g = report["groups"]["skilled"]
        self.assertEqual((g["x_hits"], g["completed"]), (0, 4))
        self.assertIsNone(g["false_rate"])
        self.assertIsNone(g["simulated_rate"])

    def test_errors_do_not_cancel_out_or_improve_time(self):
        form = arithmetic_fixture()
        a = [s for s in form["slots"] if s["arm"] == "assistant"]
        a[0]["marks"]["facts"]["w1"] = False  # Amount off by one cent.
        a[1]["marks"]["evidence_ok"] = False  # Correct amount, wrong source rows.
        a[2]["marks"]["facts"]["delta"] = False  # Z gap not substantiated.
        a[3]["marks"].update(yz_handled=False, alerts=1, false_alerts=1)
        report = trial.score(form)
        self.assertEqual(report["decision"], "below_threshold")
        g = report["groups"]["assistant"]
        self.assertEqual((g["facts"], g["completed"], g["y_false_rounds"], g["false_rate"]), (34, 2, 1, 0.2))
        self.assertEqual((g["median_s"], g["success_median_s"], g["cost_per_success_cents"]), (600, 80, 3))
        self.assertEqual(g["raw_s"], [80] * 6)

    def test_timeouts_abandonment_and_no_delivery(self):
        form = arithmetic_fixture()
        a = [s for s in form["slots"] if s["arm"] == "assistant"]
        for i, s in enumerate(a):
            s.update(status=("timeout", "abandoned", "not_submitted")[i % 3], review="adjudicated")
            s["marks"].update(phase2_s=300 if i % 3 == 0 else 7, choice="missing",
                              reason_recorded=False, facts=dict.fromkeys(s["marks"]["facts"], False))
        g = trial.score(form)["groups"]["assistant"]
        self.assertEqual((g["facts"], g["completed"], g["median_s"]), (0, 0, 600))
        self.assertEqual(g["raw_s"], [340, 47, 47] * 2)
        self.assertIsNone(g["success_median_s"])
        self.assertIsNone(g["cost_per_success_cents"])
        self.assertEqual((g["selected"], g["valid_first"], g["simulated_rate"]), (0, 2, 0))

    def test_missing_reason_and_unknown_cost(self):
        form = arithmetic_fixture()
        form["slots"][0]["marks"].update(reason_recorded=False, cost_cents=None)
        report = trial.score(form)
        g = report["groups"]["assistant"]
        self.assertEqual(g["completed"], 5)
        self.assertIsNone(g["cost_per_success_cents"])
        self.assertEqual(report["decision"], "below_threshold")

    def test_reject_modified_allocation_and_extra_data(self):
        for change in (lambda slots: slots.pop(), lambda slots: slots.reverse(),
                       lambda slots: slots.append(slots[0]), lambda slots: slots.__setitem__(1, slots[0]),
                       lambda slots: slots[0].update(row=True), lambda slots: slots[0].update(industry="B"),
                       lambda slots: slots[0].update(answer="unwanted"), lambda slots: slots[0].update(review=None),
                       lambda slots: slots[0].update(status="timeout"),
                       lambda slots: slots[0].update(status="not_submitted")):
            form = arithmetic_fixture()
            change(form["slots"])
            with self.assertRaises(ValueError):
                trial.score(form)

    def test_invalid_mark_combinations(self):
        for index, invalid in (
            (0, dict(phase1_s=-1)), (0, dict(phase2_s=301)), (0, dict(phase1_s=True)),
            (0, dict(phase1_submissions=4)), (0, dict(phase2_submissions=3)),
            (0, dict(x_hits=True)), (0, dict(alerts=4)), (0, dict(false_alerts=3)),
            (0, dict(x_hits=0)), (0, dict(alerts=1)), (0, dict(yz_handled=True)),
            (1, dict(x_hits=0)), (1, dict(alerts=1)), (1, dict(alerts=1, false_alerts=1)),
            (2, dict(unprompted_x_hits=0)), (4, dict(unprompted_x_hits=1)),
            (0, dict(choice="not_applicable")), (0, dict(cost_cents=-1)),
            (0, dict(facts=dict.fromkeys(trial.Facts.model_fields, 1))),
        ):
            with self.subTest(index=index, invalid=invalid):
                form = arithmetic_fixture()
                form["slots"][index]["marks"].update(invalid)
                with self.assertRaises(ValueError):
                    trial.score(form)

    def test_cli_only_reads_on_request_and_rejects_duplicate_keys_without_echo(self):
        with patch("sys.argv", ["trial", "--template"]), patch.object(trial.Path, "read_text") as read:
            with redirect_stdout(StringIO()) as out:
                trial.main()
            read.assert_not_called()
            self.assertEqual(json.loads(out.getvalue()), trial.template())
        with patch("sys.argv", ["trial", "--score", "unused"]), patch.object(trial.Path, "read_text") as read:
            read.return_value = json.dumps(trial.template())
            with redirect_stdout(StringIO()) as out:
                trial.main()
            self.assertEqual(json.loads(out.getvalue())["decision"], "hold")
            read.return_value = '{"slots":"private", "slots":[]}'
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()) as err:
                trial.main()
            self.assertNotIn("private", err.getvalue())
            self.assertIn("Duplicate JSON key", err.getvalue())

    def test_extra_deduplicated_x_alert_cannot_pass_as_grounded(self):
        for i in (0, 4, 6):
            with self.subTest(workflow=i):
                form = arithmetic_fixture()
                marks = form["slots"][i]["marks"]
                marks.update(alerts=3, false_alerts=0)
                with self.assertRaises(ValueError):
                    trial.score(form)
                marks["false_alerts"] = 1
                report = trial.score(form)
                arm = form["slots"][i]["arm"]
                self.assertEqual(report["groups"][arm]["completed"], 5)
                self.assertEqual(report["groups"][arm]["false_rate"], 1 / 5)
                if arm == "assistant":
                    self.assertEqual(report["decision"], "below_threshold")

    def test_single_untimed_phase_holds_batch_even_if_medians_would_pass(self):
        for i in (0, 1, 2):
            for phase in ("phase1_s", "phase2_s"):
                with self.subTest(index=i, phase=phase):
                    form = arithmetic_fixture()
                    form["slots"][i]["marks"][phase] = 0
                    report = trial.score(form)
                    arm = form["slots"][i]["arm"]
                    g = report["groups"][arm]
                    self.assertEqual((g["invalid_timing"], g["completed"], g["scored"]), (1, 5, 5))
                    self.assertIsNone(g["median_s"])
                    self.assertEqual(report["decision"], "hold")
                    self.assertEqual(report["comparisons"], {"ordinary": None, "skilled": None})

    def test_submission_counts_and_unsubmitted_choices(self):
        for i, invalid in ((0, dict(phase1_submissions=0)), (1, dict(phase2_submissions=0)),
                           (2, dict(phase2_submissions=0)), (0, dict(phase2_s=None))):
            with self.subTest(index=i, invalid=invalid):
                form = arithmetic_fixture()
                form["slots"][i]["marks"].update(invalid)
                with self.assertRaises(ValueError):
                    trial.score(form)
        form = arithmetic_fixture()
        slot = form["slots"][0]
        # Reviewing an existing assistant result costs time, but is not a new active submission.
        slot["marks"]["phase2_submissions"] = 0
        self.assertEqual(trial.score(form)["groups"]["assistant"]["completed"], 6)
        slot.update(status="not_submitted")
        slot["marks"].update(facts=dict.fromkeys(trial.Facts.model_fields, False))
        with self.assertRaises(ValueError):
            trial.score(form)

    def test_empty_failure_cannot_create_a_600_second_baseline(self):
        form = arithmetic_fixture()
        s = form["slots"][1]
        s.update(status="abandoned")
        s["marks"].update(phase1_s=0, phase2_s=0, phase1_submissions=0, phase2_submissions=0,
                          facts=dict.fromkeys(trial.Facts.model_fields, False), yz_handled=False,
                          choice="missing", reason_recorded=False, evidence_ok=False)
        report = trial.score(form)
        self.assertEqual(report["decision"], "hold")
        self.assertEqual(report["groups"]["ordinary"]["penalised_s"], [100] * 5)
        # A real abandonment after reading the task is a failure, even before the first submission.
        s["marks"]["phase1_s"] = 10
        g = trial.score(form)["groups"]["ordinary"]
        self.assertEqual((g["scored"], g["completed"], g["penalised_s"][0]), (6, 5, 600))
        s["marks"]["yz_handled"] = True
        with self.assertRaises(ValueError):
            trial.score(form)

    def test_valid_recommendations_cannot_disappear_from_denominator(self):
        form = arithmetic_fixture()
        x = form["slots"][0]["marks"]
        x.update(choice="missing", reason_recorded=False)
        g = trial.score(form)["groups"]["assistant"]
        self.assertEqual((g["selected"], g["valid_first"], g["simulated_rate"]), (1, 2, 0.5))
        self.assertEqual((g["selected_per_planned"], g["valid_first_per_planned"]), (1 / 6, 2 / 6))
        for choice in ("not_applicable", "request_data", "missing"):
            with self.subTest(choice=choice):
                x.update(valid_first_recommendation=False, choice=choice)
                with self.assertRaises(ValueError):
                    trial.score(form)

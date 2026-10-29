from datetime import datetime, timedelta
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from src.behavior_pattern_mining.evaluation.adl import ADLInterval, parse_labeled_casas_intervals
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import InterpretationPattern, PatternOccurrenceInterval
from src.behavior_pattern_mining.evaluation.adl_set_policy import evaluate_adl_sets
from src.behavior_pattern_mining.evaluation.wakeup import infer_wakeup_events, score_wakeup_events


def dt(value):
    return datetime.fromisoformat(value)


def sleep(start, end):
    return ADLInterval(dt(start), dt(end), "Sleeping", "Sleep")


class WakeUpEventTests(unittest.TestCase):
    def infer(self, intervals, end="2020-01-03T12:00", **kwargs):
        return infer_wakeup_events(intervals, coverage_start=dt("2020-01-01T12:00"),
                                   coverage_end=dt(end), **kwargs)

    def test_night_toilet_reentry_is_not_wake_and_final_main_sleep_is(self):
        spans = [sleep("2020-01-01T23:00", "2020-01-02T02:00"),
                 sleep("2020-01-02T02:10", "2020-01-02T07:00")]
        decisions = self.infer(spans)
        self.assertEqual([d.status for d in decisions], ["rejected", "confirmed"])
        self.assertEqual(decisions[1].timestamp, dt("2020-01-02T07:00"))
        self.assertEqual(decisions[1].sleep_seconds, (3 + 4 + 50/60) * 3600)

    def test_main_sleep_does_not_require_any_post_sleep_adl(self):
        decisions = self.infer([sleep("2020-01-01T23:00", "2020-01-02T07:00")])
        self.assertEqual(decisions[0].status, "confirmed")

    def test_afternoon_nap_is_not_main_sleep_even_if_only_sleep_on_that_day(self):
        decisions = self.infer([sleep("2020-01-01T14:00", "2020-01-01T14:30")])
        self.assertEqual(decisions[0].status, "rejected")
        self.assertEqual(decisions[0].reason, "not_main_nocturnal_sleep")

    def test_59_and_exactly_60_minute_reentry_reject_the_first_endpoint(self):
        for minute in (59, 60):
            spans = [sleep("2020-01-01T23:00", "2020-01-02T07:00"),
                     sleep(f"2020-01-02T{7 + minute//60:02}:{minute%60:02}", "2020-01-02T09:00")]
            self.assertEqual(self.infer(spans)[0].status, "rejected")

    def test_complete_60_minute_no_reentry_is_confirmed(self):
        spans = [sleep("2020-01-01T23:00", "2020-01-02T10:30")]
        self.assertEqual(self.infer(spans, "2020-01-02T12:00")[0].status, "confirmed")

    def test_incomplete_future_and_sleep_day_are_unknown(self):
        spans = [sleep("2020-01-01T23:00", "2020-01-02T07:00")]
        self.assertEqual(self.infer(spans, "2020-01-02T07:59")[0].status, "unknown")
        late = [sleep("2020-01-01T23:00", "2020-01-02T11:30")]
        self.assertEqual(self.infer(late, "2020-01-02T12:00")[0].reason, "insufficient_60m_lookahead")

    def test_period_end_prevents_future_sleep_and_future_labels_from_leaking(self):
        original = [sleep("2020-01-01T23:00", "2020-01-02T07:00")]
        future = original + [sleep("2020-01-02T07:59", "2020-01-02T09:00")]
        args = dict(period_start=dt("2020-01-01T12:00"), period_end=dt("2020-01-02T07:30"))
        self.assertEqual(self.infer(original, **args), self.infer(future, **args))
        self.assertEqual(self.infer(original, **args)[0].status, "unknown")

    def test_point_containment_and_one_to_one_event_matching(self):
        decisions = self.infer([sleep("2020-01-01T23:00", "2020-01-02T07:00")])
        pattern = InterpretationPattern("P", "wake", ("A", "B"), ("Wake-up",))
        t = decisions[0].timestamp
        occurrences = [PatternOccurrenceInterval("P", "wake", ("A", "B"), t-timedelta(minutes=1), t),
                       PatternOccurrenceInterval("P", "wake", ("A", "B"), t, t+timedelta(minutes=1))]
        metrics = score_wakeup_events([pattern, pattern], occurrences + occurrences, decisions)
        self.assertEqual((metrics["event_tp"], metrics["event_fp"], metrics["event_fn"]), (1, 1, 0))
        self.assertEqual(metrics["predicted_occurrence_count"], 2)

    def test_nine_category_removes_wake_from_both_sets_and_handles_empty_truth(self):
        t = dt("2020-01-02T07:00")
        pattern = InterpretationPattern("P", "wake", ("A", "B"), ("Wake-up", "Toileting"))
        occurrences = [PatternOccurrenceInterval("P", "wake", ("A", "B"), t, t+timedelta(minutes=1))]
        truth = [ADLInterval(t, t+timedelta(minutes=1), "Bed_to_Toilet", "Wake-up")]
        rows, summary = evaluate_adl_sets([pattern], occurrences, truth, 0.1)
        self.assertEqual(rows[0]["pred_adl_labels"], "Toileting")
        self.assertEqual(rows[0]["true_adl_labels"], "Toileting")
        self.assertEqual(summary["mean_multilabel_f1"], 1)
        # A legacy Wake-up-only annotation is not converted into Other truth.
        truth = [ADLInterval(t, t+timedelta(minutes=1), "Wake-up", "Wake-up")]
        rows, _ = evaluate_adl_sets([replace(pattern, pred_adl_labels=("Wake-up",))], occurrences, truth, 0.1)
        self.assertEqual(rows[0]["truth_status"], "no_adl_overlap")
        self.assertEqual(rows[0]["is_end_to_end_evaluable"], 0)

    def test_default_parser_does_not_relabel_post_sleep_activities(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.txt"
            path.write_text("2020-01-01 23:00 M1 ON Sleeping begin\n2020-01-02 07:00 M1 OFF Sleeping end\n2020-01-02 07:01 M1 ON Meal_Preparation begin\n2020-01-02 07:10 M1 OFF Meal_Preparation end\n")
            self.assertEqual(parse_labeled_casas_intervals(path)[-1].adl_category, "Meal")
            self.assertEqual(parse_labeled_casas_intervals(path, wake_definition="legacy-30m")[-1].adl_category, "Wake-up")

    def test_sleep_endpoint_at_left_period_boundary_has_unknown_context(self):
        decisions = self.infer([sleep("2020-01-01T23:00", "2020-01-02T07:00")],
                               period_start=dt("2020-01-02T07:00"))
        self.assertEqual(decisions[0].reason, "left_boundary_sleep_context")
        self.assertEqual(decisions[0].status, "unknown")

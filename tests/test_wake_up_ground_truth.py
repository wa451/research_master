"""Wake-up must come only from the unchanged post-sleep context rule."""

from __future__ import annotations

import argparse
import tempfile
import unittest
from pathlib import Path

from scripts.evaluate_6_strict_ablation import load_ground_truth
from src.behavior_pattern_mining.evaluation.adl import (
    ADL_CATEGORY_SET_MAP,
    adl_category_for_label,
    adl_category_set_for_label,
    parse_labeled_casas_intervals,
)
from src.behavior_pattern_mining.evaluation.adl_correspondence import (
    EVALUATION5_ADL_CATEGORY_MAP,
    expand_adl_intervals_for_evaluation5,
)


class WakeUpGroundTruthTests(unittest.TestCase):
    def parse_activity(self, label, start="07:01:00", sleep=True, window=30, sleep_end="07:00:00"):
        lines = []
        if sleep:
            lines.extend([
                "2020-01-01 00:00:00 M001 ON Sleeping begin",
                f"2020-01-01 {sleep_end} M001 OFF Sleeping end",
            ])
        lines.extend([
            f"2020-01-01 {start} M004 ON {label} begin",
            f"2020-01-01 {start[:-2]}30 M004 OFF {label} end",
        ])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "labeled.txt"
            path.write_text("\n".join(lines), encoding="utf-8")
            return parse_labeled_casas_intervals(path, wake_window_minutes=window, wake_definition="legacy-30m")

    def assert_sets(self, interval, expected):
        self.assertEqual(set(adl_category_set_for_label(interval.raw_label, interval.adl_category)), expected)
        expanded = expand_adl_intervals_for_evaluation5([interval])
        self.assertEqual({item.adl_category for item in expanded}, expected)

    def test_raw_labels_never_imply_wake_up(self):
        for label, category in (("Bed_to_Toilet", "Toileting"), ("Bathroom", "Hygiene"),
                                ("Personal_Hygiene", "Hygiene"), ("Bathing", "Hygiene")):
            with self.subTest(label=label):
                self.assertEqual(adl_category_for_label(label), category)
                self.assertEqual(set(adl_category_set_for_label(label)), {category})
                self.assertEqual(EVALUATION5_ADL_CATEGORY_MAP[label], ADL_CATEGORY_SET_MAP[label])

    def test_far_after_sleep_has_only_raw_semantics(self):
        for label, category in (("Bed_to_Toilet", "Toileting"), ("Bathroom", "Hygiene"),
                                ("Personal_Hygiene", "Hygiene"), ("Bathing", "Hygiene")):
            with self.subTest(label=label):
                interval = self.parse_activity(label, "12:00:00")[-1]
                self.assertEqual(interval.adl_category, category)
                self.assert_sets(interval, {category})

    def test_post_sleep_has_raw_semantics_and_wake_up(self):
        for label, category in (("Bed_to_Toilet", "Toileting"), ("Bathroom", "Hygiene"),
                                ("Personal_Hygiene", "Hygiene"), ("Bathing", "Hygiene"),
                                ("Toileting", "Toileting"), ("Meal_Preparation", "Meal")):
            with self.subTest(label=label):
                interval = self.parse_activity(label)[-1]
                self.assertEqual(interval.adl_category, "Wake-up")
                self.assert_sets(interval, {category, "Wake-up"})

    def test_midnight_without_preceding_sleep_end_is_not_wake_up(self):
        interval = self.parse_activity("Bed_to_Toilet", "02:00:00", sleep=False)[0]
        self.assert_sets(interval, {"Toileting"})

    def test_activity_before_sleep_end_is_not_wake_up(self):
        interval = self.parse_activity("Bed_to_Toilet", "02:00:00")[1]
        self.assert_sets(interval, {"Toileting"})

    def test_thirty_minute_window_and_custom_window_are_unchanged(self):
        self.assert_sets(self.parse_activity("Bed_to_Toilet", "07:30:00")[-1], {"Toileting", "Wake-up"})
        self.assert_sets(self.parse_activity("Bed_to_Toilet", "07:31:00")[-1], {"Toileting"})
        self.assert_sets(self.parse_activity("Bed_to_Toilet", "07:01:00", window=0)[-1], {"Toileting"})

    def test_post_sleep_rule_still_applies_at_night_without_a_new_clock_filter(self):
        interval = self.parse_activity("Bed_to_Toilet", "02:00:00", sleep_end="01:59:00")[-1]
        self.assert_sets(interval, {"Toileting", "Wake-up"})

    def test_other_adl_sets_are_unchanged(self):
        expected = {"Sleeping": {"Sleep"}, "Meal_Preparation": {"Meal"}, "Eating": {"Meal"},
                    "Wash_Dishes": {"Meal", "Housework"}, "Leave_Home": {"Outing"},
                    "Enter_Home": {"Outing"}, "Relax": {"Relax"}, "Housekeeping": {"Housework"},
                    "Work": {"Work"}}
        for label, categories in expected.items():
            with self.subTest(label=label):
                self.assertEqual(set(adl_category_set_for_label(label)), categories)
        self.assertEqual(adl_category_set_for_label("Unknown_Label"), ("Other",))

    def test_sleep_remains_sleep(self):
        self.assert_sets(self.parse_activity("Bed_to_Toilet")[0], {"Sleep"})

    def test_strict_truth_uses_source_with_context_not_old_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "labeled.txt"
            path.write_text("2020-01-01 12:00:00 M004 ON Bathroom begin\n"
                            "2020-01-01 12:01:00 M004 OFF Bathroom end\n", encoding="utf-8")
            intervals = load_ground_truth(argparse.Namespace(labeled_casas=path, wake_window_minutes=30))
            self.assert_sets(intervals[0], {"Hygiene"})


if __name__ == "__main__":
    unittest.main()

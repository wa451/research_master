from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from src.behavior_pattern_mining.evaluation.adl import (
    StateInterval,
    PatternRecord,
    find_exact_occurrences,
    find_pattern_occurrences,
    find_skip_other_occurrences,
    load_state_series_csv,
)
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import (
    occurrence_is_within_time_band,
)
from src.behavior_pattern_mining.evaluation.period_splits import resolve_split
from src.behavior_pattern_mining.states.state_mapping import (
    load_event_log,
    hamming_distance,
)
from src.behavior_pattern_mining.visualization.state_transition_visualizer import (
    StateTransitionVisualizer,
)


class TemporalIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2020, 1, 1, 7)
        self.pattern = PatternRecord(
            pattern_id="P1", pattern_name="test", sequence=("A", "B")
        )

    def test_matchers_reject_gap_and_boundary_but_preserve_contiguous_matches(self):
        for start, gap, expected in [
            (self.start, 0, 1),
            (self.start, 60, 0),
            (datetime(2020, 1, 1, 9, 59), 0, 0),
            (datetime(2020, 1, 1, 23, 59), 0, 0),
        ]:
            intervals = [
                StateInterval(start, start + timedelta(minutes=1), "A"),
                StateInterval(
                    start + timedelta(minutes=1, seconds=gap),
                    start + timedelta(minutes=2, seconds=gap),
                    "B",
                ),
            ]
            with self.subTest(start=start, gap=gap):
                self.assertEqual(
                    len(find_exact_occurrences(self.pattern, intervals)), expected
                )
                self.assertEqual(
                    len(
                        find_skip_other_occurrences(
                            self.pattern, intervals, timedelta(minutes=1)
                        )
                    ),
                    expected,
                )

    def test_boundary_carry_in_is_kept_for_exact_and_skip_other(self):
        spans = [StateInterval(datetime.fromisoformat("2020-01-02T05:59"), datetime.fromisoformat("2020-01-02T06:01"), "A"),
                 StateInterval(datetime.fromisoformat("2020-01-02T06:01"), datetime.fromisoformat("2020-01-02T06:02"), "B")]
        for mode in ("exact", "skip-other"):
            matches = find_pattern_occurrences([PatternRecord("P", "routine", ("A", "B"))], spans, mode)
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0].start_time, datetime.fromisoformat("2020-01-02T06:00"))

    def test_skip_other_requires_continuity_across_skipped_interval(self):
        t = self.start
        spans = [
            StateInterval(t, t + timedelta(seconds=10), "A"),
            StateInterval(
                t + timedelta(seconds=10), t + timedelta(seconds=20), "その他"
            ),
            StateInterval(t + timedelta(seconds=20), t + timedelta(seconds=30), "B"),
        ]
        self.assertEqual(
            len(find_skip_other_occurrences(self.pattern, spans, timedelta(minutes=1))),
            1,
        )
        spans[-1] = StateInterval(
            t + timedelta(seconds=21), t + timedelta(seconds=30), "B"
        )
        self.assertEqual(
            find_skip_other_occurrences(self.pattern, spans, timedelta(minutes=1)), []
        )

    def test_invalid_series_fails_instead_of_silently_dropping_or_sorting(self):
        for rows in [
            "2020-01-01 07:00,2020-01-01 07:00,A\n",
            "2020-01-01 07:00,,A\n",
            "2020-01-01 07:00,2020-01-01 07:02,A\n2020-01-01 07:01,2020-01-01 07:03,B\n",
            "2020-01-02 07:00,2020-01-02 07:01,A\n2020-01-01 07:00,2020-01-01 07:01,B\n",
        ]:
            with self.subTest(rows=rows), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "states.csv"
                path.write_text("start_time,end_time,state_id\n" + rows)
                with self.assertRaises(ValueError):
                    load_state_series_csv(path)

    def test_next_midnight_is_valid_half_open_night_end_but_next_morning_is_not(self):
        self.assertTrue(
            occurrence_is_within_time_band(
                datetime(2020, 1, 1, 23), datetime(2020, 1, 2), "Night"
            )
        )
        self.assertFalse(
            occurrence_is_within_time_band(
                self.start, self.start + timedelta(days=1, hours=1), "Morning"
            )
        )

    def test_absent_holdout_data_raises_instead_of_returning_reversed_period(self):
        split = resolve_split(
            [StateInterval(self.start, self.start + timedelta(minutes=1), "A")],
            split_mode="holdout",
            generation_days=14,
            validation_start_day=15,
            validation_end_day=154,
            test_start_day=155,
            test_end_day=220,
        )
        for role in ("validation", "test"):
            with self.assertRaises(ValueError):
                split.scoring_period(role)

    def test_equal_timestamp_last_input_row_wins_in_both_readers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            # Enough ties to exercise unstable-sort permutations; the last row is OFF.
            rows = [
                f"2020-01-01,07:00:00,M1,{'ON' if i % 2 == 0 else 'OFF'}\n"
                for i in range(40)
            ]
            rows.append("2020-01-01,07:00:01.500,M1,ON\n")
            path.write_text("".join(rows))
            events = load_event_log(path)
            self.assertEqual(events.iloc[39]["value"], "OFF")
            visualizer = StateTransitionVisualizer(
                data_duration_days=1, smoothing_window_sec=0
            )
            actual = visualizer.load_data(str(path))
            self.assertEqual(actual.iloc[39]["binary_value"], 0)
            path.write_text("not-a-date,07:00,M1,ON\n")
            with self.assertRaises(ValueError):
                load_event_log(path)
        with self.assertRaises(ValueError):
            hamming_distance((1, 0), (1,))

from __future__ import annotations

from collections import Counter
from contextlib import redirect_stdout
from datetime import datetime, timedelta
import io
import json
from pathlib import Path
import random
import tempfile
import unittest

import pandas as pd

from src.behavior_pattern_mining.network.transitions import (
    StateInterval,
    build_state_intervals,
    compute_interval_statistics,
)
from src.behavior_pattern_mining.visualization.state_transition_visualizer import (
    StateTransitionVisualizer,
)


def moment(value):
    return datetime.fromisoformat(value)


def interval(start, end, state):
    return StateInterval(moment(start), moment(end), state)


class IntervalStatisticsTests(unittest.TestCase):
    def test_carry_in_daily_boundaries_and_final_duration(self):
        intervals = [
            interval("2020-01-01T05:00", "2020-01-01T09:00", "A"),
            interval("2020-01-01T09:00", "2020-01-02T07:00", "B"),
            interval("2020-01-02T07:00", "2020-01-02T09:00", "A"),
            interval("2020-01-02T09:00", "2020-01-02T10:00", "B"),
        ]
        stats = compute_interval_statistics(intervals, ["A", "B"], ("06:00", "10:00"))
        # Day 2 B->A is real carry-in; the cross-day B->B is not an edge.
        self.assertEqual(stats.durations, {"A": 5 * 3600, "B": 3 * 3600})
        self.assertEqual(stats.occurrences, {"A": 2, "B": 3})
        self.assertEqual(stats.probabilities, {"A": {"B": 1.0}, "B": {"A": 1.0}})
        self.assertEqual(stats.num_days, 2)

    def test_disconnected_mornings_do_not_create_return_edge_or_gap_dwell(self):
        intervals = []
        for day in (1, 2):
            intervals.extend([
                interval(f"2020-01-0{day}T07:00", f"2020-01-0{day}T09:00", "A"),
                interval(f"2020-01-0{day}T09:00", f"2020-01-0{day}T10:00", "B"),
            ])
        stats = compute_interval_statistics(intervals, ["A", "B"], ("06:00", "10:00"))
        self.assertEqual(stats.probabilities, {"A": {"B": 1.0}})
        self.assertEqual(stats.durations, {"A": 14400, "B": 7200})
        self.assertEqual(stats.occurrences, {"A": 2, "B": 2})

    def test_changes_exactly_on_band_and_date_boundaries_are_not_edges(self):
        for boundary in ("2020-01-01T06:00", "2020-01-01T10:00",
                         "2020-01-01T18:00", "2020-01-02T00:00"):
            with self.subTest(boundary=boundary):
                t = moment(boundary)
                intervals = [StateInterval(t - timedelta(seconds=1), t, "A"),
                             StateInterval(t, t + timedelta(seconds=1), "B")]
                for mode in StateTransitionVisualizer().time_modes.values():
                    stats = compute_interval_statistics(intervals, ["A", "B"], mode)
                    self.assertEqual(stats.probabilities, {})
                if t.hour == 0:
                    self.assertEqual(compute_interval_statistics(intervals, []).probabilities, {})

    def test_gap_inside_same_band_does_not_connect_even_when_state_repeats(self):
        intervals = [
            interval("2020-01-01T07:00", "2020-01-01T07:01", "A"),
            interval("2020-01-01T07:02", "2020-01-01T07:03", "A"),
            interval("2020-01-01T07:04", "2020-01-01T07:05", "B"),
        ]
        stats = compute_interval_statistics(intervals, ["A", "B"])
        self.assertEqual(stats.probabilities, {})
        self.assertEqual(stats.occurrences, {"A": 2, "B": 1})
        self.assertEqual(stats.durations, {"A": 120, "B": 60})

    def test_wrapped_custom_band_is_also_split_at_midnight(self):
        intervals = [
            interval("2020-01-01T23:59", "2020-01-02T00:00", "A"),
            interval("2020-01-02T00:00", "2020-01-02T02:00", "B"),
        ]
        stats = compute_interval_statistics(intervals, [], ("22:00", "02:00"))
        self.assertEqual(stats.probabilities, {})
        self.assertEqual(stats.durations, {"A": 60, "B": 7200})
        self.assertEqual(stats.num_days, 2)

    def test_empty_and_invalid_intervals(self):
        empty = compute_interval_statistics([], ["A"])
        self.assertEqual((empty.durations, empty.num_days, empty.probabilities), ({"A": 0}, 0, {}))
        t = moment("2020-01-01T06:00")
        for intervals in ([StateInterval(t, t, "A")],
                          [StateInterval(t, t + timedelta(seconds=2), "A"),
                           StateInterval(t + timedelta(seconds=1), t + timedelta(seconds=3), "B")]):
            with self.assertRaises(ValueError):
                compute_interval_statistics(intervals, [])
        with self.assertRaises(ValueError):
            build_state_intervals(["A"], [], [])
        with self.assertRaises(ValueError):
            build_state_intervals(["A", "B"], [t, t], [(t, t + timedelta(seconds=1))])

    def test_deterministic_statistics_match_independent_sample_oracle(self):
        rng = random.Random(42)
        start = moment("2020-01-01T05:50")
        # Minute samples span all boundaries, several days, and random missing samples.
        samples = [(start + timedelta(minutes=i), rng.choice("ABC"))
                   for i in range(3000) if rng.random() > 0.04]
        intervals = [StateInterval(t, t + timedelta(minutes=1), s) for t, s in samples]
        modes = StateTransitionVisualizer().time_modes
        total_duration = 0
        for name, mode in modes.items():
            lo, hi = [int(value.split(":")[0]) for value in mode]
            selected = [(t, s) for t, s in samples if lo <= t.hour < hi]
            durations = Counter()
            pairs = Counter()
            occurrences = Counter()
            for i, (t, state) in enumerate(selected):
                durations[state] += 60
                connected = (i > 0 and selected[i - 1][0] + timedelta(minutes=1) == t
                             and selected[i - 1][0].date() == t.date())
                if not connected or selected[i - 1][1] != state:
                    occurrences[state] += 1
                    if connected:
                        pairs[selected[i - 1][1], state] += 1
            stats = compute_interval_statistics(intervals, [], mode)
            self.assertEqual(stats, compute_interval_statistics(intervals, [], mode), name)
            self.assertEqual(stats.durations, durations, name)
            self.assertEqual(stats.occurrences, occurrences, name)
            self.assertEqual(stats.num_days, len({t.date() for t, _ in selected}), name)
            outgoing = Counter()
            for (source, _), count in pairs.items():
                outgoing[source] += count
            expected = {pair: count / outgoing[pair[0]] for pair, count in pairs.items()}
            actual = {(s, t): p for s, targets in stats.probabilities.items() for t, p in targets.items()}
            self.assertEqual(actual, expected, name)
            total_duration += sum(stats.durations.values())
        self.assertEqual(total_duration, len(samples) * 60)


class VisualizerBoundaryTests(unittest.TestCase):
    def make_visualizer(self, frame, n_states=2, hamming=0):
        visualizer = StateTransitionVisualizer(n_representative_states=n_states,
                                              hamming_threshold=hamming, smoothing_window_sec=0)
        visualizer.sensor_list = list(frame.columns)
        visualizer.state_vectors_df = frame
        visualizer._compress_state_vectors()
        visualizer.extract_representative_states()
        visualizer.map_to_representative_states()
        visualizer.compute_transition_matrix()
        visualizer.compute_transition_matrix_by_modes()
        return visualizer

    def test_constant_three_days_preserve_tail_days_and_node_only_exports(self):
        frame = pd.DataFrame({"Sensor": 1}, index=pd.date_range("2020-01-01", periods=3 * 86400, freq="1s"))
        with redirect_stdout(io.StringIO()):
            visualizer = self.make_visualizer(frame)
            self.assertEqual(len(visualizer.state_vectors_df), 1)
            self.assertEqual(visualizer.num_days, 3)
            self.assertEqual(visualizer.state_durations[(1,)], 3 * 86400)
            for mode, minutes in {"Morning": 240, "Daytime": 480, "Night": 360, "Midnight": 360}.items():
                self.assertEqual(visualizer.mode_num_days[mode], 3)
                self.assertEqual(visualizer.mode_state_occurrences[mode], {(1,): 3})
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "network.json"
                    visualizer.export_mode_to_json(mode, str(path))
                    first = path.read_bytes()
                    visualizer.export_mode_to_json(mode, str(path))
                    self.assertEqual(first, path.read_bytes())
                    self.assertEqual(json.loads(first), {"nodes": [{
                        "state_id": "状態1", "active_sensors": ["Sensor"],
                        "avg_duration_minutes_per_day": minutes,
                    }], "edges": []})

    def test_compression_preserves_gaps_without_changing_representative_frequency(self):
        index = pd.to_datetime(["2020-01-01 07:00:00", "2020-01-01 07:00:01",
                                "2020-01-01 07:10:00", "2020-01-01 07:20:00"])
        frame = pd.DataFrame({"Sensor": [1, 1, 1, 0]}, index=index)
        with redirect_stdout(io.StringIO()):
            visualizer = self.make_visualizer(frame)
        self.assertEqual(len(visualizer.state_vectors_df), 2)
        self.assertEqual(visualizer.mode_state_occurrences["Morning"], {(1,): 2, (0,): 1})
        self.assertEqual(sum(visualizer.state_durations.values()), 4)
        self.assertEqual(visualizer.transition_matrix, {})
        self.assertEqual(visualizer.mode_transition_matrices, {"Morning": {}})

    def test_real_within_band_transitions_and_other_are_preserved(self):
        index = pd.date_range("2020-01-01 09:59:57", periods=8, freq="1s")
        frame = pd.DataFrame({"Sensor": [1, 1, 0, 1, 0, 0, 1, 1]}, index=index)
        with redirect_stdout(io.StringIO()):
            visualizer = self.make_visualizer(frame, n_states=1)
        self.assertEqual(visualizer.mode_transition_matrices["Morning"], {(1,): {"Other": 1.0}})
        self.assertEqual(visualizer.mode_transition_matrices["Daytime"],
                         {(1,): {"Other": 1.0}, "Other": {(1,): 1.0}})
        self.assertEqual(sum(visualizer.mode_state_durations["Morning"].values()), 3)
        self.assertEqual(sum(visualizer.mode_state_durations["Daytime"].values()), 5)
        self.assertEqual(sum(visualizer.state_durations.values()), 8)

    def test_actual_event_pipeline_preserves_final_sample_and_sample_and_hold(self):
        events = pd.DataFrame({"timestamp": pd.to_datetime(["2020-01-01 05:00", "2020-01-01 07:00"]),
                               "sensor_id": ["Sensor", "Sensor"], "binary_value": [1, 0]})
        visualizer = StateTransitionVisualizer(n_representative_states=2, data_duration_days=1,
                                              smoothing_window_sec=0, hamming_threshold=0)
        with redirect_stdout(io.StringIO()):
            visualizer.create_state_vectors(events)
            visualizer.extract_representative_states()
            visualizer.map_to_representative_states()
            visualizer.compute_transition_matrix_by_modes()
        self.assertEqual(sum(visualizer.state_durations.values()), 86400)
        self.assertEqual(visualizer.mode_state_durations["Morning"], {(0,): 10800, (1,): 3600, "Other": 0})
        self.assertEqual(visualizer.mode_transition_matrices["Morning"], {(1,): {(0,): 1.0}})


if __name__ == "__main__":
    unittest.main()

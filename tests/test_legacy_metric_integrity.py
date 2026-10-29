from itertools import permutations
import unittest

import pandas as pd

from src.behavior_pattern_mining.evaluation.metrics import compute_metrics
from src.behavior_pattern_mining.evaluation.condition_metrics import (
    compute_all_sequence_stats_by_time_window,
)
from src.behavior_pattern_mining.llm.direct_log_extractor import map_vectors_to_states


class LegacyMetricIntegrityTests(unittest.TestCase):
    def test_containment_is_maximum_one_to_one_and_order_independent(self):
        for baseline in permutations([["A", "B"], ["A", "B", "C"]]):
            for predicted in permutations([["A", "B"], ["A", "B", "X"]]):
                result = compute_metrics(baseline, predicted, True, True)
                self.assertEqual(
                    (result.tp, result.fp, result.fn, result.f1), (2, 0, 0, 1.0)
                )

    def test_terminal_prefix_is_in_confidence_denominator(self):
        times = list(
            pd.to_datetime(["2020-01-01 07:00", "2020-01-01 07:01", "2020-01-01 08:00"])
        )
        stats = compute_all_sequence_stats_by_time_window(["A", "B", "A"], times)
        self.assertEqual(stats[("A", "B")].confidence, 0.5)

    def test_named_sensor_alignment_prevents_reversed_or_missing_features(self):
        frame = pd.DataFrame({"Kitchen": [1], "Bedroom": [0]})
        mapping = {(0, 1): "correct", (1, 0): "wrong"}
        labels, _ = map_vectors_to_states(frame, mapping, 0, ["Bedroom", "Kitchen"])
        self.assertEqual(labels, ["correct"])
        with self.assertRaises(ValueError):
            map_vectors_to_states(frame, mapping, 0, ["Bedroom", "Other"])

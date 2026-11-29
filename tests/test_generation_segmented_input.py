"""Generation-only interval tests; no network, scoring, or model inference."""
from datetime import datetime
from types import SimpleNamespace
import unittest

from src.behavior_pattern_mining.llm.direct_log_extractor import segmented_time_period_lines, compact_segmented_lines, expand_compact_lines
from src.behavior_pattern_mining.network.transitions import StateInterval
from src.behavior_pattern_mining.network.transitions import compute_interval_statistics
from experiment_config import TIME_MODES
from src.behavior_pattern_mining.llm.prompt_states import fill_state_examples
from src.behavior_pattern_mining.llm.pattern_extractor import build_user_message
from src.behavior_pattern_mining.evaluation.strict_ablation import build_strict_prompt
from src.behavior_pattern_mining.llm.formal_generation import validate_response, InvalidGenerationResponse


def dt(value):
    return datetime.fromisoformat(value)


class SegmentedInputTests(unittest.TestCase):
    def test_boundary_carry_in_date_and_observation_gap(self):
        intervals = [
            StateInterval(dt("2020-01-01 05:59:00"), dt("2020-01-01 06:01:00"), "状態1"),
            StateInterval(dt("2020-01-01 06:01:00"), dt("2020-01-01 06:02:00"), "状態2"),
            StateInterval(dt("2020-01-01 06:03:00"), dt("2020-01-01 06:04:00"), "その他"),
            StateInterval(dt("2020-01-02 06:00:00"), dt("2020-01-02 06:01:00"), "状態2"),
        ]
        visualizer = SimpleNamespace(_state_intervals=lambda labels: intervals)
        grouped = segmented_time_period_lines(visualizer, [])
        morning = grouped["Morning"]
        self.assertEqual(sum("連続区間開始" in row for row in morning), 3)
        self.assertIn("2020-01-01 06:00:00\t状態1\t継続状態（carry-in）", morning)
        self.assertIn("2020-01-01 06:01:00\t状態2\t状態", morning)
        self.assertTrue(any("その他" in row for row in morning))
        self.assertFalse(any("06:02:00\t" in row for row in morning))
        edges = set()
        previous = None
        for row in morning:
            if row.startswith("---"):
                previous = None
                continue
            state = row.split("\t")[1]
            if previous is not None:
                edges.add((previous, state))
            previous = state
        stn = compute_interval_statistics(intervals, ["状態1", "状態2", "その他"], TIME_MODES["Morning"])
        expected = {(source, target) for source, targets in stn.probabilities.items() for target in targets}
        self.assertEqual(edges, expected)
        compact = compact_segmented_lines(morning, "Morning")
        self.assertEqual(expand_compact_lines(compact, "Morning"), morning)
        self.assertIn("06:00:00,1,C", compact)
        self.assertIn("06:01:00,2,S", compact)
        self.assertIn("06:03:00,O,S", compact)

    def test_midnight_band_is_not_split_at_hour_boundary(self):
        intervals = [StateInterval(dt("2020-01-01 00:30:00"), dt("2020-01-01 03:00:00"), "状態1"),
                     StateInterval(dt("2020-01-01 03:00:00"), dt("2020-01-01 05:00:00"), "状態2")]
        rows = segmented_time_period_lines(SimpleNamespace(_state_intervals=lambda labels: intervals), [])["Midnight"]
        self.assertEqual(sum("連続区間開始" in row for row in rows), 1)
        self.assertEqual(sum("\t状態" in row for row in rows), 2)
        self.assertEqual(expand_compact_lines(compact_segmented_lines(rows, "Midnight"), "Midnight"), rows)

    def test_examples_only_use_supplied_state_ids(self):
        text = fill_state_examples("{OUTPUT_EXAMPLE}", ["状態5", "状態8"])
        import json
        self.assertEqual(json.loads(text)[0]["遷移のパターン"], ["状態5", "状態8"])

    def test_proposed_and_strict_examples_follow_input_and_are_not_demographic(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        full_template = (root / "prompts/pattern_extraction_prompt.md").read_text()
        strict_template = (root / "prompts/evaluation6_strict_ablation_prompt.md").read_text()
        full = build_user_message(full_template, '{"nodes":[{"state_id":"状態5"},{"state_id":"状態8"}],"edges":[]}', "Morning")
        strict = build_strict_prompt(strict_template, state_table="状態\tA\n状態5\t0\n状態8\t1", time_band="Morning",
                                     representation_description="input", representation_data="network")
        self.assertIn('"状態5",\n      "状態8"', full)
        self.assertIn('"state_sequence": ["状態5", "状態8"]', strict)
        self.assertNotIn("単身高齢者", full)
        self.assertIn("その他`は複数の未分類状態", full)
        self.assertIn("その他`は複数の未分類状態", strict)

    def test_state_id_validation_for_full_and_strict(self):
        import json
        full = {"パターン名": "x", "ADL系列ラベル": ["Meal"], "解釈の根拠": "x",
                "遷移のパターン": ["状態1", "その他"]}
        strict = {"time_band": "Morning", "pattern_name": "x", "adl_sequence": ["Meal"],
                  "rationale": "x", "state_sequence": ["状態1", "その他"]}
        for item, key in ((full, "遷移のパターン"), (strict, "state_sequence")):
            self.assertEqual(len(validate_response(json.dumps([item]), "Morning", allowed_state_ids=["状態1", "その他"])), 1)
            item[key] = ["状態1", "状態999"]
            with self.assertRaisesRegex(InvalidGenerationResponse, "状態999"):
                validate_response(json.dumps([item]), "Morning", allowed_state_ids=["状態1", "その他"])


if __name__ == "__main__":
    unittest.main()

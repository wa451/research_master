from __future__ import annotations

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.evaluate_adl_correspondence import aggregate_run_summaries
from scripts.reaggregate_evaluation5_reviewer import reaggregate
from src.behavior_pattern_mining.evaluation.adl_correspondence import write_pattern_groundedness_outputs
from src.behavior_pattern_mining.evaluation.pattern_quality_semantics import fragmentation_fields
from src.behavior_pattern_mining.evaluation.groundedness import (
    check_sequence, check_structural_groundedness, structural_summary_fields,
)


class PatternQualitySemanticsTests(unittest.TestCase):
    def test_comparable_zero_and_positive_fragments(self):
        self.assertEqual(fragmentation_fields(0, 3, 2)["fragmentation_rate"], 0.0)
        self.assertEqual(fragmentation_fields(1, 3, 2)["fragmentation_rate"], 1 / 3)
        self.assertEqual(fragmentation_fields(0, 3, 2)["fragmentation_status"], "evaluated")

    def test_mixed_five_runs_excludes_na_but_keeps_real_zero(self):
        rows = [{"run": i, "method": "proposed", **fragmentation_fields(n, 10, pairs)}
                for i, (n, pairs) in enumerate([(0, 0), (1, 2), (0, 0), (2, 3), (0, 1)], 1)]
        result = aggregate_run_summaries(rows)[0][0]
        self.assertAlmostEqual(result["fragmentation_rate"], .1)
        self.assertAlmostEqual(result["fragmentation_rate_std"], .1)
        self.assertEqual(result["num_valid_fragmentation_runs"], 3)
        self.assertEqual(result["num_na_fragmentation_runs"], 2)
        self.assertAlmostEqual(result["fragmentation_rate_legacy"], .06)

    def test_all_na_and_single_na(self):
        for count in [1, 5]:
            rows = [{"run": i, "method": "proposed", **fragmentation_fields(0, 10, 0)}
                    for i in range(count)]
            result = aggregate_run_summaries(rows)[0][0]
            self.assertIsNone(result["fragmentation_rate"])
            self.assertIsNone(result.get("fragmentation_rate_std"))
            self.assertEqual(result["fragmentation_status"], "N/A")
            self.assertEqual(result["num_valid_fragmentation_runs"], 0)
            self.assertEqual(result["num_na_fragmentation_runs"], count)

    def test_legacy_pair_zero_is_not_counted_as_real_zero(self):
        result = aggregate_run_summaries([{"run": 1, "method": "proposed",
            "fragmentation_rate": 0, "num_comparable_fragment_pairs": 0}])[0][0]
        self.assertIsNone(result["fragmentation_rate"])

    def test_null_serialization_and_preservation_of_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            row = {"method": "proposed", **fragmentation_fields(0, 10, 0)}
            write_pattern_groundedness_outputs(output, [], [row], {"summary": row})
            summary = output / "evaluation5_summary.json"
            before = summary.read_bytes()
            self.assertIsNone(json.loads(before)["summary"]["fragmentation_rate"])
            with (output / "evaluation5_summary_by_method.csv").open() as handle:
                saved = next(csv.DictReader(handle))
            self.assertEqual(saved["fragmentation_rate"], "")
            self.assertEqual(saved["fragmentation_rate_legacy"], "0.0")
            self.assertEqual(saved["fragmentation_status"], "N/A")
            with self.assertRaises(FileExistsError):
                write_pattern_groundedness_outputs(output, [], [row], {})
            with self.assertRaises(FileExistsError):
                reaggregate(output, output)
            self.assertEqual(summary.read_bytes(), before)

    def test_groundedness_legacy_reader_and_import_compatibility(self):
        row = structural_summary_fields(2, 3)
        self.assertEqual(row["grounded_rate"], "0.6667")
        self.assertEqual(row["grounded_rate"], row["structural_groundedness_rate"])
        self.assertEqual(row["grounded_count"], row["structural_groundedness_count"])
        self.assertIs(check_sequence, check_structural_groundedness)
        valid, details = check_sequence(["A", "B"], {("A", "B"): .1}, .2, 2, 4)
        self.assertFalse(valid)
        self.assertTrue(details["low_prob_edges"])

    def test_strict_refuses_legacy_threshold_before_reading_artifacts(self):
        result = subprocess.run([sys.executable, "scripts/run_groundedness.py", "--contract", "strict"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Strict has no probability-threshold", result.stderr)

    def test_structural_groundedness_csv_keeps_legacy_columns_and_file(self):
        from src.behavior_pattern_mining.evaluation import groundedness_check as runner
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "patterns"
            inputs.mkdir()
            (inputs / "run1.json").write_text(json.dumps([["A", "B"]]))
            old = inputs / "groundedness_all_runs_legacy.csv"
            old.write_text("grounded_rate\n1.0000\n")
            graph = root / "graph.json"
            graph.write_text(json.dumps({"edges": [{"from": "A", "to": "B", "probability": 1}]}))
            output = root / "new"
            with patch.multiple(runner, MARKOV_GRAPH_PATH=graph, RUN_OUTPUT_DIR=inputs), patch.object(
                sys, "argv", ["run_groundedness.py", "--output-dir", str(output)]
            ):
                runner.main()
            with next(output.glob("*.csv")).open() as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual(row["grounded_rate"], "1.0000")
            self.assertEqual(row["grounded_rate"], row["structural_groundedness_rate"])
            self.assertEqual(old.read_text(), "grounded_rate\n1.0000\n")


if __name__ == "__main__":
    unittest.main()

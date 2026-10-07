"""Frozen-score statistical reporting, without generation or ADL rescoring."""

import copy
import csv
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.behavior_pattern_mining.evaluation.saved_result_statistics import (
    METRICS, completed_metadata, frequency_run_statistics, mean_sd, paired_differences,
    paired_summary, require_equal, require_model, unique_rows, verify_tertiles,
)
from scripts.reaggregate_paper_statistics import ROOT, eval6_table, write_outputs


def detail(i, count, score, band="Low"):
    return {"method": "proposed", "run": "1", "eval_pattern_id": f"P{i:03}",
            "num_occurrences": str(count), "num_occurrences_corrected": str(count),
            "fallback_used": "0", "frequency_band": band,
            "occurrence_status": "matched", "truth_status": "defined", "is_end_to_end_evaluable": "1",
            **{k: str(score) for metric in METRICS.values() for k in (metric, f"end_to_end_{metric}")}}


class SavedStatisticsTests(unittest.TestCase):
    def test_sample_sd_and_na_not_zero(self):
        stats = mean_sd([None, "0.1", "", 0.2, 0.0], unit_interval=True)
        self.assertAlmostEqual(stats["mean"], 0.1)
        self.assertAlmostEqual(stats["sd"], 0.1)
        self.assertEqual((stats["num_valid_runs"], stats["num_na_runs"]), (3, 2))

    def test_undefined_and_constant_sd(self):
        self.assertIsNone(mean_sd([None])["mean"])
        self.assertIsNone(mean_sd([0.1])["sd"])
        self.assertEqual(mean_sd([0.0, 0.0])["sd"], 0.0)

    def test_invalid_range_and_nonfinite(self):
        for value in (-0.1, 1.1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                mean_sd([value], unit_interval=True)

    def test_summary_assertion_and_na(self):
        require_equal(None, "", "N/A")
        require_equal(0.1 + 0.2, 0.3, "roundoff")
        for value in (0.01, None):
            with self.assertRaises(AssertionError):
                require_equal(0.0, value, "mismatch")

    def test_duplicate_and_model_mix_rejected(self):
        with self.assertRaises(ValueError):
            unique_rows([{"run": 1}, {"run": "1"}], ("run",))
        with self.assertRaises(ValueError):
            require_model({"model": {"result_name": "claude-fable-5"}}, "gpt-5.6-sol")

    def test_completed_metadata_requires_successful_bands_and_identity(self):
        meta = {"model": {"result_name": "gpt-5.6-sol"}, "method": "proposed", "run_id": 1,
                "status": "complete", "time_bands": [{"time_band": b, "status": "success"}
                   for b in ("Morning", "Daytime", "Night", "Midnight")]}
        self.assertTrue(completed_metadata(meta, "gpt-5.6-sol", "proposed", 1))
        meta["status"] = "failed"
        self.assertFalse(completed_metadata(meta, "gpt-5.6-sol", "proposed", 1))
        meta["status"] = "complete"
        meta["time_bands"].pop()
        with self.assertRaises(ValueError):
            completed_metadata(meta, "gpt-5.6-sol", "proposed", 1)

    def test_pair_only_common_completed_runs(self):
        rows = [{"run": str(run), "method": method, "mean_multilabel_f1": value}
                for run in (1, 2, 3) for method, value in (("proposed_strict", 0.8), ("llm_only_strict", 0.5))]
        paired = paired_differences(rows, {"proposed": [1, 2], "llm_only": [2, 3]})
        self.assertEqual([r["run"] for r in paired], [2])
        self.assertAlmostEqual(paired[0]["delta_f1"], 0.3)
        with self.assertRaises(ValueError):
            paired_differences(rows[:-1], {"proposed": [3], "llm_only": [3]})
        with self.assertRaises(ValueError):
            paired_differences(rows, {"proposed": [1], "llm_only": [2]})

    def test_paired_t_interval_and_all_positive(self):
        stats = paired_summary([{"delta_f1": x} for x in (0.1, 0.2, 0.3, 0.4, 0.5)])
        self.assertAlmostEqual(stats["delta_f1_mean"], 0.3)
        self.assertAlmostEqual(stats["delta_f1_sd"], math.sqrt(0.025))
        self.assertAlmostEqual(stats["delta_f1_ci95_low"], 0.3 - 2.7764451051977987 * math.sqrt(0.025 / 5))
        self.assertTrue(stats["all_runs_positive"])
        self.assertFalse(paired_summary([{"delta_f1": 0}])["all_runs_positive"])
        self.assertIsNone(paired_summary([{"delta_f1": 0.2}])["delta_f1_ci95_low"])

    def test_stable_tertiles_with_ties_independent_methods_and_runs(self):
        rows = [detail(i, 1, 0.5, band) for i, band in enumerate(("Low", "Low", "Middle", "Middle", "High"))]
        verify_tertiles(list(reversed(rows)))
        other = [dict(r, method="direct_log_baseline", num_occurrences="100", num_occurrences_corrected="100") for r in rows]
        verify_tertiles(rows + other + [dict(r, run="2") for r in rows])
        rows[-1]["frequency_band"] = "Middle"
        with self.assertRaises(ValueError):
            verify_tertiles(rows)

    def test_frequency_weights_truth_undefined_and_zero_score(self):
        records = [detail(1, 1, 0.0), detail(2, 3, 1.0), detail(3, 20, "")]
        records[2].update(truth_status="no_adl_overlap", is_end_to_end_evaluable="0")
        before = copy.deepcopy(records)
        stats = frequency_run_statistics(records)
        self.assertEqual(stats["mean_multilabel_f1"], 0.5)
        self.assertEqual(stats["weighted_multilabel_f1"], 0.75)
        self.assertAlmostEqual(stats["truth_coverage"], 2 / 3)
        self.assertEqual(stats["num_patterns"], 3)
        self.assertEqual(records, before)

    def test_zero_occurrence_is_zero_score_but_weighted_na(self):
        record = detail(1, 0, 0)
        record.update(occurrence_status="no_occurrence", truth_status="no_adl_overlap")
        stats = frequency_run_statistics([record])
        self.assertEqual(stats["mean_multilabel_f1"], 0)
        self.assertEqual(stats["truth_coverage"], 0)
        self.assertIsNone(stats["weighted_multilabel_f1"])

    def test_eval6_mismatch_missing_and_duplicate_rejected(self):
        rows = [{"method": "proposed", "run": str(run), **{
            k: value for metric in METRICS.values() for k in (f"mean_{metric}", f"end_to_end_mean_{metric}")}}
            for run, value in ((1, 0.2), (2, 0.4))]
        summary = {"proposed": {"num_runs": 2, **{f"mean_{m}": 0.3 for m in METRICS.values()},
                                **{f"std_{m}": math.sqrt(0.02) for m in METRICS.values()}}}
        table = eval6_table("model", "Full", rows, ["proposed"], [1, 2], [summary])
        self.assertAlmostEqual(table[0]["f1_mean"], 0.3)
        with self.assertRaises(ValueError):
            eval6_table("model", "Full", rows[:-1], ["proposed"], [1, 2], [summary])
        summary["proposed"]["mean_multilabel_f1"] = 0.5
        with self.assertRaises(AssertionError):
            eval6_table("model", "Full", rows, ["proposed"], [1, 2], [summary])

    def test_existing_output_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileExistsError):
                write_outputs(Path(tmp), {}, {})

    def test_offline_guard_blocks_network_process_and_external_write(self):
        code = '''
import socket, subprocess, tempfile
from pathlib import Path
from scripts.reaggregate_paper_statistics import install_offline_guard
audit = install_offline_guard(Path('/nonexistent/offline-output'))
for action in (lambda: socket.getaddrinfo('example.invalid', 443),
               lambda: subprocess.run(['must-not-run']),
               lambda: open('/nonexistent/must-not-write', 'w')):
    try: action()
    except RuntimeError: pass
    else: raise AssertionError('Guard failed')
assert audit['network_or_process_attempts'] == 2
assert audit['external_write_attempts'] == 1
'''
        subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, capture_output=True)


@unittest.skipUnless((ROOT / "results/wake_up_gt_reassessment_20261005/comparison_summary.json").exists(),
                     "Private frozen artifacts not installed")
class FrozenArtifactsIntegrationTests(unittest.TestCase):
    def test_offline_cli_deterministic_tables_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            outputs = [Path(tmp) / name for name in ("first", "second")]
            for out in outputs:
                subprocess.run([sys.executable, str(ROOT / "scripts/reaggregate_paper_statistics.py"),
                                "--output-dir", str(out)], cwd=ROOT, check=True, capture_output=True)
            for path in outputs[0].iterdir():
                self.assertEqual(path.read_bytes(), (outputs[1] / path.name).read_bytes())
            metadata = json.loads((outputs[0] / "summary_metadata.json").read_text())
            self.assertEqual(metadata["offline_audit"]["network_or_process_attempts"], 0)
            self.assertEqual(metadata["offline_audit"]["external_write_attempts"], 0)
            with (outputs[0] / "table_eval8_frequency_final.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 12)
            self.assertTrue(all(r["f1_num_valid_runs"] == "5" for r in rows))
            retry = subprocess.run([sys.executable, str(ROOT / "scripts/reaggregate_paper_statistics.py"),
                                    "--output-dir", str(outputs[0])], cwd=ROOT, capture_output=True)
            self.assertNotEqual(retry.returncode, 0)


if __name__ == "__main__":
    unittest.main()

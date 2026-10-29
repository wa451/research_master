from datetime import datetime, timedelta
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts import freeze_and_audit_model_comparison as comparison
from src.behavior_pattern_mining.evaluation.adl import StateInterval
from src.behavior_pattern_mining.evaluation.adl_correspondence import (
    ensure_baseline_pattern_files,
)
from src.behavior_pattern_mining.pipelines import llm_eval_batch


class ArtifactIntegrityTests(unittest.TestCase):
    def test_eval9_uses_complete_seed_hierarchy_and_excludes_partial_seed(self):
        rows = []
        for seed, scores in [(11, [0.0, 1.0]), (22, [1.0, 1.0]), (33, [0.0, None])]:
            for index, score in enumerate(scores):
                rows.append(
                    {
                        "model": "m",
                        "experiment": "e",
                        "condition": "home",
                        "method": "llm",
                        "seed": seed,
                        "run_id": index + 1,
                        "status": "complete" if score is not None else "missing",
                        "f1": score,
                        "TP": 1,
                        "FP": 0,
                        "FN": 0,
                    }
                )
        row = comparison.aggregate_eval9(rows)[0]
        self.assertEqual(row["f1_mean"], 0.75)
        self.assertAlmostEqual(row["f1_sd"], 0.3535533905932738)
        self.assertEqual(row["n_seeds"], 2)
        self.assertEqual(row["expected_runs"], 6)

    def test_snapshot_is_an_independent_copy_and_refuses_rebinding_existing_version(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.json"
            source.write_text("{}")
            info = {"identity": {"model": "test"}, "identity_source": source}
            with (
                patch.object(comparison, "ROOT", root),
                patch.object(comparison, "SNAPSHOT_ROOT", root / "snapshots"),
                patch.object(comparison, "git_info", return_value={}),
                patch.object(comparison, "source_files", return_value={source}),
            ):
                comparison.hardlink_snapshot("model", {"Eval6": [source]}, info)
                target = root / "snapshots/model/artifacts/Eval6/source.json"
                self.assertNotEqual(source.stat().st_ino, target.stat().st_ino)
                source.write_text('{"changed":true}')
                self.assertEqual(target.read_text(), "{}")
                with self.assertRaises(ValueError):
                    comparison.hardlink_snapshot("model", {"Eval6": [source]}, info)

    def test_frequency_cache_rejects_changed_train_period_or_unknown_legacy(self):
        start = datetime(2020, 1, 1, 7)
        spans = [
            StateInterval(start, start + timedelta(seconds=10), "A"),
            StateInterval(
                start + timedelta(seconds=10), start + timedelta(seconds=20), "B"
            ),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "frequency.json"
            args = dict(
                method_paths={"frequency": path},
                state_intervals=spans,
                min_length=2,
                max_length=4,
                top_k=20,
            )
            ensure_baseline_pattern_files(**args)
            before = path.read_bytes()
            ensure_baseline_pattern_files(**args)
            args["state_intervals"] = spans[:1]
            with self.assertRaises(ValueError):
                ensure_baseline_pattern_files(**args)
            self.assertEqual(path.read_bytes(), before)
            path.with_suffix(".json.input_contract.json").unlink()
            with self.assertRaises(ValueError):
                ensure_baseline_pattern_files(**args)

    def test_batch_passes_distinct_run_ids_even_when_merged_output_already_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = type("Metrics", (), {"precision": 1, "recall": 1, "f1": 1})()
            with (
                patch.object(llm_eval_batch, "RUNS", 2),
                patch.object(
                    llm_eval_batch, "current_model_output_root", return_value=root
                ),
                patch.object(llm_eval_batch.llm_extractor_modes, "main") as generate,
                patch.object(
                    llm_eval_batch.evaluate_metrics,
                    "main",
                    return_value=(result, result),
                ),
                patch.object(llm_eval_batch.Workbook, "save"),
            ):
                llm_eval_batch.main()
            self.assertEqual(
                [call.kwargs["run_ids"] for call in generate.call_args_list], [[1], [2]]
            )

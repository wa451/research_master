"""Exercise an Opus fixture through the Hestia score-only bridge."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import evaluate_9_saved_patterns as bridge
from smart_home_sim.experiments import evaluation
from smart_home_sim.experiments.artifacts import file_hash, write_json


class HestiaSavedScoringTests(unittest.TestCase):
    def test_opus_saved_run_scored_to_separate_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            inputs, generated, out = (root / name for name in ("inputs", "opus", "score"))
            experiment = inputs / "windows/train_14d"
            run = experiment / "runs/compact_base/seed_11"
            artifact = generated / run.relative_to(inputs)
            predictions = artifact / "predictions/llm"
            model = "us.anthropic.claude-opus-5-5"
            release = {"sha256": "fixture", "payload": {"protocol": {
                "run_ids": [1], "hestia": {"train_days": [14], "condition_count": 1, "seeds": [11],
                                           "n_states": 15, "hamming_threshold": 0}}}}
            write_json(inputs / "preparation_status.json", {
                "release": "fixture", "complete": True, "completed": [str(run.relative_to(inputs))],
            })
            write_json(experiment / "experiment.json", {
                "train_days": 14, "test_days": 7, "seeds": [11],
                "conditions": [{"id": "compact_base", "house": "compact"}],
            })
            write_json(run / "generated.json", {"files": {}})
            write_json(run / "run.json", {"condition": {"id": "compact_base"}, "seed": 11, "plan": {
                "train_days": 14, "llm_runs": 1, "n_states": 15, "hamming_threshold": 0,
            }})
            write_json(predictions / "model_metadata.json", {"model_id": model})
            merged = bridge.llm_output(run, 1, artifact)
            write_json(merged, [])
            marker = predictions / "complete_1.json"
            write_json(marker, {"files": {str(merged.relative_to(artifact)): file_hash(merged)}})
            metrics = dict.fromkeys(evaluation.SUMMARY_METRICS)
            metrics.update(gold_catalog=[], projected_target_episodes=[], TP=0, FP=0, FN=1)
            with patch.object(bridge, "verify_prepared"), \
                 patch.object(bridge, "_verify_formal_run", return_value=False), \
                 patch.object(evaluation, "verify_prepared"), \
                 patch.object(evaluation, "evaluate_payload", return_value=metrics):
                bridge.validate_grid(inputs, generated, release, model)
                with self.assertRaisesRegex(FileNotFoundError, "frequency baseline"):
                    bridge.validate_grid(inputs, generated, release, model, include_frequency=True)
                rows = bridge.score_duration(inputs, out, "llm", generated,
                                             diagnostics_root=out / "diagnostics", train_days=[14])
                self.assertEqual([(row["model"], row["status"]) for row in rows], [(model, "complete")])
                self.assertTrue((out / "evaluation9_duration_summary.json").is_file())
                self.assertFalse((run / "evaluation").exists())
                self.assertFalse((artifact / "evaluation").exists())
                with self.assertRaisesRegex(ValueError, "model mismatch"):
                    bridge.validate_grid(inputs, generated, release, "another-model")
                frequency_root = root / "shared"
                frequency = frequency_root / run.relative_to(inputs) / "predictions/frequency.json"
                write_json(run / "prepared.json", {})
                write_json(frequency, [])
                write_json(frequency.with_name("frequency_completion.json"), {
                    "formal_release_sha256": "fixture",
                    "prepared_sha256": file_hash(run / "prepared.json"),
                    "output_sha256": file_hash(frequency),
                })
                bridge.validate_grid(inputs, generated, release, model, include_frequency=True,
                                     frequency_root=frequency_root)
                comparison = root / "comparison"
                rows = bridge.score_duration(inputs, comparison, "both", generated,
                                             diagnostics_root=comparison / "diagnostics",
                                             train_days=[14], frequency_root=frequency_root)
                self.assertEqual([(row["method"], row["status"]) for row in rows],
                                 [("frequency", "complete"), ("llm", "complete")])
                self.assertFalse((run / "predictions/frequency.json").exists())
                write_json(frequency, ["changed"])
                with self.assertRaisesRegex(ValueError, "frequency baseline provenance mismatch"):
                    bridge.validate_grid(inputs, generated, release, model, include_frequency=True,
                                         frequency_root=frequency_root)
                marker.unlink()
                with self.assertRaisesRegex(ValueError, "0/1 complete"):
                    bridge.validate_grid(inputs, generated, release, model)

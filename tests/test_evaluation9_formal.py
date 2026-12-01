"""Offline Hestia duration provenance, preparation and real evaluation."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from smart_home_sim.experiments.artifacts import file_hash, read_json
from smart_home_sim.experiments.duration import generate_duration
from smart_home_sim.experiments.evaluation import frequency_baseline, score_runs
from smart_home_sim.experiments.plan import Condition, ExperimentPlan
from smart_home_sim.experiments import artifacts, duration, evaluation, research
from src.behavior_pattern_mining.evaluation.evaluation9_formal import validate_plan, verify_duration
from src.behavior_pattern_mining.generation_release import sha256, source_paths
from src.behavior_pattern_mining.llm import pattern_extractor

ROOT = Path(__file__).resolve().parents[1]


class HestiaFormalIntegration(unittest.TestCase):
    def test_duration_artifacts_and_scoring(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "offline_hestia"
            experiment, output = root / "experiment", root / "results"
            plan = ExperimentPlan(train_days=14, test_days=1, seeds=[11], n_states=2,
                                  hamming_threshold=0, smoothing_window_sec=5, llm_runs=1,
                                  conditions=[Condition(id="compact_base", house="compact")])
            release = {"sha256": "fixture-release", "payload": {"files": {
                name: sha256(ROOT / name) for name in source_paths(ROOT)}, "protocol": {
                    "protocol_id": "offline_hestia", "run_ids": [1], "models": ["us.openai.gpt-5.6-sol"],
                    "time_bands": ["Morning", "Daytime", "Night", "Midnight"],
                    "hestia": {"n_states": 2, "hamming_threshold": 0, "smoothing_window_sec": 5,
                               "seeds": [11], "llm_runs": 1, "train_days": [14],
                               "test_days": [15, 15], "condition_count": 1},
                    "completion": {"application_attempt_limit": 2}}}}
            validate_plan(plan.model_dump(mode="json"), release, [14])
            with patch.object(artifacts, "formal_release_sha", return_value=release["sha256"]), \
                 patch.object(duration, "formal_release_sha", return_value=release["sha256"]), \
                 patch.object(research, "formal_release_sha", return_value=release["sha256"]):
                run = generate_duration(plan, experiment, [14])[0]
                research.prepare(run, ROOT)
            with patch.object(evaluation, "formal_release_sha", return_value=release["sha256"]):
                frequency_baseline(run)
            model = "us.openai.gpt-5.6-sol"
            artifact = output / "artifacts/windows/train_14d/runs/compact_base/seed_11"
            def worker(action, selected_run, research_root, index, output_dir, expected_model):
                assert action == "extract" and selected_run == run
                with patch.object(pattern_extractor, "call_llm", return_value=("[]", "mock", {}, 0.0)):
                    pattern_extractor.main(days=14, input_modes_dir=run / "analysis/networks",
                                           output_dir=output_dir, runs=1, n_states=2,
                                           hamming_threshold=0, dataset_name="hestia",
                                           expected_model_id=model, input_preparation=run / "prepared.json")
            env = {"LLM_PROVIDER": "bedrock", "BEDROCK_MODEL_ID": model, "AWS_REGION": "us-east-2"}
            with patch.dict(os.environ, env), \
                 patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                 patch.object(research, "_worker", side_effect=worker):
                research.extract(run, ROOT, artifact, model)
            verify_duration(experiment, output, release, model, require_prepared=True, require_predictions=True)
            with patch.object(research, "formal_release_sha", return_value="old-release"):
                with self.assertRaisesRegex(ValueError, "different release"):
                    research.verify_prepared(run)
            from smart_home_sim.experiments import cli as hestia_cli
            from types import SimpleNamespace
            marker = artifact / "predictions/llm/complete_1.json"
            marker_bytes = marker.read_bytes()
            marker.write_text("{}")
            try:
                with patch.object(hestia_cli, "_active_formal_release", return_value=release), \
                     patch("experiment_config.current_model_identity", return_value=SimpleNamespace(model_id=model)), \
                     patch.object(hestia_cli, "score_duration") as score:
                    with self.assertRaises((ValueError, KeyError)):
                        hestia_cli.duration_evaluate_command(experiment.resolve(), output.resolve(), "both", (output / "artifacts").resolve())
                    score.assert_not_called()
            finally:
                marker.write_bytes(marker_bytes)
            from scripts.evaluate_9_duration import main as duration_main
            from smart_home_sim.experiments.duration import score_duration
            from types import SimpleNamespace
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan.model_dump(mode="json")))
            def execute_formal(commands, hestia_root, *, duration_workers, before_stage):
                before_stage("duration-evaluate")
                score_duration(experiment.resolve(), (output / "summary").resolve(), "both", (output / "artifacts").resolve())
            args = ["--stage", "evaluate", "--plan", str(plan_path), "--train-days", "14",
                    "--experiment", str(experiment), "--output-dir", str(output)]
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                 patch("scripts.evaluate_9_duration.current_model_identity", return_value=SimpleNamespace(model_id=model)), \
                 patch("scripts.evaluate_9_duration.execute_duration_commands", side_effect=execute_formal):
                self.assertEqual(duration_main(args), 0)
            real_score_runs = duration.score_runs
            def invalid_score(*args, **kwargs):
                rows = real_score_runs(*args, **kwargs)
                rows[0]["status"] = "invalid"
                return rows
            failed_summary = output / "invalid_summary"
            with patch.object(duration, "formal_release_sha", return_value=release["sha256"]), \
                 patch.object(duration, "score_runs", side_effect=invalid_score):
                with self.assertRaisesRegex(ValueError, "summary not written"):
                    score_duration(experiment.resolve(), failed_summary.resolve(), "both", (output / "artifacts").resolve())
            self.assertFalse((failed_summary / "evaluation9_duration_summary.json").exists())
            rows = score_runs([run], "frequency") + score_runs([run], "llm", {run: artifact})
            self.assertEqual([row["status"] for row in rows], ["complete", "complete"])
            changed = run / "analysis/states.txt"
            original = changed.read_bytes()
            changed.write_bytes(original + b"\n")
            with self.assertRaises(ValueError):
                verify_duration(experiment, output, release, model, require_prepared=True, require_predictions=True)
            changed.write_bytes(original)
            with self.assertRaises(ValueError):
                verify_duration(experiment, output, release, "other-model", require_prepared=True, require_predictions=True)
            raw_marker = experiment / "raw/runs/compact_base/seed_11/generated.json"
            original_marker = raw_marker.read_bytes()
            marker_data = json.loads(original_marker)
            marker_data["formal_release_sha256"] = "old-release"
            raw_marker.write_text(json.dumps(marker_data))
            try:
                with self.assertRaisesRegex(ValueError, "different release"):
                    verify_duration(experiment, output, release, model, require_prepared=True, require_predictions=True)
            finally:
                raw_marker.write_bytes(original_marker)
            for bad_path in (run / "input/sensors.txt", run / "truth/activities.json", run / "predictions/frequency_completion.json", artifact / "predictions/llm/complete_1.json", artifact / "predictions/llm/request.json"):
                original = bad_path.read_bytes()
                bad_path.write_bytes(b"{}")
                try:
                    with self.assertRaises((ValueError, KeyError)):
                        verify_duration(experiment, output, release, model, require_prepared=True, require_predictions=True)
                finally:
                    bad_path.write_bytes(original)
            raw_plan = read_json(experiment / "duration.json")
            raw_plan["raw_plan"]["hamming_threshold"] = 2
            (experiment / "duration.json").write_text(json.dumps(raw_plan))
            with self.assertRaises(ValueError):
                verify_duration(experiment, output, release, model, require_prepared=True, require_predictions=True)

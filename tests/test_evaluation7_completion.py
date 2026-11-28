import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import evaluate_7_parameter_sensitivity_adl_interpretation as evaluation7
from scripts import evaluate_10_switchbot as evaluation10
from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
from src.behavior_pattern_mining.generation_release import digest


class Evaluation7CompletionTests(unittest.TestCase):
    def test_producer_record_is_accepted_and_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "test" / "output"
            adl = root / "adl.csv"
            adl.write_text("test")
            release = {"sha256": "release", "payload": {"source_commit": "commit", "protocol": {
                "protocol_id": "test", "run_ids": [1, 2], "time_bands": ["Morning"],
                "aruba": {"n_states": [10, 15], "hamming_thresholds": [0],
                          "selection_model": "sol", "selection_metric": "mean_multilabel_f1",
                          "generation_days": 14, "sensor_representation": "individual",
                          "validation_days": [15, 154], "test_days": [155, 220]}}}}
            split = {"split_mode": "holdout", "evaluation_role": "validation",
                     "generation_start": "2020-01-01", "generation_end": "2020-01-15",
                     "evaluation_start": "2020-01-15", "evaluation_end": "2020-06-03",
                     "generation_days": 14, "validation_start_day": 15, "validation_end_day": 154,
                     "test_start_day": 155, "test_end_day": 220}
            rows = []
            for k in (10, 15):
                folder = root / str(k)
                folder.mkdir()
                contract = {"formal_release_sha256": "release", "runtime": {"model_name": "sol"},
                            "context": {"K": k, "h": 0, "days": 14}}
                (folder / "generation_contract.json").write_text(json.dumps({"payload": contract, "sha256": digest(contract)}))
                state = folder / "state.csv"
                state.write_text("state")
                for run in (1, 2):
                    pattern = folder / f"llm_sequences_modes_{k}_0_14days_{run}.json"
                    pattern.write_text("[]")
                    mode = folder / f"llm_mode_records_run{run}"
                    mode.mkdir()
                    (mode / "state_transition_Morning.json").write_text("[]")
                    (mode / "state_transition_Morning_metrics.json").write_text(json.dumps({"model": "sol", "run": run, "status": "empty_prediction"}))
                    row = {name: 0 for name in evaluation7.RUN_SUMMARY_FIELDNAMES}
                    row.update(condition_id=f"{k}_0_14days", n_states=k, hamming_threshold=0,
                               days=14, run=run, method="proposed", sensor_representation="individual",
                               patterns_path=str(pattern), state_series=str(state), **split)
                    row["mean_multilabel_f1"] = 1.0 if k == 15 else 0.0
                    rows.append(row)
            summaries = evaluation7.condition_summary_from_runs(rows, "mean_multilabel_f1")
            result = {"split": SimpleNamespace(metadata=lambda role: split), "condition_pairs": [(10, 0), (15, 0)],
                      "run_summary_rows": rows, "condition_summary_rows": summaries, "detail_rows": [],
                      "pred_label_rows": [], "true_label_rows": [], "time_band_rows": [],
                      "best_condition": summaries[0], "skipped_conditions": [], "skipped_runs": [],
                      "adl_source": str(adl), "wakeup_evaluation": None}
            with patch.object(sys, "argv", ["evaluation7", "--output-dir", str(output)]):
                args = evaluation7.parse_args()
            args.artifact_namespace = "test"
            args.runs = 2
            args.n_states_list = [10, 15]
            args.hamming_thresholds = [0]
            identity = SimpleNamespace(provider="bedrock", model_id="sol", result_name="sol")
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), patch.object(evaluation7, "current_model_identity", return_value=identity):
                evaluation7.write_outputs(args, result)
            manifest = output / "evaluation7_best_condition_manifest.json"
            validate_completion(manifest, release)
            plan = {"split": {}, "counts": {}, "network": {}, "dry_run_estimate": {"prompt_tokens_per_run_estimate": 1}}
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), patch.object(evaluation10, "prepare", return_value=plan) as prepare:
                self.assertEqual(evaluation10.main(["--snapshot", str(root), "--eval7-best-condition-manifest", str(manifest), "--dry-run"]), 0)
                self.assertEqual(prepare.call_args.kwargs["n_states"], 15)
            for artifact in (root / "15/state.csv", manifest,
                             output / "evaluation7_summary.json",
                             root / "15/llm_sequences_modes_15_0_14days_1.json"):
                with self.subTest(artifact=artifact.name):
                    original = artifact.read_bytes()
                    artifact.write_bytes(original + b" ")
                    with self.assertRaisesRegex(ValueError, "checksum"):
                        validate_completion(manifest, release)
                    artifact.write_bytes(original)
            receipt = output / "evaluation7_completion.json"
            record = json.loads(receipt.read_text())
            receipt.unlink()
            with self.assertRaises(FileNotFoundError):
                validate_completion(manifest, release)
            receipt.write_text(json.dumps(record))
            wrong_release = {**release, "sha256": "old"}
            with self.assertRaisesRegex(ValueError, "release mismatch"):
                validate_completion(manifest, wrong_release)
            from src.behavior_pattern_mining.generation_release import sha256
            original_manifest = manifest.read_bytes()
            changed_manifest = json.loads(original_manifest)
            changed_manifest.update(K=10, n_states=10)
            manifest.write_text(json.dumps(changed_manifest))
            changed_record = json.loads(receipt.read_text())
            changed_record["files"][str(manifest.resolve())] = sha256(manifest)
            receipt.write_text(json.dumps(changed_record))
            with self.assertRaisesRegex(ValueError, "selection disagrees"):
                validate_completion(manifest, release)
            manifest.write_bytes(original_manifest)
            receipt.write_text(json.dumps(record))
            contract_path = root / "15/generation_contract.json"
            original_contract = contract_path.read_bytes()
            changed_contract = json.loads(original_contract)
            changed_contract["payload"]["runtime"]["model_name"] = "other"
            changed_contract["sha256"] = digest(changed_contract["payload"])
            contract_path.write_text(json.dumps(changed_contract))
            changed_record = json.loads(receipt.read_text())
            changed_record["files"][str(contract_path.resolve())] = sha256(contract_path)
            receipt.write_text(json.dumps(changed_record))
            with self.assertRaisesRegex(ValueError, "same preregistered model"):
                validate_completion(manifest, release)
            contract_path.write_bytes(original_contract)
            receipt.write_text(json.dumps(record))
            rows.append(rows[0])
            from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_rows
            with self.assertRaisesRegex(ValueError, "duplicate"):
                validate_rows(rows, release)
            rows.pop()
            with self.assertRaisesRegex(ValueError, "incomplete"):
                validate_rows(rows[:-1], release)
            changed = [dict(row) for row in rows]
            changed[0]["hamming_threshold"] = 1
            with self.assertRaisesRegex(ValueError, "unexpected"):
                validate_rows(changed, release)
            changed = [dict(row) for row in rows]
            changed[0]["evaluation_role"] = "test"
            with self.assertRaisesRegex(ValueError, "split mismatch"):
                validate_rows(changed, release)
            removed = root / "15/llm_sequences_modes_15_0_14days_2.json"
            saved = removed.read_bytes()
            removed.unlink()
            with self.assertRaises(FileNotFoundError):
                validate_completion(manifest, release)
            removed.write_bytes(saved)


if __name__ == "__main__":
    unittest.main()

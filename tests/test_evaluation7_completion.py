import csv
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
import test_evaluation10_switchbot as eval10_fixtures


class Evaluation7CompletionTests(unittest.TestCase):
    @patch("src.behavior_pattern_mining.evaluation.aruba_formal_inputs.verify_14_generation")
    def test_producer_record_is_accepted_and_tampering_is_rejected(self, _verify_14_generation):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "results" / "test" / "evaluation7"
            adl = root / "adl.csv"
            adl.write_text("start_time,end_time,raw_label,adl_category\n2020-01-01 00:00:00,2020-08-08 00:00:00,Meal_Preparation,Meal\n")
            _verify_14_generation.return_value = {"source": str(adl)}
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
            folders = {}
            for k in (10, 15):
                folder = root / "results" / "test" / f"aruba_individual_{k}_0_14days"
                folder.mkdir(parents=True)
                folders[k] = folder
                contract = {"formal_release_sha256": "release", "runtime": {"model_name": "sol"},
                            "context": {"K": k, "h": 0, "days": 14}}
                (folder / "generation_contract.json").write_text(json.dumps({"payload": contract, "sha256": digest(contract)}))
                state = root / "output" / "test" / f"6_adl_evaluation_aruba_individual_{k}_0_14days" / "state_series.csv"
                state.parent.mkdir(parents=True)
                state.write_text("start_time,end_time,state_id\n2020-01-01 00:00:00,2020-08-08 00:00:00,状態1\n")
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
            with patch.object(sys, "argv", ["evaluation7", "--output-dir", str(output)]):
                args = evaluation7.parse_args()
            args.artifact_namespace = "test"
            args.runs = 2
            args.n_states_list = [10, 15]
            args.hamming_thresholds = [0]
            args.dataset = "aruba"
            args.patterns_template = str(root / "results" / "test" / "aruba_individual_{n_states}_{hamming_threshold}_{days}days" / "llm_sequences_modes_{n_states}_{hamming_threshold}_{days}days_{run}.json")
            args.state_series_template = str(root / "output" / "test" / "6_adl_evaluation_aruba_individual_{n_states}_{hamming_threshold}_{days}days" / "state_series.csv")
            args.labeled_casas = root / "missing.txt"
            args.adl_intervals = adl
            identity = SimpleNamespace(provider="bedrock", model_id="sol", result_name="sol")
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), patch.object(evaluation7, "current_model_identity", return_value=identity), patch.object(evaluation7, "current_model_results_root", return_value=root / "results"), patch.object(evaluation7, "current_model_output_root", return_value=root / "output"):
                state = Path(rows[-1]["state_series"])
                original_state = state.read_bytes()
                score = evaluation7.evaluate_method

                def mutate_during_score(*values, **kwargs):
                    outcome = score(*values, **kwargs)
                    state.write_bytes(original_state + b"\n")
                    return outcome

                with patch.object(evaluation7, "evaluate_method", side_effect=mutate_during_score):
                    with self.assertRaisesRegex(ValueError, "changed during scoring"):
                        evaluation7.evaluate_conditions(args)
                self.assertFalse((output / "evaluation7_completion.json").exists())
                state.write_bytes(original_state)
                result = evaluation7.evaluate_conditions(args)
                state = Path(rows[-1]["state_series"])
                original_state = state.read_bytes()
                state.write_bytes(original_state + b"changed")
                with self.assertRaisesRegex(ValueError, "changed during scoring"):
                    evaluation7.write_outputs(args, result)
                self.assertFalse((output / "evaluation7_completion.json").exists())
                state.write_bytes(original_state)
                evaluation7.write_outputs(args, result)
            manifest = output / "evaluation7_best_condition_manifest.json"
            validate_completion(manifest, release)
            snapshot = eval10_fixtures.Evaluation10SwitchBotTests().make_snapshot(root)
            home_output = root / "home_output"
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release):
                self.assertEqual(evaluation10.main(["--snapshot", str(snapshot), "--eval7-best-condition-manifest", str(manifest), "--stage", "prepare", "--output-dir", str(home_output)]), 0)
            home_preparation = json.loads((home_output / "preparation.json").read_text())
            self.assertEqual(home_preparation["parameters"]["n_states"], 10)
            self.assertEqual(home_preparation["parameters"]["hamming_threshold"], 0)

            def assert_cli_rejects(active_release=release):
                with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=active_release), \
                     patch.object(evaluation10, "prepare") as prepare, \
                     patch.object(evaluation10, "resume_extract") as extract:
                    self.assertEqual(evaluation10.main(["--snapshot", str(snapshot), "--eval7-best-condition-manifest", str(manifest), "--stage", "prepare"]), 2)
                    prepare.assert_not_called()
                    extract.assert_not_called()

            for artifact in (Path(rows[-1]["state_series"]), manifest,
                             output / "evaluation7_summary.json",
                             output / "evaluation7_condition_summary_by_run.csv",
                             folders[15] / "llm_sequences_modes_15_0_14days_1.json"):
                with self.subTest(artifact=artifact.name):
                    original = artifact.read_bytes()
                    artifact.write_bytes(original + b" ")
                    with self.assertRaisesRegex(ValueError, "checksum"):
                        validate_completion(manifest, release)
                    assert_cli_rejects()
                    artifact.write_bytes(original)
            receipt = output / "evaluation7_completion.json"
            record = json.loads(receipt.read_text())
            receipt.unlink()
            with self.assertRaises(FileNotFoundError):
                validate_completion(manifest, release)
            assert_cli_rejects()
            receipt.write_text(json.dumps(record))
            wrong_release = {**release, "sha256": "old"}
            with self.assertRaisesRegex(ValueError, "release mismatch"):
                validate_completion(manifest, wrong_release)
            assert_cli_rejects(wrong_release)
            from src.behavior_pattern_mining.generation_release import sha256
            original_manifest = manifest.read_bytes()
            changed_manifest = json.loads(original_manifest)
            changed_manifest.update(K=15, n_states=15)
            manifest.write_text(json.dumps(changed_manifest))
            changed_record = json.loads(receipt.read_text())
            changed_record["files"][str(manifest.resolve())] = sha256(manifest)
            receipt.write_text(json.dumps(changed_record))
            with self.assertRaisesRegex(ValueError, "selection disagrees"):
                validate_completion(manifest, release)
            assert_cli_rejects()
            manifest.write_bytes(original_manifest)
            receipt.write_text(json.dumps(record))
            contract_path = folders[15] / "generation_contract.json"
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
            assert_cli_rejects()
            contract_path.write_bytes(original_contract)
            receipt.write_text(json.dumps(record))
            rows.append(rows[0])
            from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_rows
            with self.assertRaisesRegex(ValueError, "duplicate"):
                validate_rows(rows, release)
            rows.pop()
            with self.assertRaisesRegex(ValueError, "incomplete"):
                validate_rows(rows[:-1], release)
            run_csv = output / "evaluation7_condition_summary_by_run.csv"
            original_csv = run_csv.read_bytes()
            with run_csv.open(newline="", encoding="utf-8") as stream:
                reader = csv.DictReader(stream)
                fieldnames = reader.fieldnames
                saved_rows = list(reader)
            bad_condition = [dict(row) for row in saved_rows]
            bad_condition[0]["hamming_threshold"] = "1"
            bad_split = [dict(row) for row in saved_rows]
            bad_split[0]["evaluation_role"] = "test"
            for modified in (saved_rows[:-1], saved_rows + [saved_rows[0]], bad_condition, bad_split):
                with run_csv.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(modified)
                changed_record = dict(record, files=dict(record["files"]))
                changed_record["files"][str(run_csv.resolve())] = sha256(run_csv)
                receipt.write_text(json.dumps(changed_record))
                assert_cli_rejects()
            run_csv.write_bytes(original_csv)
            receipt.write_text(json.dumps(record))
            changed = [dict(row) for row in rows]
            changed[0]["hamming_threshold"] = 1
            with self.assertRaisesRegex(ValueError, "unexpected"):
                validate_rows(changed, release)
            changed = [dict(row) for row in rows]
            changed[0]["evaluation_role"] = "test"
            with self.assertRaisesRegex(ValueError, "split mismatch"):
                validate_rows(changed, release)
            removed = folders[15] / "llm_sequences_modes_15_0_14days_2.json"
            saved = removed.read_bytes()
            removed.unlink()
            with self.assertRaises(FileNotFoundError):
                validate_completion(manifest, release)
            assert_cli_rejects()
            removed.write_bytes(saved)


if __name__ == "__main__":
    unittest.main()

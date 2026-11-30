import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import unittest
from unittest.mock import Mock, patch

from src.behavior_pattern_mining.generation_release import (
    check_release, freeze, selection_release, snapshot_manifest, validate_run_grid,
)
from src.behavior_pattern_mining.llm.formal_generation import (
    InvalidGenerationResponse, completion_rows, validate_evaluation_args, validate_response,
    validate_selection_manifest,
)
from src.behavior_pattern_mining.llm.provenance import digest, recorded_call, generation_contract


class ReleaseTests(unittest.TestCase):
    def test_downstream_selection_parent_is_frozen_and_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            (source / "configs").mkdir(parents=True)
            (source / "src").mkdir()
            (source / "src/code.py").write_text("value = 1\n")
            protocol = {"release_scope": "evaluation7_generation", "models": ["us.openai.gpt-6.2-sol"],
                        "runtime": {}, "transport": {}, "run_ids": [1],
                        "time_bands": ["Morning"], "aruba": {"selection_model": "us.openai.gpt-6.2-sol"}}
            (source / "configs/protocol.json").write_text(json.dumps(protocol))
            parent = snapshot_manifest(source, "configs/protocol.json", "parent-commit")
            path = root / "freeze_manifest.json"
            path.write_text(json.dumps(parent))
            downstream_protocol = {**protocol, "release_scope": "downstream_generation",
                                   "models": ["us.anthropic.claude-opus-5-5"],
                                   "selection_authority": {"model": "us.openai.gpt-6.2-sol",
                                       "opus_results_may_select_downstream_condition": False},
                                   "selection_parent_sha256": parent["sha256"]}
            child = {"payload": {"protocol": downstream_protocol}}
            with patch.dict(os.environ, {"BPM_SELECTION_RELEASE": str(path)}):
                self.assertEqual(selection_release(child), parent)
                downstream_protocol["run_ids"] = [1, 2]
                with self.assertRaisesRegex(ValueError, "conditions differ"):
                    selection_release(child)
                downstream_protocol["run_ids"] = [1]
                downstream_protocol["selection_parent_sha256"] = "wrong"
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    selection_release(child)
                downstream_protocol["selection_parent_sha256"] = parent["sha256"]
                (source / "src/code.py").write_text("value = 2\n")
                with self.assertRaisesRegex(ValueError, "changed after freeze"):
                    selection_release(child)
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(ValueError, "BPM_SELECTION_RELEASE"):
                    selection_release(child)

    def repository(self, root):
        (root / "configs").mkdir()
        (root / "src").mkdir()
        (root / "configs/protocol.json").write_text('{"protocol_id":"test"}')
        (root / "src/code.py").write_text("value = 1\n")
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "fixture"], check=True)

    def test_freeze_rejects_dirty_and_untracked_generation_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); self.repository(root)
            (root / "src/code.py").write_text("value = 2\n")
            with self.assertRaisesRegex(ValueError, "uncommitted"):
                freeze(root, root / "configs/protocol.json", root / "release.json")
            (root / "src/code.py").write_text("value = 1\n")
            (root / "src/new.py").write_text("")
            with self.assertRaisesRegex(ValueError, "commit source"):
                freeze(root, root / "configs/protocol.json", root / "release.json")
            self.assertFalse((root / "release.json").exists())

    def test_freeze_rejects_deleted_tracked_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); self.repository(root)
            (root / "src/code.py").unlink()
            with self.assertRaisesRegex(ValueError, "uncommitted"):
                freeze(root, root / "configs/protocol.json", root / "release.json")

    def test_freeze_check_tamper_and_environment_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); self.repository(root)
            path = root / "release.json"
            result = freeze(root, root / "configs/protocol.json", path)
            self.assertEqual(check_release(path, root), result)
            with self.assertRaises(FileExistsError): freeze(root, root / "configs/protocol.json", path)
            with patch("src.behavior_pattern_mining.generation_release.environment", return_value={}):
                with self.assertRaisesRegex(ValueError, "dependency"): check_release(path, root)
            (root / "src/code.py").write_text("value = 2\n")
            with self.assertRaisesRegex(ValueError, "changed after freeze"): check_release(path, root)
            (root / "src/code.py").write_text("value = 1\n")
            result["payload"]["protocol"]["protocol_id"] = "changed"
            path.write_text(json.dumps(result))
            with self.assertRaisesRegex(ValueError, "checksum"): check_release(path, root)

    def test_all_requested_runs_and_bands_including_empty_are_required(self):
        rows = [{"run": run, "time_band": band, "status": "empty_prediction"}
                for run in range(1, 6) for band in ("Morning", "Night")]
        self.assertEqual(validate_run_grid({"a": rows, "b": rows}, range(1, 6), ["Morning", "Night"]),
                         {"a": 10, "b": 10})
        for invalid in [rows[:-1], rows + rows[:1], [dict(r, status="failure") for r in rows]]:
            with self.assertRaises(ValueError):
                validate_run_grid({"a": rows, "b": invalid}, range(1, 6), ["Morning", "Night"])


class FormalGenerationTests(unittest.TestCase):
    def setUp(self):
        self.release = {"sha256": "frozen", "payload": {"protocol": {
            "protocol_id": "new", "completion": {"application_attempt_limit": 2},
            "run_ids": [1, 2, 3, 4, 5], "time_bands": ["Morning"],
            "aruba": {"n_states": [10, 15], "hamming_thresholds": [0, 1],
                      "selection_metric": "mean_multilabel_f1", "selection_model": "sol"},
        }}}
        self.config = SimpleNamespace(provider="bedrock", model_name="model", temperature=None,
                                      region_name="region", max_tokens=10)

    def call(self, root, name, response, prompt="prompt"):
        fn = Mock(return_value=(response, "mock", {}, 0.1))
        with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release):
            result = recorded_call(self.config, prompt, root, name, fn)
        return result, fn

    def test_empty_response_is_completed_and_replayed_without_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.call(root, "run1_Morning_attempt1", "[]")
            result, fn = self.call(root, "run1_Morning_attempt2", "should not be used")
            self.assertEqual(result[0], "[]"); fn.assert_not_called()
            with self.assertRaisesRegex(ValueError, "differs"):
                self.call(root, "run1_Morning_attempt2", "[]", prompt="changed")

    def test_generation_requires_all_inputs_before_any_request(self):
        with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release):
            with self.assertRaisesRegex(ValueError, "every time band"):
                generation_contract(self.config, {})
            contract = generation_contract(self.config, {"state_transition_Morning.json": "prompt"})
            self.assertEqual(contract["payload"]["formal_release_sha256"], "frozen")

    def test_invalid_response_is_retained_and_cannot_be_selected_away(self):
        for response in ["not JSON", '[{"name":"partial"}]', '[null]', '"not array"']:
            with self.subTest(response=response), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                with self.assertRaises(InvalidGenerationResponse):
                    self.call(root, "run1_Morning_attempt1", response)
                saved = root / "requests/run1_Morning_attempt1_response.json"
                self.assertEqual(json.loads(saved.read_text())["raw_response"], response)
                with self.assertRaises(InvalidGenerationResponse):
                    self.call(root, "run1_Morning_attempt2", "[]")

    def test_transport_budget_survives_resumes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); fn = Mock(side_effect=RuntimeError("transport"))
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release):
                with self.assertRaisesRegex(RuntimeError, "transport"):
                    recorded_call(self.config, "prompt", root, "run1_Morning_attempt1", fn)
                for attempt in (1, 2, 3):
                    with self.assertRaisesRegex(RuntimeError, "unknown delivery status"):
                        recorded_call(self.config, "prompt", root, f"run1_Morning_attempt{attempt}", fn)
            self.assertEqual(fn.call_count, 1)

    def test_interruption_before_response_save_blocks_resend(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fn = Mock(side_effect=KeyboardInterrupt())
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release):
                with self.assertRaises(KeyboardInterrupt):
                    recorded_call(self.config, "prompt", root, "run1_Morning_attempt1", fn)
                with self.assertRaisesRegex(RuntimeError, "unknown delivery status"):
                    recorded_call(self.config, "prompt", root, "run1_Morning_attempt2", fn)
            self.assertEqual(fn.call_count, 1)

    def test_concurrent_calls_reuse_one_saved_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entered = Event()
            proceed = Event()

            def invoke(config, prompt):
                entered.set()
                self.assertTrue(proceed.wait(5))
                return "[]", "mock", {}, 0.1

            fn = Mock(side_effect=invoke)
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release):
                with ThreadPoolExecutor(max_workers=2) as executor:
                    first = executor.submit(recorded_call, self.config, "prompt", root, "run1_Morning_attempt1", fn)
                    self.assertTrue(entered.wait(5))
                    second = executor.submit(recorded_call, self.config, "prompt", root, "run1_Morning_attempt2", fn)
                    proceed.set()
                    self.assertEqual(first.result()[0], "[]")
                    self.assertEqual(second.result()[0], "[]")
            self.assertEqual(fn.call_count, 1)

    def test_valid_full_and_strict_schemas_and_unknown_label_are_preserved(self):
        row = {"パターン名": "test", "解釈の根拠": "observed", "ADL系列ラベル": ["Unknown_ADL"],
               "遷移のパターン": ["状態1", "状態2"]}
        self.assertEqual(len(validate_response(json.dumps([row]))), 1)
        strict = {"time_band": "Morning", "pattern_name": "test", "rationale": "observed",
                  "adl_sequence": ["Meal"], "state_sequence": ["状態1", "状態2"]}
        self.assertEqual(len(validate_response(json.dumps([strict]))), 1)
        with self.assertRaises(InvalidGenerationResponse): validate_response(json.dumps([row, None]))
        with self.assertRaises(InvalidGenerationResponse):
            validate_response(json.dumps([strict]), expected_band="Night")

    def test_formal_scoring_rejects_missing_run_skip_and_changed_label_mode(self):
        args = SimpleNamespace(runs=5, label_mode="nine", skip_missing_runs=False,
                               output_dir=Path("results/new/comparison"))
        validate_evaluation_args(args, self.release)
        for key, value in [("runs", 4), ("label_mode", "legacy10"), ("skip_missing_runs", True)]:
            changed = SimpleNamespace(**{**vars(args), key: value})
            with self.assertRaises(ValueError): validate_evaluation_args(changed, self.release)

    def test_direct_empty_outputs_count_as_complete_and_missing_band_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = {"formal_release_sha256": "frozen", "runtime": {"model_name": "model"}}
            (root / "generation_contract.json").write_text(json.dumps({"sha256": digest(payload), "payload": payload}))
            for run in range(1, 6):
                (root / f"{run}.json").write_text("[]")
                (root / f"llm_direct_run{run}_metadata.json").write_text(json.dumps({
                    "run": run, "model_id": "model", "llm_only_time_mode": "split",
                    "time_periods": [{"time_period": "Morning", "status": "empty_prediction"}],
                }))
            self.assertEqual(len(completion_rows(root, "direct", range(1, 6), ["Morning"], self.release)), 5)
            (root / "5.json").unlink()
            with self.assertRaises(FileNotFoundError): completion_rows(root, "direct", range(1, 6), ["Morning"], self.release)

    def test_selection_requires_new_release_validation_and_shared_sol_condition(self):
        manifest = {"formal_release_sha256": "frozen", "artifact_namespace": "new",
                    "scoring_label_mode": "nine", "evaluation_role": "validation", "match_mode": "exact",
                    "min_overlap_ratio_for_true_label": 0.1, "generation_days": 14,
                    "selection_metric": "mean_multilabel_f1", "validation_start_day": 15,
                    "validation_end_day": 154, "test_start_day": 155, "test_end_day": 220,
                    "model": {"model_id": "sol"}}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "selection.json"; p.write_text(json.dumps(manifest))
            self.assertEqual(validate_selection_manifest(p, self.release), manifest)
            for key, value in [("formal_release_sha256", "old"), ("evaluation_role", "test"),
                               ("scoring_label_mode", "legacy10"), ("model", {"model_id": "fable"})]:
                p.write_text(json.dumps({**manifest, key: value}))
                with self.assertRaises(ValueError): validate_selection_manifest(p, self.release)

    def test_post_wakeup_activity_semantics_do_not_imply_endpoint_detection(self):
        from datetime import datetime, timedelta
        from src.behavior_pattern_mining.evaluation.adl import ADLInterval
        from src.behavior_pattern_mining.evaluation.adl_interpretation_set import InterpretationPattern, PatternOccurrenceInterval
        from src.behavior_pattern_mining.evaluation.adl_set_policy import evaluate_adl_sets
        from src.behavior_pattern_mining.evaluation.wakeup import infer_wakeup_events, score_wakeup_events
        t = datetime(2020, 1, 2, 7)
        sleep = ADLInterval(t - timedelta(hours=8), t, "Sleeping", "Sleep")
        decisions = infer_wakeup_events([sleep], coverage_start=datetime(2020, 1, 1, 12),
                                       coverage_end=datetime(2020, 1, 3, 12))
        p = InterpretationPattern("P", "morning", ("A", "B"), ("Wake-up", "Meal"))
        occurrence = PatternOccurrenceInterval("P", "morning", ("A", "B"),
                                              t + timedelta(minutes=1), t + timedelta(minutes=10))
        meal = ADLInterval(occurrence.start_time, occurrence.end_time, "Meal_Preparation", "Meal")
        _, summary = evaluate_adl_sets([p], [occurrence], [meal], 0.1)
        self.assertEqual(summary["mean_multilabel_f1"], 1.0)
        event = score_wakeup_events([p], [occurrence], decisions)
        self.assertEqual(event["event_tp"], 0)
        self.assertEqual(event["event_fn"], 1)

    def test_wakeup_metadata_labels_the_secondary_diagnostic(self):
        from src.behavior_pattern_mining.evaluation.wakeup_output import WakeupEvaluation
        with tempfile.TemporaryDirectory() as tmp:
            metadata = WakeupEvaluation([]).write(tmp)
            self.assertEqual(metadata["generation_label_semantics"], "post_wakeup_activity_context")
            self.assertEqual(metadata["metric_scope"], "secondary_temporal_support_diagnostic")
            self.assertFalse(metadata["used_for_parameter_selection"])
            self.assertIsNone(metadata["new_event10_f1"])


if __name__ == "__main__":
    unittest.main()

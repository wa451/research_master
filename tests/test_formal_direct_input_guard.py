"""Generation-only checks; no parameter selection or external inference."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import run_evaluation6_strict_ablation as strict
from src.behavior_pattern_mining.llm import direct_log_extractor as direct


class FormalDirectInputGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = self.root / "events.txt"
        self.raw.write_text("\n".join(
            f"2020-01-01 {hour}:00:00 M1 {value}"
            for hour, value in (("01", "ON"), ("02", "OFF"), ("07", "ON"),
                                ("08", "OFF"), ("12", "ON"), ("13", "OFF"),
                                ("19", "ON"), ("20", "OFF"))
        ) + "\n")
        self.table = self.root / "states.txt"
        self.table.write_text("状態\tM1\n状態1\t0\n状態2\t1\n", encoding="utf-8")
        self.mapping = self.root / "map.json"
        self.mapping.write_text('{"M1":"M1"}')
        self.manifest = self.root / "selection.json"
        self.manifest.write_text('{}')
        self.release = {"sha256": "test-only", "payload": {"protocol": {
            "protocol_id": "test-namespace", "run_ids": [1],
            "time_bands": ["Morning", "Daytime", "Night", "Midnight"],
            "aruba": {"smoothing_window_sec": 5},
            "completion": {"application_attempt_limit": 2}}}}
        self.selection = {"n_states": 2, "hamming_threshold": 0, "generation_days": 14}
        self.prepared = {"state_table": str(self.table), "source": str(self.raw),
                         "sensor_map": str(self.mapping)}
        self.config = SimpleNamespace(provider="bedrock", model_name="us.openai.gpt-5.6-sol",
                                      temperature=None, region_name="us-east-2", max_tokens=100)
        self.args = dict(log_days=14, state_days=14, runs=1, n_states=2, hamming_threshold=0,
                         smoothing_window_sec=5, dataset_name="aruba_individual",
                         sensor_map_path=self.mapping, output_dir=self.root / "test-namespace" / "direct",
                         best_condition_manifest=self.manifest)
        for target, value in (("load_dotenv", None), ("resolve_llm_runtime_config", self.config),
                              ("find_state_file", self.table)):
            p = patch.object(direct, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(direct, "INPUT_LOG_PATH", self.raw)
        p.start(); self.addCleanup(p.stop)
        p = patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release)
        p.start(); self.addCleanup(p.stop)
        p = patch("src.behavior_pattern_mining.evaluation.aruba_formal_inputs.selected_14_preparation",
                  return_value=(self.selection, self.prepared))
        self.verify = p.start(); self.addCleanup(p.stop)

    def test_formal_generation_preserves_request_response_and_reuses_result(self):
        response = json.dumps([{"パターン名": "食事", "ADL系列ラベル": ["Meal"],
                                "解釈の根拠": "test", "遷移のパターン": ["状態1", "状態2"]}], ensure_ascii=False)
        with patch.object(direct, "call_llm", return_value=(response, "mock", {}, 0.0)) as call:
            direct.main(**self.args)
            direct.main(**self.args)
        self.assertEqual(call.call_count, 4)
        directory = self.args["output_dir"]
        contract = json.loads((directory / "generation_contract.json").read_text())
        output = json.loads((directory / "1.json").read_text())
        self.assertEqual({item["time_period"] for item in output}, set(self.release["payload"]["protocol"]["time_bands"]))
        for band in self.release["payload"]["protocol"]["time_bands"]:
            request = json.loads((directory / "requests" / f"run1_{band}_attempt1.json").read_text())
            saved = json.loads((directory / "requests" / f"run1_{band}_attempt1_response.json").read_text())
            self.assertEqual(request["payload"]["messages"][0]["content"], contract["payload"]["requests"][band])
            self.assertIn("数字nは状態n", request["payload"]["messages"][0]["content"])
            self.assertEqual(saved["raw_response"], response)

    def test_downstream_generation_uses_verified_parent_inputs(self):
        self.release["payload"]["protocol"]["release_scope"] = "downstream_generation"
        with (patch.object(direct, "INPUT_LOG_PATH", self.root / "missing-default.txt"),
              patch.object(direct, "find_state_file", side_effect=AssertionError("default state table used")),
              patch.object(direct, "call_llm", return_value=("[]", "mock", {}, 0.0)) as call):
            with self.assertRaisesRegex(ValueError, "plan has not been prepared"):
                direct.main(**self.args)
            call.assert_not_called()
            direct.main(**self.args, prepare_only=True)
            call.assert_not_called()
            direct.main(**self.args, verify_only=True)
            call.assert_not_called()
            direct.main(**self.args)
        self.assertEqual(call.call_count, 4)
        contract = json.loads((self.args["output_dir"] / "generation_contract.json").read_text())
        self.assertEqual(contract["payload"]["context"]["source_log"], str(self.raw.resolve()))
        self.assertEqual(contract["payload"]["context"]["state_table"], str(self.table.resolve()))

    def test_formal_checkpoint_tampering_does_not_trigger_a_resend(self):
        with patch.object(direct, "call_llm", return_value=("[]", "mock", {}, 0.0)) as call:
            direct.main(**self.args)
            (self.args["output_dir"] / "1.json").write_text('[{"time_period":"Morning"}]')
            with self.assertRaisesRegex(ValueError, "differs from saved responses"):
                direct.main(**self.args)
        self.assertEqual(call.call_count, 4)

    def test_rejects_missing_selection_and_inconsistent_generation_before_input_processing(self):
        cases = [dict(best_condition_manifest=None), dict(n_states=3), dict(hamming_threshold=1),
                 dict(log_days=15), dict(state_days=15), dict(runs=2), dict(smoothing_window_sec=6),
                 dict(dataset_name="aruba"), dict(llm_only_time_mode="legacy")]
        for changed in cases:
            with self.subTest(changed=changed), patch.object(direct, "prepare_input_csv") as prepare:
                with self.assertRaises(ValueError):
                    direct.main(**(self.args | changed))
                prepare.assert_not_called()
        with patch.object(direct, "prepare_input_csv") as prepare:
            self.verify.side_effect = ValueError("old or incomplete selection")
            with self.assertRaisesRegex(ValueError, "old or incomplete"):
                direct.main(**self.args)
            prepare.assert_not_called()

    def test_rejects_altered_source_table_or_mapping_before_input_processing(self):
        for key in ("source", "state_table", "sensor_map"):
            with self.subTest(key=key):
                alternate = self.root / (key + "-other")
                alternate.write_text("different")
                old = self.prepared[key]
                self.prepared[key] = str(alternate)
                try:
                    with patch.object(direct, "prepare_input_csv") as prepare:
                        with self.assertRaisesRegex(ValueError, "source or state definition"):
                            direct.main(**self.args)
                        prepare.assert_not_called()
                finally:
                    self.prepared[key] = old

    def test_unknown_state_response_is_retained_with_reason_and_not_resent(self):
        invalid = json.dumps([{"パターン名": "invalid", "ADL系列ラベル": ["Meal"],
                               "解釈の根拠": "test", "遷移のパターン": ["状態1", "状態999"]}], ensure_ascii=False)
        with patch.object(direct, "call_llm", side_effect=[(invalid, "mock", {}, 0.0)] + [("[]", "mock", {}, 0.0)] * 3) as call:
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "processed but some failed"):
                    direct.main(**self.args)
            self.assertEqual(call.call_count, 4)
        responses = list((self.args["output_dir"] / "requests").glob("*_response.json"))
        self.assertEqual(len(responses), 4)
        saved = json.loads((self.args["output_dir"] / "requests/run1_Morning_attempt1_response.json").read_text())
        self.assertEqual(saved["raw_response"], invalid)
        self.assertIn("状態999", saved["validation_error"])
        self.assertEqual(saved["failure_class"], "unknown_state_id")
        self.assertEqual(saved["format_processing"]["status"], "rejected")
        self.assertEqual(saved["generation_identity"]["run"], 1)
        self.assertEqual(saved["generation_identity"]["time_band"], "Morning")
        self.assertEqual(saved["generation_identity"]["method"], "llm_only")
        self.assertTrue(saved["generation_identity"]["generation_contract_sha256"])
        self.assertFalse((self.args["output_dir"] / "1.json").exists())
        failures = json.loads((self.args["output_dir"] / "generation_failures.json").read_text())
        self.assertEqual(failures["failures"][0]["failure_class"], "unknown_state_id")
        self.assertEqual(failures["failures"][0]["condition"], {"K": 2, "h": 0, "days": 14})
        status = json.loads((self.args["output_dir"] / "generation_status.json").read_text())
        self.assertTrue(status["processing_complete"])
        self.assertFalse(status["generation_complete"])
        self.assertEqual(status["failures"][0]["time_band"], "Morning")
        from src.behavior_pattern_mining.llm.formal_generation import completion_rows
        with self.assertRaises(FileNotFoundError):
            completion_rows(self.args["output_dir"], "direct", [1], self.release["payload"]["protocol"]["time_bands"], self.release)
        response_path = self.args["output_dir"] / "requests/run1_Morning_attempt1_response.json"
        saved["processed_response"] = "[]"
        response_path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        with patch.object(direct, "call_llm") as call:
            with self.assertRaisesRegex(ValueError, "saved failure processing differs"):
                direct.main(**self.args)
            call.assert_not_called()

    def test_unknown_delivery_stops_without_advancing_or_resending(self):
        with patch.object(direct, "call_llm", side_effect=RuntimeError("delivery unknown")) as call:
            with self.assertRaisesRegex(RuntimeError, "delivery unknown"):
                direct.main(**self.args)
            self.assertEqual(call.call_count, 1)
        pending = list((self.args["output_dir"] / "requests").glob("*.pending"))
        self.assertEqual(len(pending), 1)
        self.assertFalse((self.args["output_dir"] / "1.json").exists())

    def test_fable_failure_continues_and_is_listed(self):
        config = SimpleNamespace(provider="bedrock", model_name="us.anthropic.claude-fable-5",
                                 temperature=None, region_name="us-east-2", max_tokens=100)
        with patch.object(direct, "resolve_llm_runtime_config", return_value=config), \
             patch.object(direct, "call_llm", side_effect=[("invalid", "mock", {}, 0.0)] + [("[]", "mock", {}, 0.0)] * 3) as call:
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "processed but some failed"):
                    direct.main(**self.args)
            self.assertEqual(call.call_count, 4)
        status = json.loads((self.args["output_dir"] / "generation_status.json").read_text())
        self.assertEqual(status["model"], config.model_name)
        self.assertTrue(status["processing_complete"])
        self.assertFalse(status["generation_complete"])

    def test_guardrail_stop_does_not_continue_to_next_request(self):
        with patch.object(direct, "call_llm", return_value=("[]", "mock", {"stop_reason": "guardrail_intervened"}, 0.0)) as call:
            with self.assertRaisesRegex(RuntimeError, "not safe to continue"):
                direct.main(**self.args)
            self.assertEqual(call.call_count, 1)
        self.assertFalse((self.args["output_dir"] / "1.json").exists())
        index = json.loads((self.args["output_dir"] / "generation_failures.json").read_text())
        self.assertEqual(index["failures"][0]["failure_class"], "provider_stop")

    def test_formal_rejects_input_truncation(self):
        with patch.object(direct, "MAX_ROWS", 1), patch.object(direct, "call_llm") as call:
            with self.assertRaisesRegex(ValueError, "forbids truncating"):
                direct.main(**self.args)
            call.assert_not_called()

    def test_strict_checks_selected_inputs_before_building_prompts(self):
        for band in self.release["payload"]["protocol"]["time_bands"]:
            (self.root / f"state_transition_{band}.json").write_text('{}')
        self.release["payload"]["protocol"]["models"] = [self.config.model_name]
        args = SimpleNamespace(best_condition_manifest=self.manifest, runs=1, input_modes_dir=None)
        condition = SimpleNamespace(sensor_representation="individual")
        paths = SimpleNamespace(state_table=self.table, network_dir=self.root)
        with (patch.object(strict, "parse_args", return_value=args),
              patch.object(strict, "load_strict_condition", return_value=condition),
              patch.object(strict, "_validate_overrides"),
              patch.object(strict, "current_model_identity", return_value=SimpleNamespace(model_id=self.config.model_name)),
              patch.object(strict, "strict_ablation_paths", return_value=paths),
              patch.object(strict, "sensor_map_path", return_value=self.mapping),
              patch.object(strict, "_stn_inputs", side_effect=RuntimeError("inputs accepted")) as build):
            with self.assertRaisesRegex(RuntimeError, "inputs accepted"):
                strict.main()
            build.assert_called_once()
            build.reset_mock()
            other = self.root / "other-table"
            other.write_text("different")
            self.prepared["state_table"] = str(other)
            with self.assertRaisesRegex(ValueError, "source or state definition"):
                strict.main()
            build.assert_not_called()

    def test_strict_checkpoint_must_match_durable_response(self):
        directory = self.root / "strict"
        directory.mkdir()
        parsed = directory / "parsed.json"
        normalized = directory / "normalized.json"
        parsed.write_text("[]")
        normalized.write_text("[]")
        entry = {"parsed_output_path": str(parsed), "normalized_output_path": str(normalized)}
        contract = {"payload": {"context": {"allowed_state_ids": ["状態1"]}}}
        with patch("src.behavior_pattern_mining.llm.formal_generation.prepare_call",
                   return_value={"processed_response": "[]"}):
            strict._verify_formal_band(directory, 1, "Morning", "prompt", self.config, self.release, contract, entry)
            normalized.write_text('[{"bad": true}]')
            with self.assertRaisesRegex(ValueError, "differs from saved response"):
                strict._verify_formal_band(directory, 1, "Morning", "prompt", self.config, self.release, contract, entry)

    def test_strict_recovery_preserves_conflicting_raw_checkpoint(self):
        directory = self.root / "strict"
        raw = directory / "raw_api" / "run_1_Morning_attempt_1.txt"
        raw.parent.mkdir(parents=True)
        raw.write_text("different")
        with (patch.object(strict, "_method_contract", return_value={}),
              patch.object(strict, "build_strict_prompt", return_value="prompt"),
              patch("src.behavior_pattern_mining.llm.provenance.ensure_generation_contract"),
              patch("src.behavior_pattern_mining.llm.provenance.recorded_call", return_value=("[]", "mock", {}, 0.0)),
              patch("src.behavior_pattern_mining.llm.provenance.original_response", return_value="[]")):
            with self.assertRaisesRegex(ValueError, "raw checkpoint differs"):
                strict._generate_method(method="proposed", inputs={"Morning": "data"}, prompt_template="prompt",
                                        state_table_text="table", method_dir=directory, provenance={},
                                        llm_config=self.config, run_id=1)
        self.assertEqual(raw.read_text(), "different")


if __name__ == "__main__":
    unittest.main()

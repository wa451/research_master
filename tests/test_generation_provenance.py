import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.behavior_pattern_mining.llm.provenance import (
    generation_contract,
    ensure_generation_contract,
    recorded_call,
)
from src.behavior_pattern_mining.llm.client import parse_pattern_records_with_audit


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "strict_integrity", ROOT / "scripts/run_evaluation6_strict_ablation.py"
)
strict = importlib.util.module_from_spec(spec)
spec.loader.exec_module(strict)


class GenerationProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.config = SimpleNamespace(
            provider="bedrock",
            model_name="test",
            temperature=0.2,
            region_name="region",
            max_tokens=100,
            api_key="must-not-be-stored",
        )

    def test_contract_detects_changed_inputs_settings_and_unknown_legacy_without_writes(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contract = generation_contract(self.config, {"Morning": "original"})
            ensure_generation_contract(root, contract)
            output = root / "1.json"
            output.write_text("[]")
            before = {path.name: path.read_bytes() for path in root.iterdir()}
            ensure_generation_contract(root, contract, [output])
            for changed in [
                generation_contract(self.config, {"Morning": "changed"}),
                generation_contract(
                    SimpleNamespace(model_name="other"), {"Morning": "original"}
                ),
            ]:
                with self.assertRaises(ValueError):
                    ensure_generation_contract(root, changed, [output])
            self.assertEqual(
                {path.name: path.read_bytes() for path in root.iterdir()}, before
            )
            self.assertNotIn("must-not-be-stored", json.dumps(contract))
            (root / "generation_contract.json").unlink()
            with self.assertRaises(ValueError):
                ensure_generation_contract(root, contract, [output])
            self.assertFalse((root / "generation_contract.json").exists())

    def test_formal_contract_without_state_ids_is_rejected_before_call(self):
        release = {"sha256": "fixture", "payload": {"protocol": {"protocol_id": "fixture",
                   "time_bands": ["Morning"], "completion": {"application_attempt_limit": 2}}}}
        with tempfile.TemporaryDirectory() as directory, \
             patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release):
            root = Path(directory) / "fixture"
            contract = generation_contract(self.config, {"Morning": "prompt"})
            ensure_generation_contract(root, contract)
            call = Mock(return_value=("[]", "mock", {}, 0.1))
            with self.assertRaisesRegex(ValueError, "lacks its state table IDs"):
                recorded_call(self.config, "prompt", root, "run1_Morning_attempt1", call)
            call.assert_not_called()

    def test_proposed_entry_reuses_same_input_and_rejects_changed_stn_before_any_write(self):
        from src.behavior_pattern_mining.llm import pattern_extractor as extractor
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            inputs.mkdir()
            graph = inputs / "state_transition_Morning.json"
            graph.write_text('{"nodes":[],"edges":[]}')
            output = root / "results"
            args = dict(input_modes_dir=inputs, output_dir=output, days=14, n_states=2, hamming_threshold=0)
            config = SimpleNamespace(provider="bedrock", model_name="us.openai.gpt-5.6-sol",
                                     region_name="us-east-2", max_tokens=100, temperature=None)
            response = json.dumps([{"pattern_name": "meal", "sequence": ["A", "B"],
                                    "adl_sequence": ["Meal"], "rationale": "observed"}])
            with patch.object(extractor, "load_dotenv"), \
                 patch.object(extractor, "resolve_llm_runtime_config", return_value=config), \
                 patch.object(extractor, "call_llm", return_value=(response, "mock", {}, 0.1)) as api:
                extractor.main(**args)
                extractor.main(**args)
                self.assertEqual(api.call_count, 1)
                before = {path.relative_to(output): path.read_bytes() for path in output.rglob("*") if path.is_file()}
                graph.write_text('{"nodes":[{"state_id":"new"}],"edges":[]}')
                with self.assertRaises(ValueError):
                    extractor.main(**args)
                self.assertEqual(api.call_count, 1)
                self.assertEqual(before, {path.relative_to(output): path.read_bytes() for path in output.rglob("*") if path.is_file()})

    def test_expected_model_mismatch_stops_before_api_or_output_creation(self):
        from src.behavior_pattern_mining.llm import pattern_extractor as extractor
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/"new-output"
            config=SimpleNamespace(provider="bedrock",model_name="us.openai.gpt-5.6-sol")
            with patch.object(extractor,"load_dotenv"), patch.object(extractor,"resolve_llm_runtime_config",return_value=config), patch.object(extractor,"call_llm") as api:
                with self.assertRaisesRegex(ValueError,"does not match expected model"):
                    extractor.main(output_dir=output,expected_model_id="us.anthropic.claude-fable-5")
                api.assert_not_called()
            self.assertFalse(output.exists())

    def test_proposed_preserves_conflicting_interpretations_in_sidecar(self):
        from src.behavior_pattern_mining.llm import pattern_extractor as extractor
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "state_transition_Morning.json").write_text('{"nodes":[{"state_id":"状態1"},{"state_id":"状態2"}],"edges":[]}')
            out = root / "out"
            config = SimpleNamespace(provider="bedrock", model_name="us.openai.gpt-5.6-sol",
                                     region_name="us-east-2", max_tokens=100, temperature=None)
            records = [{"パターン名": label, "ADL系列ラベル": [label], "解釈の根拠": label,
                        "遷移のパターン": ["状態1", "状態2"]} for label in ("Meal", "Work")]
            with patch.object(extractor, "load_dotenv"), \
                 patch.object(extractor, "resolve_llm_runtime_config", return_value=config), \
                 patch.object(extractor, "call_llm", return_value=(json.dumps(records, ensure_ascii=False), "mock", {}, 0.1)):
                extractor.main(input_modes_dir=inputs, output_dir=out, days=14, n_states=2, hamming_threshold=0)
            saved = json.loads((out / "all_interpretations_run1.json").read_text())
            self.assertEqual([row["record"]["ADL系列ラベル"] for row in saved], [["Meal"], ["Work"]])
            self.assertTrue(all(row["time_band"] == "Morning" and row["run"] == 1 for row in saved))
            self.assertTrue(all(row["pipeline"] == "standard" for row in saved))

    def test_formal_proposed_request_matches_contract_and_state_table(self):
        from src.behavior_pattern_mining.llm import pattern_extractor as extractor
        bands = ("Morning", "Daytime", "Night", "Midnight")
        release = {"sha256": "fixture", "payload": {"protocol": {"protocol_id": "fixture",
                   "time_bands": list(bands), "run_ids": [1], "completion": {"application_attempt_limit": 2}}}}
        config = SimpleNamespace(provider="bedrock", model_name="us.openai.gpt-5.6-sol",
                                 region_name="us-east-2", max_tokens=100, temperature=None)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "states.txt").write_text("状態\tA\n状態1\t0\n状態2\t1\nその他\t-\n")
            for band in bands:
                (inputs / f"state_transition_{band}.json").write_text('{"nodes":[{"state_id":"状態1"},{"state_id":"状態2"}],"edges":[]}')
            out = root / "fixture" / "proposed"
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                 patch.object(extractor, "load_dotenv"), \
                 patch.object(extractor, "resolve_llm_runtime_config", return_value=config), \
                 patch.object(extractor, "call_llm", return_value=("```json\n[]\n```", "mock", {}, 0.1)) as call:
                extractor.main(input_modes_dir=inputs, output_dir=out, days=14, n_states=2,
                               hamming_threshold=0, dataset_name="fixture")
            self.assertEqual(call.call_count, 4)
            contract = json.loads((out / "generation_contract.json").read_text())
            self.assertEqual(set(contract["payload"]["context"]["allowed_state_ids"]), {"状態1", "状態2", "その他"})
            for band in bands:
                name = f"state_transition_{band}.json"
                request = json.loads((out / "requests" / f"run1_state_transition_{band}_attempt1.json").read_text())
                self.assertEqual(request["payload"]["messages"][0]["content"], contract["payload"]["requests"][name])
                raw = out / "llm_mode_records_run1" / f"state_transition_{band}_raw.txt"
                self.assertEqual(raw.read_text(), "```json\n[]\n```")

    def test_formal_proposed_failure_continues_and_remains_incomplete_for_both_models(self):
        from src.behavior_pattern_mining.llm import pattern_extractor as extractor
        bands = ("Morning", "Daytime", "Night", "Midnight")
        release = {"sha256": "fixture", "payload": {"protocol": {"protocol_id": "fixture",
                   "time_bands": list(bands), "run_ids": [1], "completion": {"application_attempt_limit": 2}}}}
        for model in ("us.openai.gpt-5.6-sol", "us.anthropic.claude-fable-5"):
            with self.subTest(model=model), tempfile.TemporaryDirectory() as directory:
                root = Path(directory); inputs = root / "inputs"; inputs.mkdir()
                (inputs / "states.txt").write_text("状態\tA\n状態1\t0\n状態2\t1\n")
                for band in bands:
                    (inputs / f"state_transition_{band}.json").write_text('{"nodes":[{"state_id":"状態1"},{"state_id":"状態2"}],"edges":[]}')
                output = root / "fixture" / "proposed"
                config = SimpleNamespace(provider="bedrock", model_name=model, region_name="us-east-2", max_tokens=100, temperature=None)
                with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                     patch.object(extractor, "load_dotenv"), patch.object(extractor, "resolve_llm_runtime_config", return_value=config), \
                     patch.object(extractor, "call_llm", side_effect=[("broken", "mock", {}, 0.1)] + [("[]", "mock", {}, 0.1)] * 3) as call:
                    args = dict(input_modes_dir=inputs, output_dir=output, days=14, n_states=2, hamming_threshold=0, dataset_name="fixture")
                    for _ in range(2):
                        with self.assertRaisesRegex(RuntimeError, "processed but some failed"):
                            extractor.main(**args)
                    self.assertEqual(call.call_count, 4)
                status = json.loads((output / "generation_status.json").read_text())
                self.assertTrue(status["processing_complete"])
                self.assertFalse(status["generation_complete"])
                self.assertEqual(status["failures"][0]["time_band"], "Morning")
                self.assertFalse((output / "llm_sequences_modes_2_0_14days_1.json").exists())
                from src.behavior_pattern_mining.llm.formal_generation import completion_rows
                with self.assertRaises(FileNotFoundError):
                    completion_rows(output, "proposed", [1], list(bands), release)

    def test_formal_proposed_recovers_interrupted_checkpoint_without_resending(self):
        from src.behavior_pattern_mining.llm import pattern_extractor as extractor
        bands = ("Morning", "Daytime", "Night", "Midnight")
        release = {"sha256": "fixture", "payload": {"protocol": {"protocol_id": "fixture",
                   "time_bands": list(bands), "run_ids": [1], "completion": {"application_attempt_limit": 2}}}}
        config = SimpleNamespace(provider="bedrock", model_name="us.openai.gpt-5.6-sol",
                                 region_name="us-east-2", max_tokens=100, temperature=None)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "states.txt").write_text("状態\tA\n状態1\t0\n状態2\t1\n")
            for band in bands:
                (inputs / f"state_transition_{band}.json").write_text('{"nodes":[{"state_id":"状態1"},{"state_id":"状態2"}],"edges":[]}')
            output = root / "fixture" / "proposed"
            args = dict(input_modes_dir=inputs, output_dir=output, days=14, n_states=2,
                        hamming_threshold=0, dataset_name="fixture")

            def interrupt(**kwargs):
                paths = extractor.mode_checkpoint_paths(kwargs["output_dir"], kwargs["run_idx"], kwargs["mode_path"])
                paths["records"].parent.mkdir(parents=True, exist_ok=True)
                paths["records"].write_text("[]")
                raise RuntimeError("interrupted checkpoint")

            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                 patch.object(extractor, "load_dotenv"), \
                 patch.object(extractor, "resolve_llm_runtime_config", return_value=config), \
                 patch.object(extractor, "call_llm", return_value=("[]", "mock", {}, 0.1)) as call:
                with patch.object(extractor, "save_successful_mode_checkpoint", side_effect=interrupt):
                    with self.assertRaisesRegex(RuntimeError, "interrupted checkpoint"):
                        extractor.main(**args)
                extractor.main(**args)
                self.assertEqual(call.call_count, 4)
                paths = extractor.mode_checkpoint_paths(output, 1, inputs / "state_transition_Morning.json")
                paths["records"].write_text('[{"ADL系列ラベル": ["Meal"]}]')
                with self.assertRaisesRegex(ValueError, "checkpoint records differ"):
                    extractor.main(**args)
                self.assertEqual(call.call_count, 4)
                paths["records"].write_text("[]")
                response_path = output / "requests/run1_state_transition_Morning_attempt1_response.json"
                saved_response = response_path.read_bytes()
                response_path.unlink()
                with self.assertRaisesRegex(RuntimeError, "unique durable provider response"):
                    extractor.main(**args)
                self.assertEqual(call.call_count, 4)
                response_path.write_bytes(saved_response)
            paths = extractor.mode_checkpoint_paths(output, 1, inputs / "state_transition_Morning.json")
            self.assertEqual(paths["raw"].read_text(), "[]")
            self.assertEqual(json.loads(paths["metrics"].read_text())["status"], "success")
            from src.behavior_pattern_mining.llm.formal_generation import completion_rows
            self.assertEqual(len(completion_rows(output, "proposed", [1], list(bands), release)), 4)

    def test_estimate_does_not_write_and_tampered_contract_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "new"
            contract = generation_contract(self.config, {"Night": "prompt"})
            ensure_generation_contract(root, contract, read_only=True)
            self.assertFalse(root.exists())
            ensure_generation_contract(root, contract)
            contract["payload"]["requests"]["Night"] = "tampered"
            (root / "generation_contract.json").write_text(json.dumps(contract))
            with self.assertRaises(ValueError):
                ensure_generation_contract(root, contract)

    def test_per_attempt_request_response_usage_and_transport_failure_are_preserved(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            response = ("[]", "mock", {"total_tokens": 3}, 0.1)
            self.assertEqual(
                recorded_call(
                    self.config,
                    "first",
                    directory,
                    "attempt1",
                    Mock(return_value=response),
                ),
                response,
            )
            recorded_call(
                self.config, "first", directory, "attempt1", Mock(return_value=response)
            )
            with self.assertRaises(RuntimeError):
                recorded_call(
                    self.config,
                    "retry",
                    directory,
                    "attempt2",
                    Mock(side_effect=RuntimeError("timeout")),
                )
            requests = Path(directory) / "requests"
            self.assertEqual(len(list(requests.glob("*response*.json"))), 3)
            self.assertEqual(
                json.loads((requests / "attempt1_response.json").read_text())["usage"],
                {"total_tokens": 3},
            )
            self.assertIsNone(
                json.loads((requests / "attempt2_response.json").read_text())["usage"]
            )

    def test_strict_empty_prediction_is_complete_and_reused_but_changed_stn_fails_before_api(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            args = dict(
                method="proposed",
                inputs={"Morning": "network"},
                prompt_template="{STATE_TABLE} {TIME_BAND} {REPRESENTATION_DESCRIPTION} {REPRESENTATION_DATA}",
                state_table_text="states",
                method_dir=Path(directory),
                provenance={"source": "fixed"},
                llm_config=self.config,
                run_id=1,
            )
            with patch.object(
                strict, "call_llm", return_value=("[]", "mock", {}, 0.1)
            ) as api:
                strict._generate_method(**args)
                metadata = Path(directory) / "run_1_metadata.json"
                original = metadata.read_bytes()
                self.assertEqual(json.loads(original)["status"], "complete")
                strict._generate_method(**args)
                self.assertEqual(api.call_count, 1)
                args["inputs"] = {"Morning": "different network"}
                with self.assertRaises(ValueError):
                    strict._generate_method(**args)
                self.assertEqual(api.call_count, 1)
                self.assertEqual(metadata.read_bytes(), original)

    def test_strict_sidecar_preserves_all_interpretations_and_exact_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            records = [{"time_band": "Morning", "pattern_name": label, "adl_sequence": [label],
                        "rationale": label, "state_sequence": ["状態1", "状態2"]}
                       for label in ("Meal", "Work", "Work")]
            args = dict(method="proposed", inputs={"Morning": "network"},
                        prompt_template="{REPRESENTATION_DATA}", state_table_text="states",
                        method_dir=Path(directory), provenance={}, llm_config=self.config, run_id=1)
            with patch.object(strict, "call_llm", return_value=(json.dumps(records), "mock", {}, 0.1)):
                strict._generate_method(**args)
            saved = json.loads((Path(directory) / "all_interpretations_run1.json").read_text())
            self.assertEqual([row["record"]["ADL系列ラベル"] for row in saved], [["Meal"], ["Work"], ["Work"]])
            self.assertTrue(all(row["pipeline"] == "strict" for row in saved))
            self.assertEqual(len(json.loads((Path(directory) / "run_1.json").read_text())), 1)

    def test_formal_strict_generation_uses_contract_prompts_for_both_methods(self):
        bands = ("Morning", "Daytime", "Night", "Midnight")
        release = {"sha256": "fixture", "payload": {"protocol": {"protocol_id": "fixture",
                   "time_bands": list(bands), "run_ids": [1], "completion": {"application_attempt_limit": 2}}}}
        with tempfile.TemporaryDirectory() as directory:
            for method in ("proposed", "llm_only"):
                from src.behavior_pattern_mining.llm.direct_log_extractor import compact_segmented_lines
                inputs = {band: ("\n".join(compact_segmented_lines(
                    [f"--- 連続区間開始 2020-01-01 {band} 2020-01-01 06:00:00 ---",
                     "2020-01-01 06:00:00\t状態1\t継続状態（carry-in）"], band))
                    if method == "llm_only" else "network") for band in bands}
                output = Path(directory) / "fixture" / method
                with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                     patch.object(strict, "call_llm", return_value=("```json\n[]\n```", "mock", {}, 0.1)) as call:
                    strict._generate_method(method=method, inputs=inputs,
                        prompt_template="{STATE_TABLE} {TIME_BAND} {REPRESENTATION_DESCRIPTION} {REPRESENTATION_DATA}",
                        state_table_text="状態\tA\n状態1\t0\n状態2\t1", method_dir=output,
                        provenance={}, llm_config=self.config, run_id=1)
                self.assertEqual(call.call_count, 4)
                contract = json.loads((output / "generation_contract.json").read_text())
                for band in bands:
                    request = json.loads((output / "requests" / f"run1_{band}_attempt1.json").read_text())
                    self.assertEqual(request["payload"]["messages"][0]["content"], contract["payload"]["requests"][band])
                    if method == "llm_only":
                        self.assertIn("06:00:00,1,C", request["payload"]["messages"][0]["content"])
                        self.assertIn("数字nは状態n", request["payload"]["messages"][0]["content"])
                    self.assertEqual((output / "raw_api" / f"run_1_{band}_attempt_1.txt").read_text(), "```json\n[]\n```")
                self.assertEqual(json.loads((output / "run_1.json").read_text()), [])

    def test_formal_strict_unknown_delivery_stops_before_next_band(self):
        bands = ("Morning", "Daytime", "Night", "Midnight")
        release = {"sha256": "fixture", "payload": {"protocol": {"protocol_id": "fixture",
                   "time_bands": list(bands), "run_ids": [1], "completion": {"application_attempt_limit": 2}}}}
        with tempfile.TemporaryDirectory() as directory, \
             patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
             patch.object(strict, "call_llm", side_effect=RuntimeError("unknown delivery")) as call:
            output = Path(directory) / "fixture" / "strict"
            with self.assertRaisesRegex(RuntimeError, "unknown delivery"):
                strict._generate_method(method="proposed", inputs={band: "input" for band in bands},
                    prompt_template="{STATE_TABLE} {TIME_BAND} {REPRESENTATION_DATA}",
                    state_table_text="状態\tA\n状態1\t0\n状態2\t1", method_dir=output,
                    provenance={}, llm_config=self.config, run_id=1)
            self.assertEqual(call.call_count, 1)
            self.assertTrue((output / "requests/run1_Morning.pending").exists())
            self.assertFalse((output / "run_1.json").exists())

    def test_formal_strict_failure_continues_for_both_methods_and_models(self):
        bands = ("Morning", "Daytime", "Night", "Midnight")
        release = {"sha256": "fixture", "payload": {"protocol": {"protocol_id": "fixture", "time_bands": list(bands),
                    "run_ids": [1], "completion": {"application_attempt_limit": 2}}}}
        for model in ("us.openai.gpt-5.6-sol", "us.anthropic.claude-fable-5"):
            for method in ("proposed", "llm_only"):
                with self.subTest(model=model, method=method), tempfile.TemporaryDirectory() as directory:
                    config = SimpleNamespace(provider="bedrock", model_name=model, region_name="us-east-2", max_tokens=100, temperature=None)
                    output = Path(directory) / "fixture" / method
                    with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                         patch.object(strict, "call_llm", side_effect=[("broken", "mock", {}, 0.1)] + [("[]", "mock", {}, 0.1)] * 3) as call:
                        args = dict(method=method, inputs={band: "input" for band in bands},
                            prompt_template="{STATE_TABLE} {TIME_BAND} {REPRESENTATION_DATA}",
                            state_table_text="状態\tA\n状態1\t0\n状態2\t1", method_dir=output,
                            provenance={"n_states": 2, "hamming_threshold": 0, "generation_days": 14}, llm_config=config, run_id=1)
                        strict._generate_method(**args)
                        strict._generate_method(**args)
                        self.assertEqual(call.call_count, 4)
                    status = json.loads((output / "generation_status.json").read_text())
                    self.assertTrue(status["processing_complete"])
                    self.assertFalse(status["generation_complete"])
                    self.assertEqual(status["failures"][0]["time_band"], "Morning")
                    index = json.loads((output / "generation_failures.json").read_text())
                    self.assertEqual(index["failures"][0]["condition"], {"K": 2, "h": 0, "days": 14})
                    self.assertFalse((output / "run_1.json").exists())
                    from src.behavior_pattern_mining.llm.formal_generation import completion_rows
                    with self.assertRaises(ValueError):
                        completion_rows(output, "strict", [1], list(bands), release)

    def test_strict_does_not_accept_silently_filtered_partial_response(self):
        records, audit = parse_pattern_records_with_audit(
            json.dumps(
                [{"sequence": ["A", "B"], "adl_sequence": ["Meal"],
                  "pattern_name": "valid", "rationale": "observed"}, {"sequence": []}]
            )
        )
        self.assertEqual((len(records), audit["rejected_record_count"]), (1, 1))
        with tempfile.TemporaryDirectory() as directory:
            args = dict(
                method="proposed",
                inputs={"Morning": "data"},
                prompt_template="{REPRESENTATION_DATA}",
                state_table_text="states",
                method_dir=Path(directory),
                provenance={},
                llm_config=self.config,
                run_id=1,
            )
            with (
                patch.object(strict, "LLM_MAX_RETRIES_PER_RUN", 1),
                patch.object(
                    strict,
                    "call_llm",
                    return_value=('[{"sequence":["A","B"]}]', "mock", {}, 0.1),
                ) as api,
            ):
                strict._generate_method(**args)
                strict._generate_method(**args)
                self.assertEqual(api.call_count, 1)
            self.assertFalse((Path(directory) / "run_1.json").exists())

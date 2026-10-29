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

from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts import run_evaluation7_generation_batch as batch


class GenerationGridTests(unittest.TestCase):
    def setUp(self):
        self.release = {"sha256": "release", "payload": {"protocol": {
            "models": ["sol"], "aruba": {"n_states": [10, 15], "hamming_thresholds": [0],
            "selection_model": "sol"}, "run_ids": [1]}}}
        self.config = SimpleNamespace(model_name="sol")

    def run_batch(self):
        return batch.run_grid(self.release, self.config, Path("inputs"), Path("results"))

    def test_success_executes_both_conditions(self):
        with patch.object(batch.pattern_extractor, "main") as invoke:
            status = self.run_batch()
        self.assertEqual(invoke.call_count, 2)
        self.assertTrue(status["generation_complete"])

    def test_opus_priority_and_remaining_grid_do_not_repeat_a_condition(self):
        protocol = self.release["payload"]["protocol"]
        protocol["models"] = [batch.OPUS_MODEL]
        protocol["aruba"] = {"n_states": [10, 15, 20, 25, 30, 35, 40],
                             "hamming_thresholds": [0, 1, 2, 3]}
        protocol["run_ids"] = list(range(1, 6))
        self.config.model_name = batch.OPUS_MODEL
        with patch.object(batch.pattern_extractor, "main") as invoke:
            primary = batch.run_grid(self.release, self.config, Path("inputs"), Path("results"), priority_only=True)
            self.assertEqual(primary["conditions"], [{"K": 15, "h": 0, "generation_complete": True}])
            self.assertEqual(invoke.call_count, 1)
            self.assertEqual(invoke.call_args.kwargs["days"], 14)
            self.assertEqual(invoke.call_args.kwargs["run_ids"], [1, 2, 3, 4, 5])
            invoke.reset_mock()
            resumed = batch.run_grid(self.release, self.config, Path("inputs"), Path("results"),
                                     verified_completed={(15, 0)})
            self.assertEqual(invoke.call_count, 27)
            self.assertNotIn((15, 0), [(call.kwargs["n_states"], call.kwargs["hamming_threshold"])
                                       for call in invoke.call_args_list])
            self.assertTrue(resumed["generation_complete"])
            self.assertEqual(len(resumed["conditions"]), 28)

    def test_priority_rejects_sol(self):
        with patch.object(batch.pattern_extractor, "main") as invoke:
            with self.assertRaisesRegex(ValueError, "Opus"):
                batch.run_grid(self.release, self.config, Path("inputs"), Path("results"), priority_only=True)
            invoke.assert_not_called()

    def test_confirmed_failure_continues_to_independent_condition(self):
        failure = {"run": 1, "time_band": "Morning", "status": "failed"}
        with patch.object(batch.pattern_extractor, "main", side_effect=[
                batch.pattern_extractor.GenerationIncomplete("rejected"), None]) as invoke, \
             patch.object(batch, "verify_processed_failure", return_value=[failure]):
            status = self.run_batch()
        self.assertEqual(invoke.call_count, 2)
        self.assertTrue(status["processing_complete"])
        self.assertFalse(status["generation_complete"])

    def test_unknown_exception_stops(self):
        with patch.object(batch.pattern_extractor, "main", side_effect=RuntimeError("pending")) as invoke:
            with self.assertRaisesRegex(RuntimeError, "pending"):
                self.run_batch()
        self.assertEqual(invoke.call_count, 1)

    def test_batch_status_records_partial_progress_and_rejects_stale_release(self):
        with tempfile.TemporaryDirectory() as temporary:
            status_path = Path(temporary) / "status.json"
            with patch.object(batch.pattern_extractor, "main", side_effect=[None, RuntimeError("pending")]):
                with self.assertRaisesRegex(RuntimeError, "pending"):
                    batch.run_grid(self.release, self.config, Path("inputs"), Path("results"), status_path)
            status = json.loads(status_path.read_text())
            self.assertFalse(status["processing_complete"])
            self.assertFalse(status["generation_complete"])
            self.assertEqual(len(status["conditions"]), 1)
            status["release"] = "old"
            status_path.write_text(json.dumps(status))
            with patch.object(batch.pattern_extractor, "main") as invoke:
                with self.assertRaisesRegex(ValueError, "different release"):
                    batch.run_grid(self.release, self.config, Path("inputs"), Path("results"), status_path)
                invoke.assert_not_called()

    def test_unverified_failure_stops(self):
        with patch.object(batch.pattern_extractor, "main", side_effect=batch.pattern_extractor.GenerationIncomplete("rejected")) as invoke, \
             patch.object(batch, "verify_processed_failure", side_effect=ValueError("stale status")):
            with self.assertRaisesRegex(ValueError, "stale status"):
                self.run_batch()
        self.assertEqual(invoke.call_count, 1)

    def test_real_saved_failures_are_checked_and_stale_status_is_rejected(self):
        bands = ["Morning", "Daytime", "Night", "Midnight"]
        release = {"sha256": "fixture", "payload": {"protocol": {
            "protocol_id": "fixture", "time_bands": bands, "run_ids": [1],
            "completion": {"application_attempt_limit": 2}}}}
        config = SimpleNamespace(provider="bedrock", model_name="us.openai.gpt-5.6-sol", temperature=None,
                                 region_name="us-east-2", max_tokens=100)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "states.txt").write_text("状態\tA\n状態1\t0\n状態2\t1\n")
            for band in bands:
                (inputs / f"state_transition_{band}.json").write_text(
                    '{"nodes":[{"state_id":"状態1"},{"state_id":"状態2"}],"edges":[]}')
            target = root / "fixture" / "results"
            with patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release), \
                 patch.object(batch.pattern_extractor, "load_dotenv"), \
                 patch.object(batch.pattern_extractor, "resolve_llm_runtime_config", return_value=config), \
                 patch.object(batch.pattern_extractor, "call_llm", side_effect=[("broken", "mock", {}, 0.1)] + [("[]", "mock", {}, 0.1)] * 3) as call:
                with self.assertRaises(batch.pattern_extractor.GenerationIncomplete):
                    batch.pattern_extractor.main(input_modes_dir=inputs, output_dir=target, days=14,
                        n_states=2, hamming_threshold=0, dataset_name="fixture")
                self.assertEqual(call.call_count, 4)
                failures = batch.verify_processed_failure(target, release, config, 2, 0)
                self.assertEqual(failures[0]["time_band"], "Morning")
                status_path = target / "generation_status.json"
                status = json.loads(status_path.read_text())
                status["condition"]["K"] = 10
                status_path.write_text(json.dumps(status))
                with self.assertRaisesRegex(ValueError, "generation status"):
                    batch.verify_processed_failure(target, release, config, 2, 0)
                self.assertEqual(call.call_count, 4)

    def test_formal_merged_output_is_checked_before_reuse(self):
        bands = ["Morning", "Daytime", "Night", "Midnight"]
        release = {"sha256": "fixture", "payload": {"protocol": {
            "protocol_id": "fixture", "time_bands": bands, "run_ids": [1],
            "completion": {"application_attempt_limit": 2}}}}
        config = SimpleNamespace(provider="bedrock", model_name="us.openai.gpt-5.6-sol", temperature=None,
                                 region_name="us-east-2", max_tokens=100)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "states.txt").write_text("状態\tA\n状態1\t0\n状態2\t1\n")
            for band in bands:
                (inputs / f"state_transition_{band}.json").write_text(
                    '{"nodes":[{"state_id":"状態1"},{"state_id":"状態2"}],"edges":[]}')
            target = root / "fixture" / "results"
            with (patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release),
                  patch.object(batch.pattern_extractor, "load_dotenv"),
                  patch.object(batch.pattern_extractor, "resolve_llm_runtime_config", return_value=config),
                  patch.object(batch.pattern_extractor, "call_llm", return_value=("[]", "mock", {}, 0.1)) as call):
                batch.pattern_extractor.main(input_modes_dir=inputs, output_dir=target, days=14,
                                             n_states=2, hamming_threshold=0, dataset_name="fixture")
                output = target / "llm_sequences_modes_2_0_14days_1.json"
                output.write_text('[{"bad": true}]')
                with self.assertRaisesRegex(ValueError, "merged output differs"):
                    batch.pattern_extractor.main(input_modes_dir=inputs, output_dir=target, days=14,
                                                 n_states=2, hamming_threshold=0, dataset_name="fixture")
                self.assertEqual(call.call_count, 4)


if __name__ == "__main__":
    unittest.main()

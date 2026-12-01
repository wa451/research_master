"""Regression coverage for the Web generation-only dispatcher and safety controls."""
from collections import Counter
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.evaluation7_formal import child_command, child_environment, launch_from_web, running
from app.aruba_14_direct_generation import saved_full_proposals
from scripts import run_evaluation7_generation_batch as batch
from src.behavior_pattern_mining.evaluation.evaluation7_formal import (
    MODEL, OPUS_MODEL, condition_name, data_root, exclusive_lock,
)
from src.behavior_pattern_mining.evaluation.evaluation7_monitor import Rates, expected_cost, ledger_progress


class FormalWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "fixture"
        self.root.mkdir()
        self.release = {"sha256": "fixture", "payload": {"protocol": {
            "protocol_id": "fixture-protocol", "models": [MODEL], "aruba": {
                "n_states": [10, 15, 20, 25], "hamming_thresholds": [0], "selection_model": MODEL,
            }, "run_ids": [1], "time_bands": ["Morning"],
        }}}
        self.config = SimpleNamespace(model_name=MODEL)
        self.status = self.root / "status.json"
        (self.root / "freeze_manifest.json").write_text(json.dumps(self.release))
        for name in ("connect", "connect_ex", "sendto"):
            network_block = patch.object(socket.socket, name, side_effect=AssertionError("offline"))
            network_block.start()
            self.addCleanup(network_block.stop)

    def run_batch(self, **kwargs):
        return batch.run_grid(self.release, self.config, self.root / "inputs", self.root / "results", self.status,
                              **kwargs)

    def test_formal_worker_command_and_offline_default(self):
        command = child_command(self.root)
        self.assertIn(str(self.root / "source/scripts/run_evaluation7_generation_batch.py"), command)
        with patch.dict(os.environ, {"BPM_ALLOW_EXTERNAL_API": "1", "BPM_GENERATION_RELEASE": "wrong",
                                     "BEDROCK_MODEL_ID": "wrong", "PYTHONPATH": "/other"}):
            preview = child_environment(self.root)
            self.assertEqual(preview["BPM_ALLOW_EXTERNAL_API"], "0")
            self.assertNotIn("BPM_GENERATION_RELEASE", preview)
            self.assertNotIn("PYTHONPATH", preview)
            actual = child_environment(self.root, send=True)
            self.assertEqual(actual["BEDROCK_MODEL_ID"], MODEL)
            self.assertEqual(actual["BPM_GENERATION_RELEASE"], str(self.root / "freeze_manifest.json"))

    def test_opus_model_is_passed_to_its_isolated_worker(self):
        release = dict(self.release)
        release["payload"] = dict(self.release["payload"])
        release["payload"]["protocol"] = dict(self.release["payload"]["protocol"])
        release["payload"]["protocol"]["models"] = [OPUS_MODEL]
        (self.root / "freeze_manifest.json").write_text(json.dumps(release))
        environment = child_environment(self.root, send=True)
        self.assertEqual(environment["BEDROCK_MODEL_ID"], OPUS_MODEL)
        self.assertEqual(environment["BPM_ALLOW_EXTERNAL_API"], "1")
        self.assertIn("--priority-condition", child_command(self.root, priority=True))
        self.assertNotIn("--priority-condition", child_command(self.root))

    def test_full_discovers_priority_condition_without_all_grid_completion(self):
        repo = self.root
        directory = repo / "artifacts/evaluation7_opus55/priority"
        output = directory / "evaluation7_opus55_v1/results" / condition_name(15, 0)
        output.mkdir(parents=True)
        (directory / "ready.json").write_text("{}")
        (output / "generation_status.json").write_text(json.dumps({
            "model": OPUS_MODEL, "method": "proposed", "condition": {"K": 15, "h": 0, "days": 14},
            "generation_complete": True, "processing_complete": True, "expected_runs": [1, 2, 3, 4, 5],
            "failures": [],
        }))
        for index in range(1, 6):
            self.assertEqual(saved_full_proposals(repo, OPUS_MODEL, 15, 0), [])
            (output / f"llm_sequences_modes_15_0_14days_{index}.json").write_text("[]")
        self.assertEqual(saved_full_proposals(repo, OPUS_MODEL, 15, 0), [directory])
        self.assertFalse((directory / "batch_status.json").exists())

    def test_offline_launch_never_spawns(self):
        with patch.dict(os.environ, {"BPM_EVALUATION7_OFFLINE": "1"}), patch("subprocess.Popen") as process:
            with self.assertRaisesRegex(RuntimeError, "外部通信"):
                launch_from_web(self.root, "fixture", 1, Rates(), None)
            process.assert_not_called()

    def test_concurrent_tabs_cannot_spawn_two_workers(self):
        (self.root / "ready.json").write_text('{"release":"fixture"}')
        with exclusive_lock(self.root / "run.lock"), patch("subprocess.Popen") as process:
            self.assertTrue(running(self.root))
            with self.assertRaisesRegex(RuntimeError, "すでに"):
                launch_from_web(self.root, "fixture", 2, Rates(), None)
            process.assert_not_called()
        self.assertFalse(running(self.root))

    def test_parallel_release_jobs_are_blocked_at_the_workspace_level(self):
        (self.root / "ready.json").write_text('{"release":"fixture"}')
        with exclusive_lock(self.root.parent / "generation.lock"), patch("subprocess.Popen") as process:
            self.assertTrue(running(self.root, workspace=True))
            with self.assertRaisesRegex(RuntimeError, "すでに"):
                launch_from_web(self.root, "fixture", 2, Rates(), None)
            process.assert_not_called()

    def test_two_workers_enter_separate_condition_directories(self):
        barrier = Barrier(2)
        destinations = []

        def generate(**kwargs):
            batch.formal_send_gate.get()()
            destinations.append(kwargs["output_dir"])
            barrier.wait(timeout=4)

        with patch.object(batch.pattern_extractor, "main", side_effect=generate):
            status = self.run_batch(workers=2)
        self.assertEqual(len(set(destinations)), 4)
        self.assertTrue(status["generation_complete"])

    def test_fatal_worker_stops_other_worker_before_its_next_request(self):
        barrier = Barrier(2)
        deferred_send = Event()
        sent = []

        def generate(**kwargs):
            k = kwargs["n_states"]
            batch.formal_send_gate.get()()
            sent.append(k)
            barrier.wait(timeout=4)
            if k == 10:
                raise RuntimeError("unknown provider delivery")
            self.assertTrue(deferred_send.wait(timeout=4))
            batch.formal_send_gate.get()()
            sent.append(k)

        def save_status(path, record):
            # Wake the second worker only after the coordinator observed the failure.
            if record["active_conditions"] == [[15, 0]]:
                deferred_send.set()
            path.write_text(json.dumps(record))

        with patch.object(batch.pattern_extractor, "main", side_effect=generate), patch.object(
                batch, "write_json", side_effect=save_status):
            with self.assertRaisesRegex(RuntimeError, "unknown provider delivery"):
                self.run_batch(workers=2)
        self.assertCountEqual(sent, [10, 15])
        self.assertEqual(json.loads(self.status.read_text())["state"], "failed")

    def test_cancellation_and_budget_gate_next_send(self):
        for limit in ("cancellation", "budget_check"):
            stop = Event()
            saved = []

            def generate(**kwargs):
                batch.formal_send_gate.get()()
                saved.append(kwargs["n_states"])
                stop.set()
                batch.formal_send_gate.get()()
                self.fail("next send must be blocked")

            with patch.object(batch.pattern_extractor, "main", side_effect=generate):
                status = self.run_batch(**{limit: stop.is_set})
            self.assertEqual(saved, [10])
            self.assertEqual(status["state"], "cancelled" if limit == "cancellation" else "budget")

    def test_ledger_progress_and_billing_uses_saved_usage_including_format_failures(self):
        protocol = self.release["payload"]["protocol"]
        cells = [{"K": k, "h": 0, "run": 1, "time_band": "Morning", "estimated_input_tokens": 1000}
                 for k in protocol["aruba"]["n_states"]]
        plan = {"cells": cells}
        group = "run1_state_transition_Morning"
        for k, body in {
            10: {"status": "response_received", "processed_response": "[ ]",
                 "usage": {"prompt_tokens": 1000, "response_tokens": 100}},
            15: {"status": "response_received", "failure_class": "invalid_json",
                 "usage": {"prompt_tokens": 300_000, "response_tokens": 50}},
        }.items():
            requests = data_root(self.root, self.release) / "results" / condition_name(k, 0) / "requests"
            requests.mkdir(parents=True)
            (requests / f"{group}_attempt1_response.json").write_text(json.dumps(body))
        pending = data_root(self.root, self.release) / "results" / condition_name(20, 0) / "requests"
        pending.mkdir(parents=True)
        (pending / f"{group}.pending").write_text(json.dumps({"request": f"{group}_attempt1"}))
        rates = Rates()
        rows = ledger_progress(self.root, self.release, plan, rates)
        self.assertEqual(Counter(row["状態"] for row in rows), {"空結果": 1, "失敗": 1, "pending": 1, "未実行": 1})
        self.assertAlmostEqual(sum(row["usd"] for row in rows), rates.cost(1000, 100) + rates.cost(300_000, 50))
        self.assertEqual(sum(row["attempts"] for row in rows), 3)
        estimate = expected_cost(plan, rates, 100, 8192)
        self.assertEqual(estimate["input_tokens"], 4000)
        self.assertEqual(estimate["two_attempts_usd"], 2 * estimate["max_output_usd"])


if __name__ == "__main__":
    unittest.main()

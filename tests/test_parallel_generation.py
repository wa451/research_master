import json
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.behavior_pattern_mining.generation_release import digest
from src.behavior_pattern_mining.llm.parallel_generation import prefetch_requests
from src.behavior_pattern_mining.llm.client import BedrockRequestError
from src.behavior_pattern_mining.llm.provenance import request_payload
from src.behavior_pattern_mining.llm.provenance import formal_send_gate


class ParallelGenerationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        bands = ["Morning", "Daytime", "Night", "Midnight"]
        self.release = {"sha256": "fixture", "payload": {"protocol": {
            "run_ids": [1], "time_bands": bands, "completion": {"application_attempt_limit": 2}}}}
        self.config = SimpleNamespace(provider="bedrock", model_name="test", temperature=None,
                                      region_name="us-east-2", max_tokens=100)
        prompts = {band: f"prompt {band}" for band in bands}
        payload = {"formal_release_sha256": "fixture", "requests": prompts,
                   "context": {"allowed_state_ids": ["状態1", "状態2"]}}
        self.contract = {"payload": payload, "sha256": digest(payload)}
        (self.directory / "generation_contract.json").write_text(json.dumps(self.contract))
        self.plan = {"cells": [{"run": 1, "time_band": band,
                                "request_sha256": digest(request_payload(self.config, prompts[band]))}
                               for band in bands]}
        self.release_patch = patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release)
        self.release_patch.start()
        self.addCleanup(self.release_patch.stop)

    def run_prefetch(self, call, workers=3):
        prefetch_requests(self.directory, self.contract, self.plan, self.release, self.config, call,
                          workers=workers, mode_names=False)

    def test_concurrent_requests_are_durable_and_not_resent(self):
        lock = threading.Lock()
        state = {"active": 0, "maximum": 0, "calls": 0}
        def call(config, prompt):
            with lock:
                state["active"] += 1
                state["maximum"] = max(state["maximum"], state["active"])
                state["calls"] += 1
            time.sleep(0.08)
            with lock:
                state["active"] -= 1
            return "[]", "mock", {}, 0.1
        self.run_prefetch(call)
        self.run_prefetch(call)
        self.assertGreaterEqual(state["maximum"], 2)
        self.assertLessEqual(state["maximum"], 3)
        self.assertEqual(state["calls"], 4)
        self.assertEqual(len(list((self.directory / "requests").glob("*_response.json"))), 4)

    def test_four_workers_can_be_in_flight_together(self):
        barrier = threading.Barrier(4, timeout=5)
        def call(config, prompt):
            barrier.wait()
            return "[]", "mock", {}, 0.1
        self.run_prefetch(call, workers=4)
        self.assertEqual(len(list((self.directory / "requests").glob("*_response.json"))), 4)

    def test_unknown_delivery_stops_before_any_new_request(self):
        requests = self.directory / "requests"
        requests.mkdir()
        cell = self.plan["cells"][0]
        (requests / "run1_Morning.pending").write_text(json.dumps({"request": "run1_Morning_attempt1",
            "request_sha256": cell["request_sha256"], "formal_release_sha256": "fixture"}))
        calls = []
        with self.assertRaisesRegex(RuntimeError, "unknown delivery"):
            self.run_prefetch(lambda config, prompt: calls.append(prompt))
        self.assertEqual(calls, [])

    def test_unplanned_pending_stops_before_any_new_request(self):
        requests = self.directory / "requests"
        requests.mkdir()
        (requests / "run9_Morning.pending").write_text("{}")
        calls = []
        with self.assertRaisesRegex(ValueError, "unexpected request"):
            self.run_prefetch(lambda config, prompt: calls.append(prompt))
        self.assertEqual(calls, [])

    def test_invalid_response_does_not_repeat_or_stop_independent_cells(self):
        calls = []
        def call(config, prompt):
            calls.append(prompt)
            return ("invalid" if "Morning" in prompt else "[]"), "mock", {}, 0.1
        self.run_prefetch(call)
        self.run_prefetch(call)
        self.assertEqual(len(calls), 4)

    def test_fatal_failure_stops_new_allocations(self):
        calls = []
        lock = threading.Lock()
        def call(config, prompt):
            with lock:
                calls.append(prompt)
            raise RuntimeError("fatal transport")
        with self.assertRaises(RuntimeError):
            self.run_prefetch(call, workers=2)
        self.assertLessEqual(len(calls), 2)

    def test_throttling_obeys_two_attempt_limit(self):
        calls = []
        lock = threading.Lock()
        def call(config, prompt):
            with lock:
                calls.append(prompt)
            if "Morning" in prompt:
                raise BedrockRequestError("throttled", delivery="service", retryable=True,
                                          code="ThrottlingException", http_status=429)
            return "[]", "mock", {}, 0.1
        with patch("time.sleep", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "attempt budget exhausted"):
                self.run_prefetch(call, workers=2)
        self.assertEqual(calls.count("prompt Morning"), 2)
        self.assertTrue(all(calls.count(f"prompt {band}") <= 1 for band in ("Daytime", "Night", "Midnight")))

    def test_stop_preserves_inflight_responses_and_resume_does_not_resend(self):
        from concurrent.futures import ThreadPoolExecutor
        stop = threading.Event()
        entered = threading.Event()
        release_calls = threading.Event()
        lock = threading.Lock()
        calls = []
        def gate():
            if stop.is_set():
                raise RuntimeError("stop requested")
        def call(config, prompt):
            with lock:
                calls.append(prompt)
                if len(calls) == 2:
                    entered.set()
            release_calls.wait(timeout=5)
            return "[]", "mock", {}, 0.1
        def run():
            token = formal_send_gate.set(gate)
            try:
                self.run_prefetch(call, workers=2)
            finally:
                formal_send_gate.reset(token)
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(run)
            self.assertTrue(entered.wait(timeout=5))
            stop.set()
            release_calls.set()
            with self.assertRaisesRegex(RuntimeError, "stop requested"):
                future.result(timeout=10)
        self.assertEqual(len(list((self.directory / "requests").glob("*_response.json"))), 2)
        stop.clear()
        run()
        self.assertEqual(len(calls), 4)
        self.assertEqual(len(set(calls)), 4)


if __name__ == "__main__":
    unittest.main()

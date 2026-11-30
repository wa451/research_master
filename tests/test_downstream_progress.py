import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.downstream_progress import check_plans, release_running, request_rows
from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
from src.behavior_pattern_mining.generation_release import digest


class DownstreamProgressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.protocol = {"models": ["model"], "run_ids": [1], "time_bands": ["Morning", "Night"],
                         "aruba": {"selection_model": "model"}}
        payload = {"protocol": self.protocol}
        self.release = self.root / digest(payload)
        self.release.mkdir()
        self.record = {"sha256": self.release.name, "payload": payload}
        self.directory = self.release / "results"
        self.directory.mkdir()
        runtime = {"provider": "bedrock", "model_name": "model", "temperature": None,
                   "region_name": "region", "max_tokens": 100}
        prompts = {"Morning": "one", "Night": "two"}
        self.requests = {band: {"runtime": runtime, "messages": [{"role": "user", "content": prompt}]}
                         for band, prompt in prompts.items()}
        contract_payload = {"formal_release_sha256": self.release.name, "runtime": runtime,
                            "context": {}, "requests": prompts}
        contract = {"payload": contract_payload, "sha256": digest(contract_payload)}
        (self.directory / "generation_contract.json").write_text(json.dumps(contract))
        cells = [{"run": 1, "time_band": band, "request_sha256": digest({"runtime": runtime,
                 "messages": [{"role": "user", "content": prompt}]})} for band, prompt in prompts.items()]
        plan = {"release": self.release.name, "contract": contract["sha256"], "cells": cells}
        (self.directory / "generation_plan.json").write_text(json.dumps(plan))
        self.patch = patch("app.downstream_progress.check_release", return_value=self.record)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_plan_requires_complete_grid_and_matching_requests(self):
        methods = [("direct", self.directory, False)]
        plans = check_plans(self.release, methods)
        self.assertEqual(len(request_rows(plans, False)), 2)
        path = self.directory / "generation_plan.json"
        plan = json.loads(path.read_text())
        plan["cells"][0]["request_sha256"] = "wrong"
        path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "要求ハッシュ"):
            check_plans(self.release, methods)
        plan["cells"] = plan["cells"][:1]
        path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "要求一覧"):
            check_plans(self.release, methods)

    def test_progress_uses_saved_responses_and_pending(self):
        plans = check_plans(self.release, [("direct", self.directory, False)])
        requests = self.directory / "requests"
        requests.mkdir()
        for band, payload in self.requests.items():
            (requests / f"run1_{band}_attempt1.json").write_text(json.dumps({"payload": payload, "sha256": digest(payload)}))
        (requests / "run1_Morning_attempt1_response.json").write_text(json.dumps({
            "status": "response_received", "processed_response": "[]", "formal_release_sha256": self.release.name}))
        (requests / "run1_Night.pending").write_text(json.dumps({"request": "run1_Night_attempt1"}))
        rows = request_rows(plans, True)
        self.assertEqual([row["状態"] for row in rows], ["空結果", "処理中・未確定"])
        self.assertEqual([row["状態"] for row in request_rows(plans, False)], ["空結果", "pending"])
        (requests / "run1_Night_attempt1_response.json").write_text(json.dumps({
            "status": "response_received", "failure_class": "invalid_json", "formal_release_sha256": self.release.name}))
        self.assertEqual([row["状態"] for row in request_rows(plans, True)], ["空結果", "失敗"])
        (requests / "run1_Morning_attempt1.json").write_text("{}")
        self.assertEqual(request_rows(plans, True)[0]["状態"], "要確認")

    def test_running_status_tracks_the_actual_lock(self):
        lock = self.release / "generation.lock"
        self.assertFalse(release_running(lock))
        with exclusive_lock(lock):
            self.assertTrue(release_running(lock))
        self.assertFalse(release_running(lock))


if __name__ == "__main__":
    unittest.main()

import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import json

from scripts.run_aruba_154_generation import verify_plan
from scripts.reuse_aruba_154_inputs import reuse
from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import BANDS, NAME
from src.behavior_pattern_mining.generation_release import digest, sha256


class Aruba154PlanTests(unittest.TestCase):
    def test_plan_is_rechecked_and_changed_requests_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            results = Path(temporary) / "downstream_test" / "results"
            payload = {"formal_protocol_id": "downstream_test", "requests": {"Morning": "prompt"},
                       "runtime": {"provider": "bedrock", "model_name": "us.openai.gpt-6.2-sol",
                                   "temperature": None, "region_name": "us-east-2", "max_tokens": 8192}}
            contract = {"payload": payload, "sha256": digest(payload)}
            plan = {"release": "release", "contract": contract["sha256"], "cells": [{"run": 1}]}
            verify_plan(results, contract, plan, create=True)
            verify_plan(results, contract, plan, create=False)
            with self.assertRaisesRegex(ValueError, "plan differs"):
                verify_plan(results, contract, {**plan, "cells": []}, create=False)
            changed = {"payload": {**payload, "requests": {"Morning": "changed"}}}
            changed["sha256"] = digest(changed["payload"])
            with self.assertRaisesRegex(ValueError, "inputs/config/code changed"):
                verify_plan(results, changed, plan, create=False)

    def test_existing_uncontracted_response_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            results = Path(temporary) / "downstream_test" / "results"
            (results / "requests").mkdir(parents=True)
            (results / "requests" / "run1.pending").write_text("{}")
            payload = {"formal_protocol_id": "downstream_test"}
            contract = {"payload": payload, "sha256": digest(payload)}
            with self.assertRaisesRegex(ValueError, "no verified generation contract"):
                verify_plan(results, contract, {}, create=True)

    def test_reuse_checks_code_and_copies_verified_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / "old"
            source.mkdir()
            names = ["states.txt", "state_series.csv", *(f"state_transition_{band}.json" for band in BANDS)]
            for name in names:
                (source / name).write_text(name)
            selection = root / "selection.json"
            selection.write_text("{}")
            protocol = {"release_scope": "downstream_generation", "selection_parent_sha256": "parent",
                        "protocol_id": "downstream_test", "aruba": {"smoothing_window_sec": 5}}
            origin = {"sha256": "old", "payload": {"protocol": protocol,
                       "files": {"scripts/prepare_aruba_offline.py": "hash"}}}
            child = {"sha256": "new", "payload": {"protocol": protocol,
                      "files": {"scripts/prepare_aruba_offline.py": "hash"}}}
            record = {"status": "complete", "release": "old", "days": 154, "smoothing_window_sec": 5,
                      "source": str(selection), "sensor_map": str(selection), "selection_manifest": str(selection),
                      "state_table": str(source / "states.txt"), "state_series": str(source / "state_series.csv"),
                      "files": {str(path): sha256(path) for path in [selection, *(source / name for name in names)]}}
            (source / NAME).write_text(json.dumps(record))
            destination = root / "downstream_test" / "new"
            with patch("scripts.reuse_aruba_154_inputs.check_release", return_value=origin):
                updated = reuse(root / "freeze.json", source, destination, child)
                self.assertEqual(updated["release"], "new")
                self.assertEqual(updated["reused_from_release"], "old")
                self.assertEqual((destination / "states.txt").read_text(), "states.txt")
                child["payload"]["files"]["scripts/prepare_aruba_offline.py"] = "changed"
                with self.assertRaisesRegex(ValueError, "preparation code changed"):
                    reuse(root / "freeze.json", source, root / "downstream_test" / "other", child)


if __name__ == "__main__":
    unittest.main()

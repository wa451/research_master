"""Formal SwitchBot scoring validates the complete saved grid without subprocesses."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import evaluate_10_formal_generation as bridge


class FormalEvaluationBridgeTests(unittest.TestCase):
    def test_complete_outputs_are_verified_and_missing_run_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            inputs, verification, generated = root / "inputs", root / "verification", root / "formal"
            generated.mkdir()
            (inputs / "network").mkdir(parents=True)
            (inputs / "state_table.tsv").write_text("table")
            verification.write_text("verified")
            runs, band = list(range(1, 6)), "Morning"
            model = "model"
            release = {"sha256": "release", "payload": {"protocol": {
                "protocol_id": "formal", "run_ids": runs, "models": [model], "time_bands": [band],
            }}}
            prep = {"parameters": {"n_states": 15, "hamming_threshold": 0}, "split": {"train_days": 9}}
            (generated / "generation_status.json").write_text(json.dumps({
                "processing_complete": True, "generation_complete": True, "failures": [],
            }))
            mode = inputs / "network/state_transition_Morning.json"
            mode.write_text("{}")
            (generated / "generation_contract.json").write_text(json.dumps({
                "sha256": "contract", "payload": {"requests": {mode.name: "prompt"}, "context": {
                    "days": 9, "K": 15, "h": 0, "state_table": str(inputs / "state_table.tsv"),
                    "state_table_sha256": bridge.sha256(inputs / "state_table.tsv"),
                    "input_preparation": str(verification), "input_preparation_sha256": bridge.sha256(verification),
                    "allowed_state_ids": ["A"],
                }},
            }))
            (generated / "generation_plan.json").write_text(json.dumps({
                "release": "release", "contract": "contract", "cells": [
                    {"run": run, "time_band": band, "request_sha256": bridge.digest("request")} for run in runs
                ],
            }))
            for run in runs:
                merged = bridge.extractor.output_path_for_run(generated, run, 9, 15, 0)
                merged.write_text("[]")
                checkpoint = bridge.extractor.mode_checkpoint_paths(generated, run, mode)
                checkpoint["raw"].parent.mkdir(parents=True)
                checkpoint["raw"].write_text("[]")
                checkpoint["records"].write_text("[]")
            with patch.object(bridge, "verify", return_value=prep), \
                 patch.object(bridge, "require_formal_completion") as complete, \
                 patch.object(bridge, "runtime_config"), \
                 patch.object(bridge, "request_payload", return_value="request"), \
                 patch.object(bridge.extractor, "build_mode_user_message", return_value="prompt"), \
                 patch.object(bridge, "prepare_call", return_value={"raw_response": "[]", "processed_response": "[]"}):
                paths = bridge.validate(inputs, verification, generated, release)
                self.assertEqual(len(paths), 5)
                complete.assert_called_once()
                paths[2].unlink()
                with self.assertRaisesRegex(ValueError, "missing or duplicated"):
                    bridge.validate(inputs, verification, generated, release)

    def test_failed_status_is_rejected_before_scoring(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            generated = root / "formal"
            generated.mkdir()
            (generated / "generation_status.json").write_text(json.dumps({
                "processing_complete": True, "generation_complete": False, "failures": ["bad"],
            }))
            release = {"payload": {"protocol": {"protocol_id": "formal"}}}
            with patch.object(bridge, "verify") as verify:
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    bridge.validate(root / "inputs", root / "verification", generated, release)
                verify.assert_not_called()

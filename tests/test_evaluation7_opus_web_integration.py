"""Exercise the dashboard launcher and real worker with an offline Opus mock."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

from app.evaluation7_formal import child_command, child_environment
from src.behavior_pattern_mining.evaluation.evaluation7_formal import OPUS_MODEL, data_root, condition_name


ROOT = Path(__file__).resolve().parents[1]


def test_opus_web_command_runs_real_generation_worker_and_reuses_saved_response():
    with tempfile.TemporaryDirectory() as temporary:
        workspace = (Path(temporary) / "artifacts" / "evaluation7_opus55").resolve()
        directory = (workspace / "fixture-release").resolve()
        source = directory / "source"
        (source / "scripts").mkdir(parents=True)
        for name in ("src", "app", "configs", "prompts"):
            (source / name).symlink_to(ROOT / name, target_is_directory=True)
        (source / "experiment_config.py").symlink_to(ROOT / "experiment_config.py")
        shutil.copytree(ROOT / "scripts", source / "scripts", dirs_exist_ok=True)
        real_worker = source / "scripts/run_evaluation7_generation_batch.py"
        real_worker.rename(source / "scripts/run_evaluation7_generation_batch_real.py")

        release_id = directory.name
        release = {"sha256": release_id, "payload": {"protocol": {
            "protocol_id": "evaluation7_opus55_v1",
            "models": [OPUS_MODEL],
            "runtime": {"provider": "bedrock", "region_name": "us-east-2",
                        "temperature": None, "max_tokens": 8192},
            "transport": {"read_timeout": 600, "connect_timeout": 60,
                          "retry_mode": "standard", "total_max_attempts": 1},
            "run_ids": [1], "time_bands": ["Morning"],
            "aruba": {"n_states": [15], "hamming_thresholds": [0],
                      "selection_model": "us.openai.gpt-6.2-sol"},
            "completion": {"application_attempt_limit": 2},
        }}}
        (directory / "freeze_manifest.json").write_text(json.dumps(release))
        (directory / "ready.json").write_text(json.dumps({"release": release_id}))
        base = data_root(directory, release)
        cell = condition_name(15, 0)
        inputs = base / "inputs" / cell
        (inputs / "states.txt").parent.mkdir(parents=True)
        (inputs / "states.txt").write_text("状態\t名称\n状態1\tA\n状態2\tB\n")
        (inputs / "input_preparation_14.json").write_text("{}")
        (inputs / "state_transition_Morning.json").write_text(
            '{"nodes":[{"state_id":"状態1"},{"state_id":"状態2"}],"edges":[]}'
        )
        plan = {"release": release_id, "cells": [{"K": 15, "h": 0, "run": 1,
                "time_band": "Morning", "request_sha256": "fixture"}]}
        fixture = Path(temporary) / "fixture.json"
        call_count = Path(temporary) / "mock_calls.txt"
        fixture.write_text(json.dumps({"release": release, "plan": plan,
                                       "preparation": str(inputs / "input_preparation_14.json"),
                                       "call_count": str(call_count)}))
        wrapper = source / "scripts/run_evaluation7_generation_batch.py"
        wrapper.write_text(f'''\
import importlib.util, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
fixture = json.loads(Path(os.environ["BPM_TEST_FIXTURE"]).read_text())
spec = importlib.util.spec_from_file_location("worker", ROOT / "scripts/run_evaluation7_generation_batch_real.py")
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
from src.behavior_pattern_mining.evaluation import aruba_formal_inputs
from src.behavior_pattern_mining.generation_release import active_release
from src.behavior_pattern_mining.llm import pattern_extractor
worker.verify_release = lambda directory: (fixture["release"], fixture["plan"])
worker.verify_saved = lambda *args, **kwargs: None
worker.active_release = lambda config=None: fixture["release"]
aruba_formal_inputs.verify_14_preparation = lambda *args, **kwargs: {{}}
import src.behavior_pattern_mining.generation_release as generation_release
generation_release.active_release = lambda config=None: fixture["release"]
def mocked_transport(config, prompt):
    if config.model_name != {OPUS_MODEL!r}:
        raise AssertionError("the selected Opus model did not reach the worker")
    with open(fixture["call_count"], "a") as stream:
        stream.write(config.model_name + "\\n")
    return "[]", "offline-mock", {{"prompt_tokens": 7, "response_tokens": 2,
                                   "total_tokens": 9, "stop_reason": "end_turn"}}, 0.01
pattern_extractor.call_llm = mocked_transport
worker.main()
''', encoding="utf-8")

        # Exercise exactly the command and child environment assembled by the app.
        env = child_environment(directory, send=True)
        env.update(BPM_TEST_FIXTURE=str(fixture), AWS_ACCESS_KEY_ID="", AWS_SECRET_ACCESS_KEY="",
                   AWS_SESSION_TOKEN="", AWS_EC2_METADATA_DISABLED="true")
        command = child_command(directory) + ["--confirm-release", release_id, "--workers", "1",
                                               "--rates", "2.2", "11", "4.4", "16.5"]
        for expected_calls in (1, 1):
            result = __import__("subprocess").run(command, cwd=source, env=env, capture_output=True,
                                                  text=True, timeout=30, check=False)
            assert result.returncode == 0, result.stdout + result.stderr
            if call_count.exists():
                assert len(call_count.read_text().splitlines()) == expected_calls
            time.sleep(0.01)

        target = base / "results" / cell
        response = json.loads((target / "requests/run1_state_transition_Morning_attempt1_response.json").read_text())
        assert response["raw_response"] == "[]"
        assert response["usage"]["stop_reason"] == "end_turn"
        request = json.loads((target / "requests/run1_state_transition_Morning_attempt1.json").read_text())
        assert request["payload"]["runtime"]["model_name"] == OPUS_MODEL
        assert json.loads((target / "llm_sequences_modes_15_0_14days_1.json").read_text()) == []
        status = json.loads((directory / "batch_status.json").read_text())
        assert status["model"] == OPUS_MODEL
        assert status["generation_complete"] is True
        assert len(call_count.read_text().splitlines()) == 1

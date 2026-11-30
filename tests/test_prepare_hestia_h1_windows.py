"""Test offline orchestration without creating research outputs or calling an LLM."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from smart_home_sim.experiments.plan import load_plan

from scripts import prepare_hestia_h1_windows as script
from src.behavior_pattern_mining.generation_release import sha256

ROOT = Path(__file__).resolve().parents[1]


def test_all_windows_and_resume_are_accounted_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    h1 = tmp_path / "h1"
    h1.mkdir()
    plan = load_plan(ROOT / "Hestia/examples/experiments/noise_free_duration.yaml")
    (h1 / "provenance.json").write_text("{}")
    (h1 / "full_worker.json").write_text(
        json.dumps({"plan": plan.model_dump(mode="json")})
    )
    policy = {
        "train_days": [3, 7, 14, 28],
        "h1_raw": {
            "provenance_sha256": sha256(h1 / "provenance.json"),
            "worker_sha256": sha256(h1 / "full_worker.json"),
        },
    }
    release = {
        "sha256": "test-release",
        "payload": {"protocol": {"protocol_id": "test-namespace", "hestia": policy}},
    }
    output = tmp_path / "test-namespace" / "inputs"
    calls = []

    def materialize(_h1, condition, seed, days, run, _release):
        run.mkdir(parents=True, exist_ok=True)
        calls.append((condition, seed, days))

    monkeypatch.delenv("BPM_ALLOW_EXTERNAL_API", raising=False)
    monkeypatch.setattr(
        sys, "argv", ["prepare", "--h1-root", str(h1), "--output", str(output)]
    )
    with (
        patch(
            "src.behavior_pattern_mining.generation_release.active_release",
            return_value=release,
        ),
        patch(
            "smart_home_sim.experiments.h1_source.materialize_h1_window",
            side_effect=materialize,
        ),
        patch("smart_home_sim.experiments.research.prepare"),
        patch("smart_home_sim.experiments.research.verify_prepared"),
    ):
        script.main()
        script.main()
    status = json.loads((output / "preparation_status.json").read_text())
    assert status["complete"] is True
    assert len(status["completed"]) == len(set(status["completed"])) == 72
    assert len(calls) == 144
    for days in policy["train_days"]:
        assert (output / f"windows/train_{days}d/experiment.json").is_file()

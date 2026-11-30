"""Offline tests for binding an existing H-1 raw run to a fresh window."""

import json
from pathlib import Path

import pytest
from src.behavior_pattern_mining.generation_release import digest

from smart_home_sim.experiments.artifacts import file_hash, tree_hashes, write_json
from smart_home_sim.experiments.h1_source import H1_COMMIT, materialize_h1_window, verify_h1_window
from smart_home_sim.experiments.plan import load_plan

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def h1_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    plan = load_plan(ROOT / "Hestia/examples/experiments/noise_free_duration.yaml")
    plan_data = plan.model_dump(mode="json")
    h1 = tmp_path / "h1"
    raw = h1 / "full/runs/compact_base/seed_11"
    raw.mkdir(parents=True)
    condition = next(c for c in plan.conditions if c.id == "compact_base")
    write_json(
        raw / "run.json",
        {"condition": condition.model_dump(mode="json"), "seed": 11, "plan": plan_data},
    )
    write_json(raw / "scenario.json", {})
    write_json(raw / "input/sensor_map.json", {"M1": "M1"})
    (raw / "input/sensors.txt").write_text(
        "2025-01-31 01:00:00 M1 ON\n2025-02-04 01:00:00 M1 OFF\n"
    )
    write_json(raw / "truth/activities.json", [])
    write_json(raw / "truth/target_episodes.json", [])
    write_json(raw / "truth/motifs.json", {})
    write_json(raw / "generated.json", {"files": tree_hashes(raw)})
    marker = "full/runs/compact_base/seed_11/generated.json"
    markers = {
        f"full/runs/{c.id}/seed_{s}/generated.json": "0" * 64
        for c in plan.conditions
        for s in plan.seeds
    }
    markers[marker] = file_hash(raw / "generated.json")
    write_json(h1 / "environment.json", {"fixture": True})
    (h1 / "runner_used.py").write_text("# fixture\n")
    write_json(
        h1 / "provenance.json",
        {
            "source_commit": H1_COMMIT,
            "status": "candidate_inputs_verified",
            "runs": 18,
            "environment_record_sha256": file_hash(h1 / "environment.json"),
            "runner_sha256": file_hash(h1 / "runner_used.py"),
        },
    )
    write_json(
        h1 / "full_worker.json",
        {
            "source_commit": H1_COMMIT,
            "run_count": 18,
            "mode": "full",
            "plan": plan_data,
            "generated_markers": markers,
        },
    )
    protocol = json.loads((ROOT / "configs/regeneration_protocol_20261030.json").read_text())
    protocol["hestia"]["h1_raw"] = {
        "source_commit": H1_COMMIT,
        "provenance_sha256": file_hash(h1 / "provenance.json"),
        "worker_sha256": file_hash(h1 / "full_worker.json"),
    }
    payload = {"protocol": protocol}
    release = {"payload": payload, "sha256": digest(payload)}
    monkeypatch.setattr(
        "src.behavior_pattern_mining.generation_release.active_release", lambda: release
    )
    return h1, raw, release, tmp_path / "window"


def test_new_window_is_bound_without_changing_raw(h1_fixture):
    h1, raw, release, output = h1_fixture
    before = file_hash(raw / "generated.json")
    materialize_h1_window(h1, "compact_base", 11, 3, output, release)
    marker = json.loads((output / "generated.json").read_text())
    assert marker["formal_release_sha256"] == release["sha256"]
    assert marker["h1_source"]["raw_marker_sha256"] == before
    assert file_hash(raw / "generated.json") == before
    assert len((output / "input/train.txt").read_text().splitlines()) == 1
    saved_marker = (output / "generated.json").read_bytes()
    materialize_h1_window(h1, "compact_base", 11, 3, output, release)
    assert (output / "generated.json").read_bytes() == saved_marker
    verify_h1_window(output, release)
    (raw / "input/sensors.txt").write_text("changed")
    with pytest.raises(ValueError, match="artifact changed"):
        verify_h1_window(output, release)


def test_modified_raw_is_rejected_before_output(h1_fixture):
    h1, raw, release, output = h1_fixture
    (raw / "input/sensors.txt").write_text("changed")
    with pytest.raises(ValueError, match="artifact changed"):
        materialize_h1_window(h1, "compact_base", 11, 3, output, release)
    assert not output.exists()


def test_modified_worker_record_is_rejected_before_output(h1_fixture):
    h1, _, release, output = h1_fixture
    (h1 / "full_worker.json").write_text("{}")
    with pytest.raises(ValueError, match="worker record"):
        materialize_h1_window(h1, "compact_base", 11, 3, output, release)
    assert not output.exists()


def test_existing_window_is_never_overwritten(h1_fixture):
    h1, _, release, output = h1_fixture
    output.mkdir()
    (output / "keep").write_text("existing")
    with pytest.raises(FileExistsError):
        materialize_h1_window(h1, "compact_base", 11, 3, output, release)
    assert (output / "keep").read_text() == "existing"

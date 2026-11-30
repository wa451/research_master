"""Verify H-1 raw provenance before making a new release-bound duration window."""

from __future__ import annotations

from pathlib import Path

from smart_home_sim.experiments.artifacts import file_hash, read_json, verify_files, write_json
from smart_home_sim.experiments.duration import _materialize_run, _window_payload
from smart_home_sim.experiments.plan import ExperimentPlan

H1_COMMIT = "5411191e7fa2e5a795a4ed1118c046abbab3a3e2"


def analysis_plan_from_h1(raw_plan: ExperimentPlan, release: dict) -> ExperimentPlan:
    """Bind analysis-only K/h to the release without changing raw log identity."""
    from src.behavior_pattern_mining.evaluation.evaluation9_formal import validate_plan

    policy = release["payload"]["protocol"]["hestia"]
    plan = ExperimentPlan.model_validate({**raw_plan.model_dump(mode="json"),
                                          "n_states": policy["n_states"],
                                          "hamming_threshold": policy["hamming_threshold"]})
    validate_plan(plan.model_dump(mode="json"), release, policy["train_days"])
    return plan


def materialize_h1_window(
    h1_root: Path, condition_id: str, seed: int, days: int, output: Path, release: dict
) -> None:
    """Create a fresh window; never change or relabel the original raw log."""
    from src.behavior_pattern_mining.generation_release import active_release, digest

    if release.get("sha256") != digest(release.get("payload")):
        raise ValueError("release checksum mismatch")
    if active_release() != release:
        raise ValueError("H-1 window requires the active verified release")
    policy = release["payload"]["protocol"]["hestia"]
    binding = policy.get("h1_raw")
    if not isinstance(binding, dict) or binding.get("source_commit") != H1_COMMIT:
        raise ValueError("release does not bind the approved H-1 source")
    root = h1_root.resolve()
    provenance_path = root / "provenance.json"
    worker_path = root / "full_worker.json"
    if file_hash(provenance_path) != binding.get("provenance_sha256"):
        raise ValueError("H-1 provenance differs from release")
    if file_hash(worker_path) != binding.get("worker_sha256"):
        raise ValueError("H-1 worker record differs from release")
    provenance, worker = read_json(provenance_path), read_json(worker_path)
    if (
        provenance.get("source_commit") != H1_COMMIT
        or worker.get("source_commit") != H1_COMMIT
        or provenance.get("status") != "candidate_inputs_verified"
        or provenance.get("runs") != 18
        or worker.get("run_count") != 18
        or worker.get("mode") != "full"
    ):
        raise ValueError("H-1 source is incomplete or mismatched")
    if file_hash(root / "environment.json") != provenance.get("environment_record_sha256"):
        raise ValueError("H-1 environment record changed")
    if file_hash(root / "runner_used.py") != provenance.get("runner_sha256"):
        raise ValueError("H-1 generator record changed")
    raw_plan = ExperimentPlan.model_validate(worker["plan"])
    plan = analysis_plan_from_h1(raw_plan, release)
    if days not in policy["train_days"] or seed not in plan.seeds:
        raise ValueError("requested Hestia window is outside the fixed protocol")
    matching = [item for item in plan.conditions if item.id == condition_id]
    if len(matching) != 1:
        raise ValueError("Hestia condition is not in the fixed protocol")
    expected_grid = {
        f"full/runs/{condition.id}/seed_{item}/generated.json"
        for condition in plan.conditions
        for item in plan.seeds
    }
    markers = worker.get("generated_markers", {})
    if set(markers) != expected_grid:
        raise ValueError("H-1 raw run grid is incomplete")
    relative = f"full/runs/{condition_id}/seed_{seed}/generated.json"
    marker_path = root / relative
    if file_hash(marker_path) != markers[relative]:
        raise ValueError("H-1 raw run marker changed")
    raw = marker_path.parent
    marker = read_json(marker_path)
    verify_files(raw, marker["files"])
    settings = read_json(raw / "run.json")
    if settings != {
        "condition": matching[0].model_dump(mode="json"),
        "seed": seed,
        "plan": raw_plan.model_dump(mode="json"),
    }:
        raise ValueError("H-1 raw run identity differs from its plan")
    window_plan = _window_payload(plan, days)
    if output.exists():
        marker_path = output / "generated.json"
        if not marker_path.is_file():
            raise FileExistsError(f"incomplete H-1 window: {output}")
        verify_h1_window(output, release)
        previous = read_json(marker_path)
        verify_files(output, previous["files"])
        expected_settings = {
            "condition": matching[0].model_dump(mode="json"),
            "seed": seed,
            "plan": window_plan.model_dump(mode="json"),
        }
        if read_json(output / "run.json") != expected_settings:
            raise ValueError("existing H-1 window condition mismatch")
        return
    _materialize_run(raw, output, window_plan)
    window_marker = output / "generated.json"
    window = read_json(window_marker)
    window["formal_release_sha256"] = release["sha256"]
    window["h1_source"] = {
        "source_commit": H1_COMMIT,
        "h1_root": str(root),
        "provenance_sha256": binding["provenance_sha256"],
        "worker_sha256": binding["worker_sha256"],
        "raw_marker_sha256": markers[relative],
        "raw_marker_relative_path": relative,
    }
    write_json(window_marker, window)


def verify_h1_window(output: Path, release: dict) -> None:
    """Recheck the bound raw source whenever a prepared window is consumed."""
    window = read_json(output / "generated.json")
    source = window["h1_source"]
    root = Path(source["h1_root"]).resolve()
    binding = release["payload"]["protocol"]["hestia"]["h1_raw"]
    if (
        window.get("formal_release_sha256") != release["sha256"]
        or source.get("source_commit") != H1_COMMIT
        or binding.get("source_commit") != H1_COMMIT
        or source.get("provenance_sha256") != binding.get("provenance_sha256")
        or source.get("worker_sha256") != binding.get("worker_sha256")
        or file_hash(root / "provenance.json") != binding.get("provenance_sha256")
        or file_hash(root / "full_worker.json") != binding.get("worker_sha256")
    ):
        raise ValueError("H-1 window source differs from the active release")
    relative = Path(source["raw_marker_relative_path"])
    raw_marker = (root / relative).resolve()
    if root not in raw_marker.parents:
        raise ValueError("H-1 raw marker is outside its source")
    worker = read_json(root / "full_worker.json")
    if (
        worker["generated_markers"].get(relative.as_posix()) != source["raw_marker_sha256"]
        or file_hash(raw_marker) != source["raw_marker_sha256"]
    ):
        raise ValueError("H-1 raw marker changed")
    verify_files(raw_marker.parent, read_json(raw_marker)["files"])

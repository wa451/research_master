"""Formal Hestia duration artifacts: verify the independent fixed design."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from src.behavior_pattern_mining.generation_release import sha256
from src.behavior_pattern_mining.llm.formal_generation import require_formal_completion


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def files_match(root, files, required=()):
    if not set(required).issubset(files):
        raise ValueError("Hestia artifact record is incomplete")
    root = Path(root).resolve()
    for name, value in files.items():
        path = (root / name).resolve()
        if root not in path.parents or sha256(path) != value:
            raise ValueError(f"Hestia artifact mismatch: {path}")


def validate_plan(plan, release, train_days):
    fixed = release["payload"]["protocol"]["hestia"]
    expected = {"n_states": fixed["n_states"], "hamming_threshold": fixed["hamming_threshold"],
                "smoothing_window_sec": fixed["smoothing_window_sec"], "seeds": fixed["seeds"],
                "llm_runs": fixed["llm_runs"], "train_days": max(fixed["train_days"]),
                "test_days": fixed["test_days"][1] - fixed["test_days"][0] + 1,
                "observation_noise": False, "min_train_support": 2, "baseline_top_k": 20,
                "targets": None, "fragmentation_containment_threshold": 0.7,
                "start_datetime": "2025-01-06T00:00:00+09:00"}
    if max(fixed["train_days"]) + 1 != fixed["test_days"][0]:
        raise ValueError("Hestia fixed shared test boundary mismatch")
    if sorted(train_days) != sorted(fixed["train_days"]):
        raise ValueError("Hestia duration windows do not match the fixed protocol")
    for key, value in expected.items():
        if plan.get(key) != value:
            raise ValueError(f"Hestia fixed condition mismatch: {key}")
    expected_conditions = {"compact_base": ("compact", "small"), "compact_variable": ("compact", "large"),
                           "corridor_base": ("corridor", "small"), "corridor_variable": ("corridor", "large"),
                           "branched_base": ("branched", "small"), "branched_variable": ("branched", "large")}
    conditions = plan.get("conditions", [])
    if len(conditions) != fixed["condition_count"] or len({item["id"] for item in conditions}) != len(conditions):
        raise ValueError("Hestia condition grid is incomplete")
    for item in conditions:
        if (item.get("house"), item.get("variability")) != expected_conditions.get(item.get("id")) or any(item.get(k) != v for k, v in (("residents", 1), ("lifestyle", "early"), ("frequency", "daily"))):
            raise ValueError("Hestia condition/house mismatch")
    if fixed["condition_count"] == 6 and {x["id"] for x in conditions} != set(expected_conditions):
        raise ValueError("Hestia fixed conditions mismatch")


def verify_duration(experiment, output_dir, release, model_id, *, require_prepared, require_predictions):
    experiment, output_dir = Path(experiment).resolve(), Path(output_dir).resolve()
    fixed = release["payload"]["protocol"]["hestia"]
    if model_id not in release["payload"]["protocol"]["models"]:
        raise ValueError("Hestia model is outside the formal release")
    record = read(experiment / "duration.json")
    if record.get("formal_release_sha256") != release["sha256"]:
        raise ValueError("Hestia duration belongs to a different release")
    plan = record["raw_plan"]
    validate_plan(plan, release, record["train_days"])
    if release["payload"]["protocol"]["run_ids"] != list(range(1, fixed["llm_runs"] + 1)):
        raise ValueError("Hestia LLM run set differs from the formal protocol")
    if record["test_days"] != plan["test_days"]:
        raise ValueError("Hestia test duration mismatch")
    test_start = datetime.fromisoformat(plan["start_datetime"]) + timedelta(days=plan["train_days"])
    if datetime.fromisoformat(record["shared_test_start"]) != test_start:
        raise ValueError("Hestia shared test boundary mismatch")
    if read(experiment / "raw/experiment.json") != plan:
        raise ValueError("Hestia raw plan mismatch")
    release_files = release["payload"]["files"]
    adapter_name = "Hestia/src/smart_home_sim/experiments/duration.py"
    if record["duration_adapter_sha256"] != release_files[adapter_name]:
        raise ValueError("Hestia duration code mismatch")
    from smart_home_sim.experiments.evaluation import expected_frequency_baseline
    for condition in plan["conditions"]:
        for seed in fixed["seeds"]:
            relative = Path("runs") / condition["id"] / f"seed_{seed}"
            raw = experiment / "raw" / relative
            raw_record = read(raw / "generated.json")
            if raw_record.get("formal_release_sha256") != release["sha256"]:
                raise ValueError("Hestia raw inputs belong to a different release")
            files_match(raw, raw_record["files"], ("run.json", "input/sensors.txt", "input/train.txt", "input/sensor_map.json", "truth/activities.json", "truth/target_episodes.json", "truth/motifs.json", "scenario.json"))
            sources = raw_record["generator_sources"]
            if not {"experiments/artifacts.py", "experiments/plan.py", "experiments/scenarios.py"}.issubset(sources):
                raise ValueError("Hestia generator provenance is incomplete")
            for name, value in sources.items():
                if release_files.get("Hestia/src/smart_home_sim/" + name) != value:
                    raise ValueError("Hestia source differs from release")
            raw_settings = read(raw / "run.json")
            if raw_settings["plan"] != plan or raw_settings["seed"] != seed or raw_settings["condition"] != condition:
                raise ValueError("Hestia raw condition mismatch")
            for days in fixed["train_days"]:
                window = experiment / "windows" / f"train_{days}d"
                run = window / relative
                window_plan = read(window / "experiment.json")
                settings = read(run / "run.json")
                if settings["plan"] != window_plan or settings["seed"] != seed or settings["condition"] != condition:
                    raise ValueError("Hestia window condition mismatch")
                if window_plan["train_days"] != days or window_plan["test_days"] != plan["test_days"] or datetime.fromisoformat(window_plan["start_datetime"]) + timedelta(days=days) != test_start:
                    raise ValueError("Hestia window/test split mismatch")
                for key in ("n_states", "hamming_threshold", "smoothing_window_sec", "llm_runs", "seeds", "conditions"):
                    if window_plan[key] != plan[key]:
                        raise ValueError(f"Hestia window plan mismatch: {key}")
                generated = read(run / "generated.json")
                if generated.get("formal_release_sha256") != release["sha256"]:
                    raise ValueError("Hestia window belongs to a different release")
                files_match(run, generated["files"], ("run.json", "input/sensors.txt", "input/train.txt", "input/sensor_map.json", "truth/activities.json", "truth/target_episodes.json", "truth/motifs.json", "scenario.json", "duration_source.json"))
                origin = generated["duration_source"]
                if (origin != read(run / "duration_source.json") or origin["raw_generated_sha256"] != sha256(raw / "generated.json")
                        or origin["duration_adapter_sha256"] != release_files[adapter_name]
                        or origin["train_days"] != days or origin["test_days"] != plan["test_days"]
                        or datetime.fromisoformat(origin["window_start"]) != datetime.fromisoformat(window_plan["start_datetime"])):
                    raise ValueError("Hestia window source mismatch")
                if require_prepared:
                    prepared = read(run / "prepared.json")
                    if prepared.get("formal_release_sha256") != release["sha256"]:
                        raise ValueError("Hestia prepared inputs belong to a different release")
                    required = ["analysis/state_series.csv", "analysis/states.txt", *(f"analysis/networks/state_transition_{band}.json" for band in release["payload"]["protocol"]["time_bands"])]
                    files_match(run, prepared["files"], required)
                    actual = {f"analysis/{p.relative_to(run / 'analysis').as_posix()}" for p in (run / "analysis").rglob("*") if p.is_file()}
                    if actual != set(prepared["files"]):
                        raise ValueError("Hestia prepared artifacts differ")
                    research_files = prepared["research"]["files"]
                    required_code = {"experiment_config.py", "uv.lock", "pyproject.toml",
                                     "prompts/pattern_extraction_prompt.md", "scripts/run_build_network_from_labeled_casas.py"}
                    required_code.update(name for name in release_files if name.startswith("src/") and name.endswith(".py"))
                    required_code.update(name for name in release_files if name.startswith("configs/") and name.endswith(".yaml") and "/" not in name[len("configs/"):])
                    if not required_code.issubset(research_files):
                        raise ValueError("Hestia preparation provenance is incomplete")
                    for name, value in research_files.items():
                        if release_files.get(name) != value:
                            raise ValueError("Hestia preparation code differs from release")
                if require_predictions:
                    baseline = run / "predictions/frequency.json"
                    if read(baseline) != expected_frequency_baseline(run):
                        raise ValueError("Hestia frequency baseline mismatch")
                    expected_marker = {"formal_release_sha256": release["sha256"],
                                       "prepared_sha256": sha256(run / "prepared.json"),
                                       "output_sha256": sha256(baseline)}
                    if read(run / "predictions/frequency_completion.json") != expected_marker:
                        raise ValueError("Hestia baseline provenance mismatch")
                    artifact = output_dir / "artifacts/windows" / f"train_{days}d" / relative
                    llm = artifact / "predictions/llm"
                    if read(llm / "request.json") != {"prepared_sha256": sha256(run / "prepared.json"), "model_id": model_id}:
                        raise ValueError("Hestia LLM request input/model mismatch")
                    if read(llm / "model_metadata.json").get("model_id") != model_id:
                        raise ValueError("Hestia model mismatch")
                    require_formal_completion(release, {"proposed": (llm, "proposed")}, release["payload"]["protocol"]["run_ids"], expected_model=model_id)
                    from src.behavior_pattern_mining.llm.pattern_extractor import build_mode_user_message
                    contract = read(llm / "generation_contract.json")["payload"]
                    context = contract["context"]
                    if any(context.get(key) != value for key, value in (("K", fixed["n_states"]), ("h", fixed["hamming_threshold"]), ("days", days))):
                        raise ValueError("Hestia generation condition mismatch")
                    prompts = {path.name: build_mode_user_message(path) for path in sorted((run / "analysis/networks").glob("state_transition_*.json")) if path.name != "state_transition_all.json"}
                    if contract["requests"] != prompts:
                        raise ValueError("Hestia generation prompts differ from prepared STNs")
                    for index in release["payload"]["protocol"]["run_ids"]:
                        marker = read(llm / f"complete_{index}.json")
                        filename = f"predictions/llm/llm_sequences_modes_{fixed['n_states']}_{fixed['hamming_threshold']}_{days}days_{index}.json"
                        checkpoints = [f"predictions/llm/llm_mode_records_run{index}/state_transition_{band}{suffix}"
                                       for band in release["payload"]["protocol"]["time_bands"]
                                       for suffix in (".json", "_metrics.json")]
                        files_match(artifact, marker["files"], [filename, *checkpoints])

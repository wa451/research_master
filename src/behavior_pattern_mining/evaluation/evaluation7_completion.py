"""Completion record for the formal Evaluation 7 selection."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from src.behavior_pattern_mining.generation_release import sha256
from src.behavior_pattern_mining.llm.formal_generation import require_formal_completion


RECORD_NAME = "evaluation7_completion.json"
OUTPUTS = ("evaluation7_summary.json", "evaluation7_condition_summary.csv",
           "evaluation7_condition_summary_by_run.csv", "evaluation7_pattern_set_details.csv",
           "evaluation7_best_condition_manifest.json")


def scoring_input_hashes(rows, release, adl_source):
    files = {str(Path(adl_source).resolve())}
    for row in rows:
        pattern = Path(row["patterns_path"]).resolve()
        files.update((str(pattern), str(Path(row["state_series"]).resolve()),
                      str(pattern.parent / "generation_contract.json")))
        contract = json.loads((pattern.parent / "generation_contract.json").read_text(encoding="utf-8"))
        preparation = contract["payload"].get("context", {}).get("input_preparation")
        if preparation:
            files.add(str(Path(preparation).resolve()))
            files.update(json.loads(Path(preparation).read_text(encoding="utf-8"))["files"])
        for band in release["payload"]["protocol"]["time_bands"]:
            stem = pattern.parent / f"llm_mode_records_run{int(row['run'])}" / f"state_transition_{band}"
            files.update((str(stem.with_suffix(".json")),
                          str(stem.with_name(stem.name + "_metrics.json"))))
    return {name: sha256(name) for name in sorted(files)}


def verify_scoring_input_hashes(expected):
    if not expected or any(sha256(name) != value for name, value in expected.items()):
        raise ValueError("Evaluation 7 scoring inputs changed during scoring")


def validate_rows(rows, release):
    protocol = release["payload"]["protocol"]
    aruba = protocol["aruba"]
    expected = {(k, h, run) for k in aruba["n_states"]
                for h in aruba["hamming_thresholds"] for run in protocol["run_ids"]}
    observed = set()
    directories = {}
    for row in rows:
        cell = (int(row["n_states"]), int(row["hamming_threshold"]), int(row["run"]))
        if cell in observed or cell not in expected:
            raise ValueError("duplicate or unexpected Evaluation 7 condition/run")
        if (int(row["days"]) != aruba["generation_days"] or
                int(row["generation_days"]) != aruba["generation_days"] or
                row["sensor_representation"] != aruba["sensor_representation"] or
                row["evaluation_role"] != "validation" or row["split_mode"] != "holdout" or
                row["method"] != "proposed" or
                row["condition_id"] != f"{cell[0]}_{cell[1]}_{aruba['generation_days']}days" or
                int(row["validation_start_day"]) != aruba["validation_days"][0] or
                int(row["validation_end_day"]) != aruba["validation_days"][1] or
                int(row["test_start_day"]) != aruba["test_days"][0] or
                int(row["test_end_day"]) != aruba["test_days"][1] or
                not math.isfinite(float(row[aruba["selection_metric"]]))):
            raise ValueError("Evaluation 7 condition or split mismatch")
        observed.add(cell)
        directory = Path(row["patterns_path"]).resolve().parent
        key = cell[:2]
        expected_name = f"llm_sequences_modes_{cell[0]}_{cell[1]}_{aruba['generation_days']}days_{cell[2]}.json"
        if Path(row["patterns_path"]).name != expected_name:
            raise ValueError("Evaluation 7 pattern path conflicts with condition/run")
        if key in directories and directories[key] != directory:
            raise ValueError("Evaluation 7 run directories differ")
        directories[key] = directory
    if observed != expected:
        raise ValueError("incomplete Evaluation 7 condition/run grid")
    for (k, h), directory in directories.items():
        require_formal_completion(release, {"proposed": (directory, "proposed")},
                                  protocol["run_ids"], expected_model=protocol.get("models", [aruba["selection_model"]])[0])
        contract = json.loads((directory / "generation_contract.json").read_text(encoding="utf-8"))
        context = contract["payload"].get("context", {})
        from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import verify_14_generation
        matching = [row for row in rows if int(row["n_states"]) == k and int(row["hamming_threshold"]) == h]
        state_series = Path(matching[0]["state_series"]).resolve()
        if any(Path(row["state_series"]).resolve() != state_series for row in matching):
            raise ValueError("Evaluation 7 condition runs use different state series")
        verify_14_generation(directory, release, state_series, k, h)
        if any(context.get(key) != value for key, value in
               (("K", k), ("h", h), ("days", aruba["generation_days"]))):
            raise ValueError("Evaluation 7 generation contract condition mismatch")
    return observed


def write_completion(output_dir, rows, release, adl_source):
    output_dir = Path(output_dir)
    validate_rows(rows, release)
    files = {str((output_dir / name).resolve()) for name in OUTPUTS}
    files.add(str(Path(adl_source).resolve()))
    for row in rows:
        files.add(str(Path(row["state_series"]).resolve()))
        directory = Path(row["patterns_path"]).resolve().parent
        files.add(str(Path(row["patterns_path"]).resolve()))
        files.add(str(directory / "generation_contract.json"))
        contract = json.loads((directory / "generation_contract.json").read_text(encoding="utf-8"))
        preparation = contract["payload"].get("context", {}).get("input_preparation")
        if preparation:
            files.add(str(Path(preparation).resolve()))
            files.update(json.loads(Path(preparation).read_text(encoding="utf-8"))["files"])
        for band in release["payload"]["protocol"]["time_bands"]:
            stem = directory / f"llm_mode_records_run{int(row['run'])}" / f"state_transition_{band}"
            files.add(str(stem.with_suffix(".json")))
            files.add(str(stem.with_name(stem.name + "_metrics.json")))
    record = {"status": "complete", "formal_release_sha256": release["sha256"],
              "source_commit": release["payload"]["source_commit"],
              "files": {name: sha256(name) for name in sorted(files)}}
    path = output_dir / RECORD_NAME
    with path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def validate_completion(manifest_path, release):
    from src.behavior_pattern_mining.generation_release import selection_release
    release = selection_release(release)
    manifest_path = Path(manifest_path).resolve()
    directory = manifest_path.parent
    record = json.loads((directory / RECORD_NAME).read_text(encoding="utf-8"))
    if (record.get("status") != "complete" or record.get("formal_release_sha256") != release["sha256"]
            or record.get("source_commit") != release["payload"]["source_commit"]):
        raise ValueError("Evaluation 7 completion release mismatch")
    files = record.get("files", {})
    if not all(str((directory / name).resolve()) in files for name in OUTPUTS):
        raise ValueError("Evaluation 7 completion missing required outputs")
    if manifest_path != (directory / "evaluation7_best_condition_manifest.json").resolve():
        raise ValueError("unexpected Evaluation 7 manifest path")
    for name, expected in files.items():
        if sha256(name) != expected:
            raise ValueError("Evaluation 7 artifact checksum mismatch")
    with (directory / "evaluation7_condition_summary_by_run.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    validate_rows(rows, release)
    required_inputs = set()
    for row in rows:
        pattern = Path(row["patterns_path"]).resolve()
        required_inputs.update((str(pattern), str(Path(row["state_series"]).resolve()),
                                str(pattern.parent / "generation_contract.json")))
        for band in release["payload"]["protocol"]["time_bands"]:
            stem = pattern.parent / f"llm_mode_records_run{int(row['run'])}" / f"state_transition_{band}"
            required_inputs.update((str(stem.with_suffix(".json")),
                                    str(stem.with_name(stem.name + "_metrics.json"))))
    summary = json.loads((directory / "evaluation7_summary.json").read_text(encoding="utf-8"))
    if (summary.get("model", {}).get("model_id") != release["payload"]["protocol"]["aruba"]["selection_model"]
            or summary.get("evaluation_role") != "validation" or summary.get("split_mode") != "holdout"
            or summary.get("skipped_runs") or summary.get("skipped_conditions")):
        raise ValueError("Evaluation 7 summary model, split or completion mismatch")
    from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import verify_14_generation
    truth_hash = sha256(summary["adl_intervals"])
    checked = set()
    for row in rows:
        directory = Path(row["patterns_path"]).resolve().parent
        if directory in checked:
            continue
        prepared = verify_14_generation(directory, release, row["state_series"], int(row["n_states"]), int(row["hamming_threshold"]))
        if sha256(prepared["source"]) != truth_hash:
            raise ValueError("Evaluation 7 truth differs from prepared sensor data")
        checked.add(directory)
    required_inputs.add(str(Path(summary["adl_intervals"]).resolve()))
    if not required_inputs.issubset(files):
        raise ValueError("Evaluation 7 completion missing required inputs")
    from scripts.evaluate_7_parameter_sensitivity_adl_interpretation import condition_summary_from_runs
    ranked = condition_summary_from_runs(rows, release["payload"]["protocol"]["aruba"]["selection_metric"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    best = ranked[0]
    if summary.get("best_condition", {}).get("condition_id") != best["condition_id"]:
        raise ValueError("Evaluation 7 summary disagrees with run scores")
    if (manifest.get("n_states") != best["n_states"] or manifest.get("K") != best["n_states"]
            or manifest.get("hamming_threshold") != best["hamming_threshold"] or manifest.get("h") != best["hamming_threshold"]):
        raise ValueError("Evaluation 7 selection disagrees with run scores")

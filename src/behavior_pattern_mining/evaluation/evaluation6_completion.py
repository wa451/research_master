"""Formal Evaluation 6 completion records for downstream verification."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from src.behavior_pattern_mining.evaluation.evaluation7_completion import RECORD_NAME, validate_completion
from src.behavior_pattern_mining.generation_release import sha256
from src.behavior_pattern_mining.llm.formal_generation import require_formal_completion


def validate_generation_conditions(selection_path, mode, methods):
    selection_path = Path(selection_path).resolve()
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    model_ids = set()
    input_files = set()
    for method, (directory, kind) in methods.items():
        directory = Path(directory).resolve()
        contract = json.loads((directory / "generation_contract.json").read_text(encoding="utf-8"))
        model_ids.add(contract["payload"]["runtime"]["model_name"])
        input_files.update(path.resolve() for path in directory.rglob("*") if path.is_file())
        context = contract["payload"].get("context", {})
        if mode == "full":
            for key, expected_value in (("K", selection["n_states"]), ("h", selection["hamming_threshold"]),
                                        ("days", selection["generation_days"])):
                if context.get(key) != expected_value:
                    raise ValueError(f"formal Full {method} generation condition mismatch: {key}")
            provenance = context if method == "direct" else {}
            if method == "direct" and context.get("state_days") != selection["generation_days"]:
                raise ValueError("formal direct state-table period mismatch")
        else:
            provenance = context.get("provenance", {})
            for key in ("n_states", "hamming_threshold", "sensor_representation", "generation_days"):
                if provenance.get(key) != selection[key]:
                    raise ValueError(f"formal Strict {method} generation condition mismatch: {key}")
            if provenance.get("selection_manifest", {}).get("sha256") != sha256(selection_path):
                raise ValueError("formal Strict selection manifest mismatch")
        for key in (("state_table", "source_log", "sensor_map") if mode == "full" and method == "direct"
                    else ("state_table", "source_log", "prompt_path") if mode == "strict" else ()):
            path = Path(provenance[key]).resolve()
            digest_key = "prompt_sha256" if key == "prompt_path" else key + "_sha256"
            if sha256(path) != provenance.get(digest_key):
                raise ValueError(f"formal generation input changed: {key}")
            input_files.add(path)
    if len(model_ids) != 1:
        raise ValueError("formal Evaluation 6 model mismatch")
    return selection, model_ids, input_files


def validate_upstream_14(release, selection_path, state_series, methods, mode, truth_path, *, proposed_release=None):
    """Tie scoring and both methods to the selected validation state definition."""
    from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import verify_14_generation
    selection = json.loads(Path(selection_path).read_text(encoding="utf-8"))
    with (Path(selection_path).parent / "evaluation7_condition_summary_by_run.csv").open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if int(row["n_states"]) == selection["n_states"] and int(row["hamming_threshold"]) == selection["hamming_threshold"]]
    if not rows:
        raise ValueError("selected validation inputs are missing")
    from src.behavior_pattern_mining.generation_release import selection_release
    source_series = Path(rows[0]["state_series"])
    record = verify_14_generation(Path(rows[0]["patterns_path"]).parent, selection_release(release), source_series,
                                  selection["n_states"], selection["hamming_threshold"])
    if sha256(state_series) != sha256(source_series):
        raise ValueError("Evaluation 6 state series differs from selected validation inputs")
    if sha256(truth_path) != sha256(record["source"]):
        raise ValueError("Evaluation 6 truth differs from the prepared sensor source")
    for method, (directory, _) in methods.items():
        contract = json.loads((Path(directory) / "generation_contract.json").read_text(encoding="utf-8"))
        context = contract["payload"]["context"]
        if mode == "full" and method == "proposed":
            verify_14_generation(directory, proposed_release or release, state_series, selection["n_states"], selection["hamming_threshold"])
            continue
        origin = context if mode == "full" else context.get("provenance", {})
        if origin.get("state_table_sha256") != sha256(record["state_table"]) or origin.get("source_log_sha256") != sha256(record["source"]):
            raise ValueError("Evaluation 6 generation source or state table differs from validation")


def write_completion(output_dir, release, selection_path, mode, methods, run_rows, state_series, truth_path, *,
                     proposed_release=None, scoring_window=None):
    output_dir = Path(output_dir)
    selection_path = Path(selection_path).resolve()
    validate_completion(selection_path, release)
    protocol = release["payload"]["protocol"]
    runs = protocol["run_ids"]
    if proposed_release is None:
        require_formal_completion(release, methods, runs)
    else:
        require_formal_completion(proposed_release, {"proposed": methods["proposed"]}, runs)
        require_formal_completion(release, {"direct": methods["direct"]}, runs)
    validate_upstream_14(release, selection_path, state_series, methods, mode, truth_path,
                         proposed_release=proposed_release)
    names = {"full": {"proposed", "direct_log_baseline"},
             "strict": {"proposed_strict", "llm_only_strict"}}[mode]
    expected = {(method, run) for method in names for run in runs}
    actual = [(row["method"], int(row["run"])) for row in run_rows]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError("formal Evaluation 6 requires every method/run exactly once")
    selection, model_ids, method_inputs = validate_generation_conditions(selection_path, mode, methods)
    input_files = {selection_path, selection_path.parent / RECORD_NAME,
                   Path(state_series).resolve(), Path(truth_path).resolve()} | method_inputs
    output_files = {path.resolve() for path in output_dir.iterdir()
                    if path.is_file() and path.suffix in {".csv", ".json"}}
    record_path = output_dir / "evaluation6_completion.json"
    if record_path.exists():
        raise FileExistsError(f"formal Evaluation 6 completion already exists: {record_path}")
    record = {
        "status": "complete", "evaluation": 6, "comparison": mode,
        "formal_release_sha256": release["sha256"],
        "source_commit": release["payload"]["source_commit"],
        "selection_manifest": str(selection_path),
        "n_states": selection["n_states"], "hamming_threshold": selection["hamming_threshold"],
        "sensor_representation": selection["sensor_representation"],
        "generation_days": selection["generation_days"],
        "method_directories": {key: {"path": str(Path(value[0]).resolve()), "kind": value[1]}
                               for key, value in methods.items()},
        "model_id": next(iter(model_ids)), "methods": sorted(names),
        "state_series": str(Path(state_series).resolve()), "truth_path": str(Path(truth_path).resolve()),
        "planned_runs": runs, "completed_method_runs": sorted([list(cell) for cell in actual]),
        "input_files": {str(path): sha256(path) for path in sorted(input_files)},
        "output_files": {str(path): sha256(path) for path in sorted(output_files)},
    }
    if proposed_release is not None:
        record["proposed_generation_release_sha256"] = proposed_release["sha256"]
    if scoring_window is not None:
        if scoring_window.get("scoring_end_policy") != "observed":
            raise ValueError("Only observed scoring may write a formal completion record")
        record["scoring_window"] = scoring_window
    with record_path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def verify_completion(record_path, release, *, expected_mode=None, proposed_release=None):
    record = json.loads(Path(record_path).read_text(encoding="utf-8"))
    if record.get("status") != "complete" or record.get("evaluation") != 6:
        raise ValueError("incomplete Evaluation 6 record")
    if record.get("formal_release_sha256") != release["sha256"] or record.get("source_commit") != release["payload"]["source_commit"]:
        raise ValueError("Evaluation 6 release mismatch")
    mode = record.get("comparison")
    if mode not in {"full", "strict"} or (expected_mode is not None and mode != expected_mode):
        raise ValueError("Evaluation 6 comparison type mismatch")
    required = {"full": {"evaluation6_comparison_summary.json", "evaluation6_method_comparison_by_run.csv", "evaluation6_pattern_set_details_by_method.csv"},
                "strict": {"evaluation6_strict_ablation_summary.json", "evaluation6_strict_ablation_by_run.csv", "evaluation6_strict_ablation_details.csv"}}[mode]
    output_root = Path(record_path).resolve().parent
    if not {str(output_root / name) for name in required}.issubset(record.get("output_files", {})):
        raise ValueError("Evaluation 6 completion missing required outputs")
    names = {"full": {"proposed", "direct_log_baseline"}, "strict": {"proposed_strict", "llm_only_strict"}}[mode]
    runs = release["payload"]["protocol"]["run_ids"]
    expected_grid = {(name, run) for name in names for run in runs}
    grid = [tuple(cell) for cell in record.get("completed_method_runs", [])]
    if record.get("planned_runs") != runs or len(grid) != len(set(grid)) or set(grid) != expected_grid:
        raise ValueError("Evaluation 6 completion run grid mismatch")
    if record.get("methods") != sorted(names):
        raise ValueError("Evaluation 6 method list mismatch")
    input_names = record.get("input_files", {})
    selection_path = Path(record["selection_manifest"]).resolve()
    required_inputs = {str(selection_path), str(selection_path.parent / RECORD_NAME),
                       record.get("state_series"), record.get("truth_path")}
    if None in required_inputs or not required_inputs.issubset(input_names):
        raise ValueError("Evaluation 6 completion missing required inputs")
    run_file = output_root / ("evaluation6_method_comparison_by_run.csv" if mode == "full"
                              else "evaluation6_strict_ablation_by_run.csv")
    with run_file.open(encoding="utf-8", newline="") as stream:
        actual_grid = [(row["method"], int(row["run"])) for row in csv.DictReader(stream)]
    if len(actual_grid) != len(set(actual_grid)) or set(actual_grid) != expected_grid:
        raise ValueError("Evaluation 6 output run grid mismatch")
    for files in (record["input_files"], record["output_files"]):
        for name, expected in files.items():
            if sha256(name) != expected:
                raise ValueError("Evaluation 6 artifact checksum mismatch")
    validate_completion(record["selection_manifest"], release)
    selection = json.loads(Path(record["selection_manifest"]).read_text(encoding="utf-8"))
    for key in ("n_states", "hamming_threshold", "generation_days", "sensor_representation"):
        if record.get(key) != selection.get(key):
            raise ValueError("Evaluation 6 selected condition mismatch")
    methods = {key: (Path(value["path"]), value["kind"]) for key, value in record["method_directories"].items()}
    if set(methods) != {"proposed", "direct"}:
        raise ValueError("Evaluation 6 method or comparison mismatch")
    if mode == "strict" and any(kind != "strict" for _, kind in methods.values()):
        raise ValueError("Evaluation 6 Strict method mismatch")
    if mode == "full" and {key: kind for key, (_, kind) in methods.items()} != {"proposed": "proposed", "direct": "direct"}:
        raise ValueError("Evaluation 6 Full method mismatch")
    for directory, _ in methods.values():
        required = {str(path.resolve()) for path in directory.rglob("*") if path.is_file()}
        if not required.issubset(input_names):
            raise ValueError("Evaluation 6 completion missing method artifacts")
    proposed_id = record.get("proposed_generation_release_sha256")
    if proposed_id is None and proposed_release is None:
        require_formal_completion(release, methods, runs, expected_model=record["model_id"])
    elif not proposed_release or mode != "full" or proposed_release["sha256"] != proposed_id:
        raise ValueError("Evaluation 6 Full proposed generation release mismatch")
    else:
        require_formal_completion(proposed_release, {"proposed": methods["proposed"]}, runs,
                                  expected_model=record["model_id"])
        require_formal_completion(release, {"direct": methods["direct"]}, runs,
                                  expected_model=record["model_id"])
    validate_upstream_14(release, record["selection_manifest"], record["state_series"], methods, mode,
                         record["truth_path"], proposed_release=proposed_release)
    return record

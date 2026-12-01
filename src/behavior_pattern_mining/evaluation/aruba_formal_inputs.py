"""Bind 154-day networks and evaluation intervals to one state construction."""
from __future__ import annotations

import json
import tempfile
from datetime import timedelta
from pathlib import Path

from scripts.prepare_aruba_offline import fixed_table_series
from scripts.run_build_network_from_labeled_casas import convert_labeled_casas_to_event_csv, load_sensor_map
from src.behavior_pattern_mining.evaluation.adl import write_state_series_csv
from src.behavior_pattern_mining.generation_release import sha256
from src.behavior_pattern_mining.visualization.state_transition_visualizer import StateTransitionVisualizer

NAME = "input_preparation_154.json"
BANDS = ("Morning", "Daytime", "Night", "Midnight")


def coalesce_adjacent_states(intervals):
    """Normalize interval boundaries that do not change the mapped state."""
    result = []
    for start, end, state in intervals:
        if result and result[-1][1] == start and result[-1][2] == state:
            previous_start, _, _ = result[-1]
            result[-1] = (previous_start, end, state)
        else:
            result.append((start, end, state))
    return result


def prepare_154_inputs(source, sensor_map, directory, selection_path, release):
    """Produce all inputs from the same raw events and representative-state table."""
    from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
    from src.behavior_pattern_mining.llm.formal_generation import validate_selection_manifest

    source, sensor_map, directory = map(lambda p: Path(p).resolve(), (source, sensor_map, directory))
    selection_path = Path(selection_path).resolve()
    selection = validate_selection_manifest(selection_path, release)
    validate_completion(selection_path, release)
    if directory.exists():
        raise FileExistsError("154-day preparation requires a fresh directory")
    directory.mkdir(parents=True)
    initial = {str(path): sha256(path) for path in (source, sensor_map, selection_path)}
    smoothing = release["payload"]["protocol"]["aruba"]["smoothing_window_sec"]
    with tempfile.TemporaryDirectory() as temp:
        converted = Path(temp) / "events.csv"
        convert_labeled_casas_to_event_csv(source, converted, load_sensor_map(sensor_map))
        visual = StateTransitionVisualizer(n_representative_states=selection["n_states"],
                                           hamming_threshold=selection["hamming_threshold"],
                                           data_duration_days=154, smoothing_window_sec=smoothing)
        events = visual.load_data(str(converted))
        visual.create_state_vectors(events)
        visual.extract_representative_states()
        visual.map_to_representative_states()
        visual.compute_transition_matrix()
        visual.compute_transition_matrix_by_modes()
        table = directory / "states.txt"
        visual.save_state_table(str(table))
        for band in BANDS:
            visual.export_mode_to_json(band, str(directory / f"state_transition_{band}.json"))
        spans = fixed_table_series(source, table, sensor_map, selection["hamming_threshold"], smoothing, {})
        cutoff = spans[0].start_time + timedelta(days=154)
        if spans[-1].end_time < cutoff:
            raise ValueError("154-day source does not cover the generation period")
        generated = [(item.start, item.end, visual._state_to_label(item.state)) for item in visual._state_intervals()]
        mapped = [(item.start_time, min(item.end_time, cutoff), item.state_id)
                  for item in spans if item.start_time < cutoff]
        if coalesce_adjacent_states(generated) != mapped:
            raise ValueError("154-day network and state-series mapping disagree")
        series = directory / "state_series.csv"
        write_state_series_csv(spans, series)
    if any(sha256(path) != digest for path, digest in initial.items()):
        raise ValueError("154-day inputs changed during preparation")
    files = [source, sensor_map, selection_path, table, series, *(directory / f"state_transition_{b}.json" for b in BANDS)]
    record = {"status": "complete", "release": release["sha256"], "selection_manifest": str(selection_path),
              "source": str(source), "sensor_map": str(sensor_map), "state_table": str(table),
              "state_series": str(series), "n_states": selection["n_states"],
              "hamming_threshold": selection["hamming_threshold"], "days": 154,
              "smoothing_window_sec": smoothing, "files": {str(p): sha256(p) for p in files}}
    (directory / NAME).write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def verify_154_inputs(directory, release, selection_path=None, state_series=None):
    directory = Path(directory).resolve()
    path = directory / NAME
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("status") != "complete" or record.get("release") != release["sha256"] or record.get("days") != 154:
        raise ValueError("154-day preparation release or status mismatch")
    if record.get("smoothing_window_sec") != release["payload"]["protocol"]["aruba"]["smoothing_window_sec"]:
        raise ValueError("154-day preprocessing mismatch")
    if selection_path is not None and Path(record["selection_manifest"]).resolve() != Path(selection_path).resolve():
        raise ValueError("154-day selection mismatch")
    if state_series is not None and Path(record["state_series"]).resolve() != Path(state_series).resolve():
        raise ValueError("154-day state series mismatch")
    required = {record[key] for key in ("source", "sensor_map", "selection_manifest", "state_table", "state_series")}
    required.update(str(directory / f"state_transition_{b}.json") for b in BANDS)
    if not required.issubset(record["files"]):
        raise ValueError("154-day preparation missing inputs")
    for name, digest in record["files"].items():
        if sha256(name) != digest:
            raise ValueError("154-day preparation input checksum mismatch")
    return record

def selected_14_preparation(selection_path, release):
    """Validate an existing selection without running parameter selection."""
    import csv
    from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
    from src.behavior_pattern_mining.llm.formal_generation import validate_selection_manifest
    selection_path = Path(selection_path)
    selection = validate_selection_manifest(selection_path, release)
    validate_completion(selection_path, release)
    from src.behavior_pattern_mining.generation_release import selection_release
    parent = selection_release(release)
    with (selection_path.parent / "evaluation7_condition_summary_by_run.csv").open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream)
                if int(row["n_states"]) == selection["n_states"]
                and int(row["hamming_threshold"]) == selection["hamming_threshold"]]
    if not rows:
        raise ValueError("selected validation generation inputs are missing")
    row = rows[0]
    preparation = verify_14_generation(Path(row["patterns_path"]).parent, parent,
                                       row["state_series"], selection["n_states"], selection["hamming_threshold"])
    return selection, preparation


def verify_154_generation(args, release):
    from experiment_config import current_model_identity
    from scripts.evaluate_6_compare_adl_interpretation_set import path_for_run
    from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
    from src.behavior_pattern_mining.llm.formal_generation import require_formal_completion, validate_selection_manifest
    protocol = release["payload"]["protocol"]
    model = current_model_identity().model_id
    if args.best_condition_manifest is None:
        raise ValueError("formal 154-day analysis requires Evaluation 7 selection")
    selection = validate_selection_manifest(args.best_condition_manifest, release)
    validate_completion(args.best_condition_manifest, release)
    if args.runs != len(protocol["run_ids"]) or protocol["run_ids"] != list(range(1, args.runs + 1)):
        raise ValueError("formal 154-day analysis requires the full run set")
    if args.days not in (None, 154) or args.match_mode not in (None, "exact") or args.min_overlap_ratio_for_true_label != protocol["aruba"]["min_overlap_ratio_for_true_label"]:
        raise ValueError("formal 154-day analysis condition mismatch")
    for key in ("n_states", "hamming_threshold"):
        if getattr(args, key) != selection[key]:
            raise ValueError(f"formal 154-day selected condition mismatch: {key}")
    if args.patterns_proposed is None or args.state_series is None:
        raise ValueError("formal 154-day analysis requires patterns and state series")
    paths = [path_for_run(args.patterns_proposed, run, args.patterns_proposed_template).resolve() for run in protocol["run_ids"]]
    directory = paths[0].parent
    if any(path.parent != directory or path.name != f"llm_sequences_modes_{args.n_states}_{args.hamming_threshold}_154days_{run}.json"
           for run, path in zip(protocol["run_ids"], paths)):
        raise ValueError("formal 154-day pattern paths mismatch")
    require_formal_completion(release, {"proposed": (directory, "proposed")}, protocol["run_ids"], expected_model=model)
    contract = json.loads((directory / "generation_contract.json").read_text(encoding="utf-8"))
    context = contract["payload"].get("context", {})
    if any(context.get(k) != v for k, v in (("K", args.n_states), ("h", args.hamming_threshold), ("days", 154))):
        raise ValueError("formal 154-day generation condition mismatch")
    from src.behavior_pattern_mining.llm.pattern_extractor import build_mode_user_message
    preparation_path = Path(context.get("input_preparation", ""))
    if preparation_path.name != NAME or sha256(preparation_path) != context.get("input_preparation_sha256"):
        raise ValueError("formal 154-day input preparation does not match the generation contract")
    preparation = verify_154_inputs(preparation_path.parent, release, args.best_condition_manifest, args.state_series)
    if args.labeled_casas is None or args.labeled_casas.resolve() != Path(preparation["source"]).resolve():
        raise ValueError("formal 154-day truth must come from the prepared sensor source")
    if (preparation["n_states"], preparation["hamming_threshold"]) != (args.n_states, args.hamming_threshold):
        raise ValueError("formal 154-day input preparation condition mismatch")
    expected_prompts = {p.name: build_mode_user_message(p) for p in sorted(preparation_path.parent.glob("state_transition_*.json"))}
    if contract["payload"]["requests"] != expected_prompts:
        raise ValueError("formal 154-day STN does not match generated prompts")
    return {"input_preparation": str(preparation_path), "input_preparation_sha256": sha256(preparation_path),
            "truth_source_sha256": sha256(args.labeled_casas), "selection_manifest": str(args.best_condition_manifest),
            "selection_manifest_sha256": sha256(args.best_condition_manifest),
            "generation_contract": str(directory / "generation_contract.json"),
            "generation_contract_sha256": sha256(directory / "generation_contract.json"),
            "state_series_sha256": sha256(args.state_series)}


def verify_evaluation5_reuse(source_release, evaluation5_root, source_inputs, source_patterns):
    """Verify the two frozen 154-day plans and replay source responses in memory."""
    from scripts.run_aruba_154_generation import build_plan, verify_plan
    from src.behavior_pattern_mining.generation_release import check_release, read_json
    from src.behavior_pattern_mining.llm.formal_generation import prepare_call
    from src.behavior_pattern_mining.llm.pattern_extractor import (
        merge_unique_patterns, mode_checkpoint_paths, output_path_for_run, parse_pattern_records,
    )

    target = Path(evaluation5_root).resolve()
    target_release = check_release(target / "freeze_manifest.json", target / "source")
    origin, destination = (release["payload"] for release in (source_release, target_release))
    source_protocol, target_protocol = origin["protocol"], destination["protocol"]
    if (source_protocol["protocol_id"], target_protocol["protocol_id"], source_protocol["models"]) != (
        "evaluation8_opus55_v1", "evaluation5_opus55_v1", ["us.anthropic.claude-opus-5-5"],
    ) or target.name != target_release["sha256"]:
        raise ValueError("154-day reuse requires the Opus Evaluation 8 and Evaluation 5 releases")
    if ({**origin, "protocol_path": destination["protocol_path"],
         "protocol": {**source_protocol, "protocol_id": target_protocol["protocol_id"]}} != destination):
        raise ValueError("154-day releases differ in frozen generation code, environment or settings")

    target_domain = target / target_protocol["protocol_id"]
    target_inputs = target_domain / "inputs" / source_inputs.name
    target_patterns = target_domain / "results" / source_inputs.name
    source_prep, source_contract, source_plan = build_plan(source_release, source_inputs, source_patterns)
    target_prep, target_contract, target_plan = build_plan(target_release, target_inputs, target_patterns)
    verify_plan(source_patterns, source_contract, source_plan, create=False)
    verify_plan(target_patterns, target_contract, target_plan, create=False)
    roles = ("source", "sensor_map", "selection_manifest", "state_table", "state_series")
    if (any(source_prep["files"][source_prep[role]] != target_prep["files"][target_prep[role]] for role in roles)
            or any(source_prep["files"][str(source_inputs / f"state_transition_{band}.json")]
                   != target_prep["files"][str(target_inputs / f"state_transition_{band}.json")] for band in BANDS)):
        raise ValueError("154-day source data, representative states or networks differ")
    left, right = source_contract["payload"], target_contract["payload"]
    context = {**left["context"], **{key: right["context"][key] for key in
               ("state_table", "input_preparation", "input_preparation_sha256")}}
    if ({**left, "context": context, "formal_release_sha256": target_release["sha256"],
         "formal_protocol_id": target_protocol["protocol_id"]} != right
            or source_plan["cells"] != target_plan["cells"]):
        raise ValueError("154-day prompts, request grid or postprocessing contract differ")

    status = read_json(source_patterns / "generation_status.json")
    if (not status.get("generation_complete") or not status.get("processing_complete") or status.get("failures")
            or any((source_patterns / "requests").glob("*.pending"))):
        raise ValueError("Evaluation 8 generation is incomplete")
    by_run = {run: [] for run in source_protocol["run_ids"]}
    for cell in source_plan["cells"]:
        run, band = cell["run"], cell["time_band"]
        mode = source_inputs / f"state_transition_{band}.json"
        group = f"run{run}_{mode.stem}"
        response = prepare_call(source_patterns, f"{group}_attempt1", source_release, cell["request_sha256"],
                                left["context"]["allowed_state_ids"])
        if response is None:
            raise ValueError(f"Missing saved Evaluation 8 response: {group}")
        records = parse_pattern_records(response["processed_response"])
        checkpoint = mode_checkpoint_paths(source_patterns, run, mode)
        if (read_json(checkpoint["records"]) != records
                or checkpoint["raw"].read_text(encoding="utf-8") != response["raw_response"]):
            raise ValueError(f"Evaluation 8 checkpoint differs from saved response: {group}")
        by_run[run].append((band, records))
    for run, modes in by_run.items():
        merged = output_path_for_run(source_patterns, run, 154, source_prep["n_states"], source_prep["hamming_threshold"])
        if read_json(merged) != merge_unique_patterns(modes):
            raise ValueError(f"Evaluation 8 merged patterns differ from saved responses: run {run}")
    return {
        "release": str(target),
        "release_sha256": target_release["sha256"],
        "source_release_sha256": source_release["sha256"],
        "source_generation_contract_sha256": source_contract["sha256"],
        "target_generation_contract_sha256": target_contract["sha256"],
        "verified_requests": len(source_plan["cells"]),
        "verified_runs": sorted(by_run),
    }


NAME14 = "input_preparation_14.json"


def write_14_preparation(source, sensor_map, directory, state_series, release, n_states, h, *, mapping_spans=None, training_check_cache=None):
    """Check the audited 14-day states/networks and map the scoring series with that table."""
    from src.behavior_pattern_mining.states.state_mapping import load_state_mapping
    source, sensor_map, directory, state_series = (Path(p).resolve() for p in (source, sensor_map, directory, state_series))
    table = directory / "states.txt"
    protocol = release["payload"]["protocol"]
    if n_states not in protocol["aruba"]["n_states"] or h not in protocol["aruba"]["hamming_thresholds"]:
        raise ValueError("14-day preparation condition outside release grid")
    columns, mapping = load_state_mapping(table)
    key = (sha256(source), sha256(sensor_map), n_states, h, protocol["aruba"]["smoothing_window_sec"])
    initial_source_hashes = key[:2]
    cache = training_check_cache if training_check_cache is not None else {}
    if key not in cache:
        with tempfile.TemporaryDirectory() as temp:
            converted = Path(temp) / "events.csv"
            convert_labeled_casas_to_event_csv(source, converted, load_sensor_map(sensor_map))
            visual = StateTransitionVisualizer(n_representative_states=n_states, hamming_threshold=h,
                                               data_duration_days=14, smoothing_window_sec=key[-1])
            events = visual.load_data(str(converted))
            visual.create_state_vectors(events)
            visual.extract_representative_states()
            visual.map_to_representative_states()
            visual.compute_transition_matrix()
            visual.compute_transition_matrix_by_modes()
            expected_table = Path(temp) / "states.txt"
            visual.save_state_table(str(expected_table))
            expected_networks = {}
            for band in BANDS:
                target = Path(temp) / f"state_transition_{band}.json"
                visual.export_mode_to_json(band, str(target))
                expected_networks[band] = json.loads(target.read_text(encoding="utf-8"))
            cache[key] = (load_state_mapping(expected_table), expected_networks)
    expected_mapping, expected_networks = cache[key]
    if (columns, mapping) != expected_mapping:
        raise ValueError("14-day state table differs from the source-generated definition")
    for band in BANDS:
        if json.loads((directory / f"state_transition_{band}.json").read_text(encoding="utf-8")) != expected_networks[band]:
            raise ValueError("14-day STN differs from the source-generated network")
    active = {label: [sensor for sensor, value in zip(columns, vector) if value] for vector, label in mapping.items()}
    for band in BANDS:
        network = json.loads((directory / f"state_transition_{band}.json").read_text(encoding="utf-8"))
        for node in network["nodes"]:
            if node["state_id"] == "その他":
                continue
            if node["state_id"] not in active or node["active_sensors"] != active[node["state_id"]]:
                raise ValueError("14-day STN state definition differs from state table")
    spans = (mapping_spans if mapping_spans is not None else
             fixed_table_series(source, table, sensor_map, h, protocol["aruba"]["smoothing_window_sec"], {}))
    if spans[-1].end_time < spans[0].start_time + timedelta(days=14):
        raise ValueError("14-day source does not cover the generation period")
    if (sha256(source), sha256(sensor_map)) != initial_source_hashes:
        raise ValueError("14-day source or sensor map changed during preparation")
    with tempfile.TemporaryDirectory() as temp:
        recomputed = Path(temp) / "state_series.csv"
        write_state_series_csv(spans, recomputed)
        if sha256(recomputed) != sha256(state_series):
            raise ValueError("14-day state series differs from the state table and source")
    paths = [source, sensor_map, table, state_series, *(directory / f"state_transition_{band}.json" for band in BANDS)]
    record = {"status": "complete", "release": release["sha256"], "source": str(source),
              "sensor_map": str(sensor_map), "state_table": str(table), "state_series": str(state_series),
              "n_states": n_states, "hamming_threshold": h, "days": 14,
              "smoothing_window_sec": protocol["aruba"]["smoothing_window_sec"],
              "files": {str(path): sha256(path) for path in paths}}
    destination = directory / NAME14
    if destination.exists():
        raise FileExistsError("14-day input preparation already exists")
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def verify_14_preparation(directory, release, *, state_series=None, n_states=None, h=None):
    directory = Path(directory).resolve()
    path = directory / NAME14
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("status") != "complete" or record.get("release") != release["sha256"] or record.get("days") != 14:
        raise ValueError("14-day preparation release or status mismatch")
    if record.get("smoothing_window_sec") != release["payload"]["protocol"]["aruba"]["smoothing_window_sec"]:
        raise ValueError("14-day preprocessing mismatch")
    if n_states is not None and record.get("n_states") != n_states or h is not None and record.get("hamming_threshold") != h:
        raise ValueError("14-day preparation condition mismatch")
    if state_series is not None and Path(record["state_series"]).resolve() != Path(state_series).resolve():
        raise ValueError("14-day state series differs from generation inputs")
    required = {record[key] for key in ("source", "sensor_map", "state_table", "state_series")}
    required.update(str(directory / f"state_transition_{band}.json") for band in BANDS)
    if not required.issubset(record["files"]):
        raise ValueError("14-day preparation missing inputs")
    for name, value in record["files"].items():
        if sha256(name) != value:
            raise ValueError("14-day preparation input checksum mismatch")
    return record


def verify_14_generation(directory, release, state_series, n_states, h):
    from src.behavior_pattern_mining.llm.pattern_extractor import build_mode_user_message
    contract = json.loads((Path(directory) / "generation_contract.json").read_text(encoding="utf-8"))
    context = contract["payload"]["context"]
    path = Path(context.get("input_preparation", ""))
    if path.name != NAME14 or sha256(path) != context.get("input_preparation_sha256"):
        raise ValueError("14-day generation does not bind prepared inputs")
    record = verify_14_preparation(path.parent, release, state_series=state_series, n_states=n_states, h=h)
    prompts = {p.name: build_mode_user_message(p) for p in sorted(path.parent.glob("state_transition_*.json"))}
    if prompts != contract["payload"]["requests"]:
        raise ValueError("14-day STN differs from generation prompts")
    return record

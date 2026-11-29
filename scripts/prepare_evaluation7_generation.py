#!/usr/bin/env python3
"""Build evaluation-7 generation inputs and unsent contracts from Aruba data."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.prepare_aruba_offline import fixed_table_series
from scripts.run_build_network_from_labeled_casas import convert_labeled_casas_to_event_csv, load_sensor_map
from src.behavior_pattern_mining.evaluation.adl import write_state_series_csv
from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import NAME14, write_14_preparation
from src.behavior_pattern_mining.generation_release import active_release, digest, sha256
from src.behavior_pattern_mining.llm import pattern_extractor
from src.behavior_pattern_mining.llm.client import approximate_bedrock_input_tokens, build_bedrock_messages, resolve_llm_runtime_config
from src.behavior_pattern_mining.llm.prompt_states import table_state_ids
from src.behavior_pattern_mining.llm.provenance import ensure_generation_contract, generation_contract, request_payload
from src.behavior_pattern_mining.visualization.state_transition_visualizer import StateTransitionVisualizer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    if os.environ.get("BPM_ALLOW_EXTERNAL_API"):
        raise RuntimeError("input preparation requires API permission to be disabled")
    release = active_release()
    if not release:
        raise ValueError("formal release is required")
    protocol = release["payload"]["protocol"]
    runtime = protocol["runtime"]
    config = resolve_llm_runtime_config(default_provider="bedrock", gemini_model_name="unused",
        temperature=0.2, bedrock_region=runtime["region_name"],
        bedrock_model_id=protocol["aruba"]["selection_model"], bedrock_max_tokens=runtime["max_tokens"],
        bedrock_estimated_output_tokens=None)
    active_release(config)
    if config.model_name != protocol["aruba"]["selection_model"]:
        raise ValueError("unexpected selection model")
    workspace = args.workspace.resolve() / protocol["protocol_id"]
    if workspace.exists():
        raise FileExistsError("preparation requires a fresh workspace")
    workspace.mkdir(parents=True)
    inputs, results = workspace / "inputs", workspace / "results"
    source = ROOT / "new_labeled_data/aruba.txt"
    sensor_map = ROOT / "configs/aruba_sensor_map_individual.json"
    original_hashes = (sha256(source), sha256(sensor_map))
    cells = []
    mapping_cache, training_cache = {}, {}
    with tempfile.TemporaryDirectory() as temporary:
        converted = Path(temporary) / "aruba.csv"
        convert_labeled_casas_to_event_csv(source, converted, load_sensor_map(sensor_map))
        for k in protocol["aruba"]["n_states"]:
            for h in protocol["aruba"]["hamming_thresholds"]:
                condition = f"aruba_individual_{k}_{h}_14days"
                directory = inputs / condition
                directory.mkdir(parents=True)
                visual = StateTransitionVisualizer(n_representative_states=k, hamming_threshold=h,
                    data_duration_days=14, smoothing_window_sec=protocol["aruba"]["smoothing_window_sec"])
                events = visual.load_data(str(converted))
                visual.create_state_vectors(events)
                visual.extract_representative_states()
                visual.map_to_representative_states()
                visual.compute_transition_matrix()
                visual.compute_transition_matrix_by_modes()
                table = directory / "states.txt"
                visual.save_state_table(str(table))
                for band in protocol["time_bands"]:
                    visual.export_mode_to_json(band, str(directory / f"state_transition_{band}.json"))
                spans = fixed_table_series(source, table, sensor_map, h,
                    protocol["aruba"]["smoothing_window_sec"], mapping_cache)
                series = directory / "state_series.csv"
                write_state_series_csv(spans, series)
                write_14_preparation(source, sensor_map, directory, series, release, k, h,
                    mapping_spans=spans, training_check_cache=training_cache)
                modes = pattern_extractor.find_mode_json_files(directory)
                if {p.stem.removeprefix("state_transition_") for p in modes} != set(protocol["time_bands"]):
                    raise ValueError("missing or duplicate time bands")
                table_text = table.read_text(encoding="utf-8")
                allowed = table_state_ids(table_text) + (["その他"] if "その他\t" in table_text else [])
                context = {"days": 14, "K": k, "h": h,
                    "max_parse_retries": pattern_extractor.MAX_PARSE_RETRIES,
                    "allowed_state_ids": allowed, "state_table": str(table.resolve()),
                    "state_table_sha256": sha256(table), "input_preparation": str((directory / NAME14).resolve()),
                    "input_preparation_sha256": sha256(directory / NAME14)}
                prompts = {p.name: pattern_extractor.build_mode_user_message(p) for p in modes}
                contract = generation_contract(config, prompts, context)
                target = results / condition
                ensure_generation_contract(target, contract)
                for run in protocol["run_ids"]:
                    for band in protocol["time_bands"]:
                        prompt = prompts[f"state_transition_{band}.json"]
                        messages = build_bedrock_messages(prompt)
                        message_bytes = len(json.dumps({"messages": messages}, ensure_ascii=False,
                            separators=(",", ":")).encode("utf-8"))
                        cells.append({"K": k, "h": h, "run": run, "time_band": band,
                            "generation_contract_sha256": contract["sha256"],
                            "request_sha256": digest(request_payload(config, prompt)),
                            "prompt_characters": len(prompt), "prompt_utf8_bytes": len(prompt.encode("utf-8")),
                            "serialized_messages_utf8_bytes": message_bytes,
                            "estimated_input_tokens": approximate_bedrock_input_tokens(messages), "sent": False})
                print(f"prepared {condition}", flush=True)
    expected = {(k, h, run, band) for k in protocol["aruba"]["n_states"]
                for h in protocol["aruba"]["hamming_thresholds"] for run in protocol["run_ids"]
                for band in protocol["time_bands"]}
    if {(row["K"], row["h"], row["run"], row["time_band"]) for row in cells} != expected or len(cells) != len(expected):
        raise ValueError("generation grid is incomplete or duplicated")
    if (sha256(source), sha256(sensor_map)) != original_hashes:
        raise ValueError("source data changed during preparation")
    report = {"release": release["sha256"], "source_commit": release["payload"]["source_commit"],
              "inputs_root": str(inputs), "results_root": str(results), "cells": cells}
    (workspace / "generation_plan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"prepared {len(cells)} unsent requests")


if __name__ == "__main__":
    main()

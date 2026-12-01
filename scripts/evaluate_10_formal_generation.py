#!/usr/bin/env python3
"""Evaluate only validated, completed SwitchBot formal-generation outputs."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.evaluation.evaluation10_switchbot import evaluate
from src.behavior_pattern_mining.evaluation.evaluation7_formal import runtime_config
from src.behavior_pattern_mining.evaluation.switchbot_formal_inputs import verify
from src.behavior_pattern_mining.generation_release import active_release, digest, read_json, sha256
from src.behavior_pattern_mining.llm.formal_generation import prepare_call, require_formal_completion
from src.behavior_pattern_mining.llm import pattern_extractor as extractor
from src.behavior_pattern_mining.llm.provenance import request_payload


def validate(inputs: Path, verification: Path, generated: Path, release: dict) -> list[Path]:
    inputs, verification, generated = (p.resolve() for p in (inputs, verification, generated))
    if release['payload']['protocol']['protocol_id'] not in generated.parts:
        raise ValueError('generation directory is outside the formal release namespace')
    status = read_json(generated / 'generation_status.json')
    if not (status.get('processing_complete') is True and status.get('generation_complete') is True
            and not status.get('failures')):
        raise ValueError('formal generation is incomplete or contains failures')
    prep = verify(inputs, verification, release)
    protocol = release["payload"]["protocol"]
    runs = protocol["run_ids"]
    require_formal_completion(release, {"proposed": (generated, "proposed")}, runs, protocol["models"][0])
    contract = read_json(generated / "generation_contract.json")
    context = contract["payload"]["context"]
    params, days = prep["parameters"], prep["split"]["train_days"]
    expected = {"days": days, "K": params["n_states"], "h": params["hamming_threshold"],
                "state_table": str(inputs / "state_table.tsv"),
                "state_table_sha256": sha256(inputs / "state_table.tsv"),
                "input_preparation": str(verification), "input_preparation_sha256": sha256(verification)}
    if any(context.get(key) != value for key, value in expected.items()):
        raise ValueError("SwitchBot generation contract does not match the verified inputs")
    config = runtime_config(protocol)
    modes = extractor.find_mode_json_files(inputs / "network")
    by_band = {extractor.mode_name_from_path(path): path for path in modes}
    if len(modes) != len(by_band) or set(by_band) != set(protocol["time_bands"]):
        raise ValueError("SwitchBot time band grid does not match the protocol")
    prompts = {path.name: extractor.build_mode_user_message(path) for path in modes}
    if contract["payload"]["requests"] != prompts:
        raise ValueError("SwitchBot generation prompts differ from the verified network")
    cells = [{"run": run, "time_band": band,
              "request_sha256": digest(request_payload(config, prompts[by_band[band].name]))}
             for run in runs for band in protocol["time_bands"]]
    if read_json(generated / "generation_plan.json") != {
        "release": release["sha256"], "contract": contract["sha256"], "cells": cells,
    }:
        raise ValueError("SwitchBot saved request grid differs from the verified inputs")
    records = {run: [] for run in runs}
    for cell in cells:
        run, band = cell["run"], cell["time_band"]
        mode = by_band[band]
        group = f"run{run}_{mode.stem}"
        if (generated / "requests" / f"{group}.pending").exists():
            raise ValueError(f"Unresolved SwitchBot request: {group}")
        response = prepare_call(generated, f"{group}_attempt1", release, cell["request_sha256"],
                                context["allowed_state_ids"])
        if response is None:
            raise ValueError(f"Missing durable SwitchBot response: {group}")
        parsed = extractor.parse_pattern_records(response["processed_response"])
        checkpoint = extractor.mode_checkpoint_paths(generated, run, mode)
        if (read_json(checkpoint["records"]) != parsed
                or checkpoint["raw"].read_text(encoding="utf-8") != response["raw_response"]):
            raise ValueError(f"SwitchBot checkpoint differs from the durable response: {group}")
        records[run].append((band, parsed))
    paths = [extractor.output_path_for_run(generated, run, days, params["n_states"], params["hamming_threshold"])
             for run in runs]
    if set(paths) != set(generated.glob("llm_sequences_modes_*.json")):
        raise ValueError("SwitchBot merged run files are missing or duplicated")
    for run, path in zip(runs, paths):
        if read_json(path) != extractor.merge_unique_patterns(records[run]):
            raise ValueError(f"SwitchBot merged patterns differ from saved responses: run {run}")
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('inputs', 'verification', 'generated', 'results'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--method', choices=('llm', 'both', 'frequency'), default='llm')
    args = parser.parse_args()
    release = active_release()
    if not release or release['payload']['protocol'].get('release_scope') != 'downstream_generation':
        raise ValueError('frozen downstream release required')
    paths = validate(args.inputs, args.verification, args.generated, release)
    evaluate(output_dir=args.inputs.resolve(), results_dir=args.results.resolve(), method=args.method,
             runs=5, llm_run_paths=paths)
    print('Evaluation 10 completed using verified formal runs')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Prepare or run the isolated 154-day proposed-method generation grid."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import fcntl
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import NAME, verify_154_inputs
from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock, runtime_config, write_json
from src.behavior_pattern_mining.generation_release import active_release, digest, sha256
from src.behavior_pattern_mining.llm import pattern_extractor
from src.behavior_pattern_mining.llm.prompt_states import table_state_ids
from src.behavior_pattern_mining.llm.result_paths import ensure_model_artifact_directory, model_identity
from src.behavior_pattern_mining.llm.provenance import (
    ensure_generation_contract, formal_send_gate, generation_contract, request_payload,
)


class StopRequested(RuntimeError):
    pass


def build_plan(release, inputs, results):
    protocol = release["payload"]["protocol"]
    if protocol.get("release_scope") != "downstream_generation":
        raise ValueError("154-day generation requires a downstream release")
    preparation = verify_154_inputs(inputs, release)
    from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
    from src.behavior_pattern_mining.llm.formal_generation import validate_selection_manifest
    selection = validate_selection_manifest(preparation["selection_manifest"], release)
    validate_completion(preparation["selection_manifest"], release)
    if (preparation["n_states"], preparation["hamming_threshold"]) != (selection["K"], selection["h"]):
        raise ValueError("154-day preparation differs from the verified selection")
    table = inputs / "states.txt"
    text = table.read_text(encoding="utf-8")
    context = {"days": 154, "K": preparation["n_states"], "h": preparation["hamming_threshold"],
               "max_parse_retries": pattern_extractor.MAX_PARSE_RETRIES,
               "allowed_state_ids": table_state_ids(text) + (["その他"] if "その他\t" in text else []),
               "state_table": str(table.resolve()), "state_table_sha256": sha256(table),
               "input_preparation": str((inputs / NAME).resolve()),
               "input_preparation_sha256": sha256(inputs / NAME)}
    files = pattern_extractor.find_mode_json_files(inputs)
    prompts = {path.name: pattern_extractor.build_mode_user_message(path) for path in files}
    config = runtime_config(protocol)
    contract = generation_contract(config, prompts, context, release=release)
    cells = [{"run": run, "time_band": band,
              "request_sha256": digest(request_payload(config, prompts[f"state_transition_{band}.json"]))}
             for run in protocol["run_ids"] for band in protocol["time_bands"]]
    if len(cells) != 20 or len({(cell["run"], cell["time_band"]) for cell in cells}) != 20:
        raise ValueError("154-day request grid is incomplete or duplicated")
    plan = {"release": release["sha256"], "contract": contract["sha256"], "cells": cells}
    return preparation, contract, plan


def verify_plan(results, contract, plan, *, create):
    outputs = list(results.glob("llm_mode_records_run*/*.json"))
    outputs += list(results.glob("llm_sequences_modes_*.json"))
    outputs += list((results / "requests").glob("*"))
    ensure_generation_contract(results, contract, outputs, read_only=not create)
    path = results / "generation_plan.json"
    if create and not path.exists():
        runtime = contract["payload"]["runtime"]
        ensure_model_artifact_directory(results, model_identity(runtime["provider"], runtime["model_name"]),
                                        temperature=runtime["temperature"], region=runtime["region_name"],
                                        max_tokens=runtime["max_tokens"],
                                        extra={"artifact_kind": "proposed_method_llm_extraction"})
    if path.exists():
        if json.loads(path.read_text(encoding="utf-8")) != plan:
            raise ValueError("saved request plan differs from the prepared inputs")
    elif create:
        write_json(path, plan)
    else:
        raise ValueError("generation plan has not been prepared")
    if not (results / "generation_contract.json").is_file():
        raise ValueError("generation contract has not been prepared")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--stage", choices=("prepare", "dry-run", "run"), required=True)
    parser.add_argument("--confirm-release")
    parser.add_argument("--lock-fd", type=int)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    release = active_release()
    if not release:
        raise ValueError("a frozen generation release is required")
    inputs, results = args.inputs.resolve(), args.results.resolve()
    namespace = release["payload"]["protocol"]["protocol_id"]
    if namespace not in inputs.parts or namespace not in results.parts:
        raise ValueError("inputs and results must use the downstream release namespace")
    results.parent.mkdir(parents=True, exist_ok=True)
    lock = results.parent / "generation.lock"
    if args.lock_fd is None:
        lock_context = exclusive_lock(lock)
    else:
        if not os.path.samestat(os.fstat(args.lock_fd), lock.stat()):
            raise ValueError("generation lock does not match the results namespace")
        fcntl.flock(args.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock_context = nullcontext()
    with lock_context:
        preparation, contract, plan = build_plan(release, inputs, results)
        verify_plan(results, contract, plan, create=args.stage == "prepare")
        if args.stage != "run":
            print(json.dumps({"release": release["sha256"], "requests": len(plan["cells"]),
                              "K": preparation["n_states"], "h": preparation["hamming_threshold"],
                              "contract": contract["sha256"]}, ensure_ascii=False))
            return
        if args.confirm_release != release["sha256"] or os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1":
            raise ValueError("generation requires explicit release confirmation and API permission")
        stop_path = results.parent / "stop.request"
        def before_send():
            if stop_path.exists():
                raise StopRequested("stop requested before the next send")
        token = formal_send_gate.set(before_send)
        try:
            if args.workers > 1:
                from src.behavior_pattern_mining.llm.parallel_generation import prefetch_requests, verify_proposed_outputs
                config = runtime_config(release["payload"]["protocol"])
                verify_proposed_outputs(results, inputs, release, config, days=154,
                                        n_states=preparation["n_states"], h=preparation["hamming_threshold"])
                prefetch_requests(results, contract, plan, release, config,
                                  pattern_extractor.call_llm, workers=args.workers, mode_names=True)
            pattern_extractor.main(days=154, input_modes_dir=inputs, output_dir=results,
                                   run_ids=release["payload"]["protocol"]["run_ids"],
                                   n_states=preparation["n_states"],
                                   hamming_threshold=preparation["hamming_threshold"],
                                   dataset_name="aruba_individual",
                                   expected_model_id=release["payload"]["protocol"]["aruba"]["selection_model"])
        finally:
            formal_send_gate.reset(token)


if __name__ == "__main__":
    main()

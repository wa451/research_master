#!/usr/bin/env python3
"""Verify inputs and run SwitchBot generation without evaluation."""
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

from scripts.run_aruba_154_generation import verify_plan
from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock, runtime_config
from src.behavior_pattern_mining.evaluation.switchbot_formal_inputs import prepare_verification, reuse_verification, verify
from src.behavior_pattern_mining.generation_release import active_release, digest, sha256
from src.behavior_pattern_mining.llm import pattern_extractor
from src.behavior_pattern_mining.llm.prompt_states import table_state_ids
from src.behavior_pattern_mining.llm.provenance import formal_send_gate, generation_contract, request_payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--verification", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--stage", required=True, choices=("verify-input", "reuse-input", "prepare", "dry-run", "run"))
    parser.add_argument("--origin-release", type=Path)
    parser.add_argument("--origin-verification", type=Path)
    parser.add_argument("--confirm-release")
    parser.add_argument("--lock-fd", type=int)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    release = active_release()
    if not release or release["payload"]["protocol"].get("release_scope") != "downstream_generation":
        raise ValueError("a frozen downstream generation release is required")
    protocol = release["payload"]["protocol"]
    inputs, verification, results = (path.resolve() for path in (args.inputs, args.verification, args.results))
    if protocol["protocol_id"] not in verification.parts or protocol["protocol_id"] not in results.parts:
        raise ValueError("verification and results must use the downstream namespace")
    if args.stage == "run" and (args.confirm_release != release["sha256"] or os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1"):
        raise ValueError("generation requires explicit release confirmation and API permission")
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
        if args.stage == "verify-input":
            prepare_verification(inputs, verification, release)
            print("SwitchBot inputs verified")
            return
        if args.stage == "reuse-input":
            if args.origin_release is None or args.origin_verification is None:
                raise ValueError("reuse requires an origin release and verification record")
            reuse_verification(inputs, verification, release, args.origin_release, args.origin_verification)
            print("SwitchBot verified inputs reused")
            return
        prepared = verify(inputs, verification, release)
        params, days = prepared["parameters"], prepared["split"]["train_days"]
        table = inputs / "state_table.tsv"
        table_text = table.read_text(encoding="utf-8")
        context = {"days": days, "K": params["n_states"], "h": params["hamming_threshold"],
                   "max_parse_retries": pattern_extractor.MAX_PARSE_RETRIES,
                   "allowed_state_ids": table_state_ids(table_text) + (["その他"] if "その他\t" in table_text else []),
                   "state_table": str(table), "state_table_sha256": sha256(table),
                   "input_preparation": str(verification), "input_preparation_sha256": sha256(verification)}
        prompts = {path.name: pattern_extractor.build_mode_user_message(path)
                   for path in pattern_extractor.find_mode_json_files(inputs / "network")}
        if "その他" not in context["allowed_state_ids"] and any(
            node.get("state_id") == "その他"
            for path in pattern_extractor.find_mode_json_files(inputs / "network")
            for node in json.loads(path.read_text(encoding="utf-8")).get("nodes", [])
        ):
            context["allowed_state_ids"].append("その他")
        config = runtime_config(protocol)
        contract = generation_contract(config, prompts, context, release=release)
        cells = [{"run": run, "time_band": band,
                  "request_sha256": digest(request_payload(config, prompts[f"state_transition_{band}.json"]))}
                 for run in protocol["run_ids"] for band in protocol["time_bands"]]
        if len(cells) != 20 or len({(cell["run"], cell["time_band"]) for cell in cells}) != 20:
            raise ValueError("SwitchBot request grid is incomplete or duplicated")
        plan = {"release": release["sha256"], "contract": contract["sha256"], "cells": cells}
        verify_plan(results, contract, plan, create=args.stage == "prepare")
        if args.stage != "run":
            print(json.dumps({"release": release["sha256"], "requests": len(cells), "contract": contract["sha256"]}))
            return
        def before_send():
            if (results.parent / "stop.request").exists():
                raise RuntimeError("stop requested before the next send")
        token = formal_send_gate.set(before_send)
        try:
            if args.workers > 1:
                from src.behavior_pattern_mining.llm.parallel_generation import prefetch_requests, verify_proposed_outputs
                verify_proposed_outputs(results, inputs / "network", release, config, days=days,
                                        n_states=params["n_states"], h=params["hamming_threshold"])
                prefetch_requests(results, contract, plan, release, config, pattern_extractor.call_llm,
                                  workers=args.workers, mode_names=True)
            pattern_extractor.main(days=days, input_modes_dir=inputs / "network", output_dir=results,
                                   run_ids=protocol["run_ids"], n_states=params["n_states"],
                                   hamming_threshold=params["hamming_threshold"], dataset_name="switchbot",
                                   expected_model_id=protocol["aruba"]["selection_model"],
                                   input_preparation=verification)
        finally:
            formal_send_gate.reset(token)


if __name__ == "__main__":
    main()

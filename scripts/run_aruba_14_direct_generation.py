#!/usr/bin/env python3
"""Prepare or run the formal 14-day direct-log generation only."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import fcntl
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
from src.behavior_pattern_mining.generation_release import active_release
from src.behavior_pattern_mining.llm import direct_log_extractor
from src.behavior_pattern_mining.llm.provenance import formal_send_gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--stage", choices=("prepare", "dry-run", "run"), required=True)
    parser.add_argument("--confirm-release")
    parser.add_argument("--lock-fd", type=int)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    release = active_release()
    if not release or release["payload"]["protocol"].get("release_scope") != "downstream_generation":
        raise ValueError("a frozen downstream generation release is required")
    protocol = release["payload"]["protocol"]
    results = args.results.resolve()
    if protocol["protocol_id"] not in results.parts:
        raise ValueError("results must use the downstream release namespace")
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
        from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import selected_14_preparation
        selection, _ = selected_14_preparation(args.selection, release)
        stop_path = results.parent / "stop.request"
        def before_send():
            if stop_path.exists():
                raise RuntimeError("stop requested before the next send")
        token = formal_send_gate.set(before_send)
        try:
            direct_log_extractor.main(
                log_days=14, state_days=14, runs=5, n_states=selection["n_states"],
                hamming_threshold=selection["hamming_threshold"],
                smoothing_window_sec=5, dataset_name="aruba_individual",
                sensor_map_path=ROOT / "configs/aruba_sensor_map_individual.json",
                output_dir=results, llm_only_time_mode="split", best_condition_manifest=args.selection.resolve(),
                prepare_only=args.stage == "prepare", verify_only=args.stage == "dry-run",
                parallel_workers=args.workers if args.stage == "run" else 1,
            )
        finally:
            formal_send_gate.reset(token)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Run only the locked formal Strict generation workflow."""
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
from src.behavior_pattern_mining.llm.provenance import formal_send_gate
from scripts import run_evaluation6_strict_ablation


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
    if release["payload"]["protocol"]["protocol_id"] not in args.results.resolve().parts:
        raise ValueError("results must use the downstream release namespace")
    if args.stage == "run" and (args.confirm_release != release["sha256"] or os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1"):
        raise ValueError("generation requires explicit release confirmation and API permission")
    results = args.results.resolve()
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
        def before_send():
            if (results.parent / "stop.request").exists():
                raise RuntimeError("stop requested before the next send")
        token = formal_send_gate.set(before_send)
        original_argv = sys.argv
        try:
            sys.argv = [str(ROOT / "scripts/run_evaluation6_strict_ablation.py"),
                        "--best-condition-manifest", str(args.selection.resolve()), "--runs", "5",
                        "--formal-output-dir", str(results), "--formal-stage",
                        "verify" if args.stage == "dry-run" else args.stage, "--workers", str(args.workers)]
            if args.confirm_release:
                sys.argv += ["--confirm-release", args.confirm_release]
            run_evaluation6_strict_ablation.main()
        finally:
            sys.argv = original_argv
            formal_send_gate.reset(token)


if __name__ == "__main__":
    main()

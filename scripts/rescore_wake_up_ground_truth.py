#!/usr/bin/env python3
"""Offline-only score runner and preservation audit for the Wake-up GT repair.

No generator is accepted. Network connections, subprocesses, and repository
writes outside the separate reassessment directory are rejected at runtime.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / "results/wake_up_gt_reassessment_20261005"
SCORERS = {
    "evaluate_7_parameter_sensitivity_adl_interpretation.py",
    "evaluate_6_compare_adl_interpretation_set.py",
    "evaluate_6_strict_ablation.py",
    "evaluate_adl_correspondence.py",
    "evaluate_8_frequency_stratified_adl_consistency.py",
}


def _inside(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def guard(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"}:
        raise RuntimeError(f"Offline-only reassessment rejected {event}")
    paths = []
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(char in mode for char in "wax+")) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        ):
            paths = [args[0]]
    elif event in {"os.remove", "os.rmdir", "os.rename"}:
        paths = list(args[:2] if event == "os.rename" else args[:1])
    elif event == "os.mkdir" and not Path(args[0]).is_dir():
        paths = [args[0]]
    for value in paths:
        path = Path(os.fsdecode(value)).resolve()
        from scripts.audit_support.artifact_aliases import artifact_aliases
        protected = _inside(path, ROOT.resolve()) or any(_inside(path, alias.resolve()) for alias in artifact_aliases(ROOT))
        if protected and not _inside(path, DESTINATION.resolve()):
            raise RuntimeError(f"Reassessment cannot change protected repository file: {path}")


def protected_inventory():
    files = []
    for name in ("results", "output", "picture", "state", "prompts", "configs", "artifacts"):
        files.extend(path for path in (ROOT / name).rglob("*") if path.is_file()
                     and not _inside(path, DESTINATION) and "__pycache__" not in path.parts)
    files.extend([ROOT / "new_labeled_data/aruba.txt", ROOT / "experiment_config.py"])
    for name in ("llm", "states", "data", "network", "visualization"):
        files.extend((ROOT / "src/behavior_pattern_mining" / name).rglob("*.py"))
    result = {}
    for path in sorted(set(files)):
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        result[path.relative_to(ROOT).as_posix()] = {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}
    return result


def inventory_digest(inventory):
    return hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()


def run_score_only(script, values):
    if script.name != "evaluate_adl_correspondence.py":
        runpy.run_path(str(script), run_name="__main__")
        return
    # Eval5 normally generates missing deterministic baseline patterns. Require
    # all original patterns/caches before entering that CLI; no fallback runs.
    namespace = runpy.run_path(str(script))
    globals_ = namespace["main"].__globals__
    args = namespace["parse_args"]()
    if not args.no_auto_generate_baselines or not args.use_baseline_cache:
        raise ValueError("Eval5 offline scoring requires --no-auto-generate-baselines --use-baseline-cache")
    for path in namespace["method_paths_from_args"](args).values():
        if not path.is_file():
            raise FileNotFoundError(f"Saved Eval5 pattern is required: {path}")
    if args.train_start_date is None or args.train_end_date is None:
        raise ValueError("Explicit original Eval5 train boundaries are required for cache validation")
    period = tuple(namespace["parse_optional_datetime"](date) for date in (args.train_start_date, args.train_end_date))
    for kind, enabled, methods in (
        ("fp_growth", args.enable_fp_growth_baseline, namespace["FP_GROWTH_METHODS"]),
        ("transition_probability", args.enable_transition_baseline, [namespace["TRANSITION_METHOD"]]),
    ):
        if enabled:
            for method in methods:
                path = namespace["baseline_cache_path"](args, method, kind, period)
                if not path.is_file():
                    raise FileNotFoundError(f"Saved Eval5 baseline cache is required: {path}")

    def reject_generation(*args, **kwargs):
        raise RuntimeError("Pattern generation is forbidden during offline GT scoring")

    for name in ("build_fp_growth_baseline_patterns", "build_transition_probability_baseline_patterns",
                 "ensure_baseline_pattern_files"):
        globals_[name] = reject_generation
    namespace["main"]()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify", "score"))
    parser.add_argument("--model", choices=("gpt-5.6-sol", "claude-fable-5"), default="gpt-5.6-sol")
    parser.add_argument("scorer_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.addaudithook(guard)
    DESTINATION.mkdir(parents=True, exist_ok=True)
    baseline = DESTINATION / "protected_inventory_before.json"
    if args.action == "capture":
        if baseline.exists():
            raise FileExistsError("Preservation baseline already exists; never replace it.")
        inventory = protected_inventory()
        baseline.write_text(json.dumps(inventory, sort_keys=True), encoding="utf-8")
        print(f"Preserved baseline: {len(inventory)} files; {inventory_digest(inventory)}", flush=True)
        return
    if not baseline.exists():
        raise FileNotFoundError("Capture a preservation baseline first.")
    if args.action == "verify":
        before = json.loads(baseline.read_text(encoding="utf-8"))
        after = protected_inventory()
        changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
        evidence = {"files_before": len(before), "files_after": len(after), "bytes_before": sum(v["bytes"] for v in before.values()),
                    "before_sha256": inventory_digest(before), "after_sha256": inventory_digest(after),
                    "changed_files": changed, "api_calls": 0, "network_and_subprocess_guard": True}
        (DESTINATION / "preservation_check.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(evidence, ensure_ascii=False), flush=True)
        if changed:
            raise RuntimeError("Protected files changed")
        return
    values = args.scorer_args
    if values and values[0] == "--":
        values = values[1:]
    if not values or values[0] not in SCORERS:
        raise ValueError("Only the five existing score-only CLIs are accepted")
    if "--output-dir" not in values:
        raise ValueError("A separate --output-dir is required")
    output = Path(values[values.index("--output-dir") + 1]).resolve()
    if not _inside(output, DESTINATION) or output.exists():
        raise ValueError("The score destination must be new and inside the reassessment directory")
    if values[0] != "evaluate_7_parameter_sensitivity_adl_interpretation.py":
        gate_path = DESTINATION / "eval7_gate.json"
        if not gate_path.exists() or not json.loads(gate_path.read_text())["best_condition_unchanged"]:
            raise RuntimeError("Evaluation 7 must confirm an unchanged best condition first")
    os.environ["LLM_PROVIDER"] = "bedrock"
    os.environ["BEDROCK_MODEL_ID"] = {"gpt-5.6-sol": "us.openai.gpt-5.6-sol", "claude-fable-5": "us.anthropic.claude-fable-5"}[args.model]
    sys.path.insert(0, str(ROOT))
    command = values.copy()
    sys.argv = [str(ROOT / "scripts" / values[0]), *values[1:]]
    run_score_only(Path(sys.argv[0]), values)
    (output / "offline_command.json").write_text(json.dumps({"model": args.model, "argv": command, "api_calls": 0,
                                                              "network_and_subprocess_guard": True}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

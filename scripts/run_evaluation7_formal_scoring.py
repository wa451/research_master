#!/usr/bin/env python3
"""Prepare or execute formal Evaluation 7 scoring using a frozen generation release."""
from __future__ import annotations

import argparse
import fcntl
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.evaluation.evaluation7_formal import (
    MODEL, condition_name, conditions, data_root, exclusive_lock, protocol_of, verify_release, verify_saved,
)
from src.behavior_pattern_mining.generation_release import read_json
from src.behavior_pattern_mining.llm.formal_generation import require_formal_completion


def paths(directory):
    release, plan = verify_release(directory)
    status = read_json(directory / "batch_status.json")
    if (status.get("release") != release["sha256"] or status.get("model") != MODEL
            or status.get("generation_complete") is not True or status.get("processing_complete") is not True):
        raise ValueError("評価7の全560要求が正常完了していません。")
    verify_saved(directory, release, plan)
    protocol = protocol_of(release)
    base = data_root(directory, release)
    for k, h in conditions(protocol):
        result = base / "results" / condition_name(k, h)
        require_formal_completion(release, {"proposed": (result, "proposed")},
                                  protocol["run_ids"], expected_model=MODEL)
    source = directory / "source"
    model_results = source / "results" / "gpt-6.2-sol"
    model_output = source / "output" / "gpt-6.2-sol"
    namespace = protocol["protocol_id"]
    canonical_results = model_results / namespace
    canonical_output = model_output / namespace
    output = canonical_results / "7_param_search_14d_5runs_individual_holdout"
    return release, base, canonical_results, canonical_output, output


def link_checked(link, target):
    if link.is_symlink():
        if link.resolve() != target.resolve():
            raise ValueError(f"既存リンクの参照先が異なります: {link}")
    elif link.exists():
        raise ValueError(f"既存ファイルがあるためリンクできません: {link}")
    else:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target, target_is_directory=True)


def prepare(directory):
    directory = Path(directory).resolve()
    with exclusive_lock(directory.parent / "generation.lock"), exclusive_lock(directory / "run.lock"):
        release, base, results, output_root, output = paths(directory)
        if results.is_symlink():
            if results.resolve() != (base / "results").resolve():
                raise ValueError("既存の結果リンクが生成releaseと一致しません。")
            results.unlink()
        results.mkdir(parents=True, exist_ok=True)
        output_root.mkdir(parents=True, exist_ok=True)
        for k, h in conditions(protocol_of(release)):
            name = condition_name(k, h)
            link_checked(results / name, base / "results" / name)
            link_checked(output_root / f"6_adl_evaluation_{name}", base / "inputs" / name)
        return command(directory, release, results, output_root, output), output


def command(directory, release, results, output_root, output, *, saved=False):
    namespace = protocol_of(release)["protocol_id"]
    patterns = str(results / "aruba_individual_{n_states}_{hamming_threshold}_{days}days" /
                   "llm_sequences_modes_{n_states}_{hamming_threshold}_{days}days_{run}.json")
    series_name = "aruba_individual_{n_states}_{hamming_threshold}_{days}days"
    if not saved:
        series_name = "6_adl_evaluation_" + series_name
    series = str(output_root / series_name /
                 "state_series.csv")
    return [sys.executable, "-I", "-B", "-u", str(directory / "source/scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py"),
            "--n-states-list", "10", "15", "20", "25", "30", "35", "40",
            "--hamming-thresholds", "0", "1", "2", "3",
            "--days", "14", "--runs", "5", "--dataset", "aruba",
            "--sensor-representation", "individual", "--split-mode", "holdout", "--generation-days", "14",
            "--validation-start-day", "15", "--validation-end-day", "154",
            "--test-start-day", "155", "--test-end-day", "220",
            "--label-mode", "nine", "--match-mode", "exact", "--selection-metric", "mean_multilabel_f1",
            "--min-overlap-ratio-for-true-label", "0.1",
            "--artifact-namespace", namespace, "--patterns-template", patterns,
            "--state-series-template", series, "--labeled-casas", str(ROOT / "new_labeled_data/aruba.txt"),
            "--output-dir", str(output)]


def environment(directory):
    env = {key: value for key, value in os.environ.items() if not key.startswith(("BPM_", "BEDROCK_", "PYTHON"))}
    env.update(LLM_PROVIDER="bedrock", BEDROCK_MODEL_ID=MODEL, AWS_REGION="us-east-2",
               BPM_ALLOW_EXTERNAL_API="0", BPM_GENERATION_RELEASE=str(directory / "freeze_manifest.json"),
               AWS_EC2_METADATA_DISABLED="true")
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--lock-fd", type=int)
    args = parser.parse_args()
    directory = args.release.resolve()
    if args.lock_fd is not None:
        if not os.path.samestat(os.fstat(args.lock_fd), (directory / "scoring.lock").stat()):
            raise ValueError("評価ロックが一致しません。")
        fcntl.flock(args.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    argv, output = prepare(directory)
    print("Formal scoring output:", output, flush=True)
    print("Command:", subprocess.list2cmdline(argv), flush=True)
    if not args.execute:
        print("Preparation complete. No scoring or API call performed.")
        return
    with exclusive_lock(directory.parent / "generation.lock"), exclusive_lock(directory / "run.lock"):
        release, _ = verify_release(directory)
        verify_saved(directory, release, read_json(data_root(directory, release) / "generation_plan.json"))
        if output.exists() and any(output.iterdir()):
            raise FileExistsError(f"評価出力がすでにあります: {output}")
        completed = subprocess.run(argv, cwd=directory / "source", env=environment(directory), check=False)
        if completed.returncode:
            raise SystemExit(completed.returncode)


if __name__ == "__main__":
    main()

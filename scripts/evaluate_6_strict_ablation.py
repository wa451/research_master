#!/usr/bin/env python3
"""Score Evaluation 6 Strict Ablation artifacts using only paired completed runs."""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from experiment_config import DATASET_NAME, current_model_output_root, current_model_results_root
from src.behavior_pattern_mining.evaluation.adl import (
    load_state_series_csv,
    parse_labeled_casas_intervals,
)
from src.behavior_pattern_mining.evaluation.period_splits import clip_intervals, resolve_split
from src.behavior_pattern_mining.evaluation.strict_ablation import (
    ABLATION_FACTOR,
    COMPARISON_TYPE,
    completed_run_ids,
    load_strict_condition,
    selection_manifest_provenance,
    strict_ablation_paths,
)


def _load_full_scorer():
    path = ROOT_DIR / "scripts" / "evaluate_6_compare_adl_interpretation_set.py"
    spec = importlib.util.spec_from_file_location("evaluation6_full_scorer", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--best-condition-manifest", required=True, type=Path)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--labeled-casas", type=Path, default=ROOT_DIR / "new_labeled_data" / f"{DATASET_NAME}.txt")
    parser.add_argument("--wake-window-minutes", type=float, default=30.0)
    parser.add_argument("--label-mode", choices=("nine", "legacy10"), default="nine")
    parser.add_argument("--output-dir", type=Path, default=None, help="Separate score-only destination; never changes saved pattern artifacts.")
    from src.behavior_pattern_mining.evaluation.period_splits import add_saved_casas_end_argument
    add_saved_casas_end_argument(parser)
    parser.add_argument("--saved-strict-dir", type=Path, help="Read both methods from a frozen downstream Strict generation directory.")
    parser.add_argument("--n-states", type=int, default=None, help="Validation-only override; must match the manifest.")
    parser.add_argument("--hamming-threshold", type=int, default=None, help="Validation-only override; must match the manifest.")
    return parser.parse_args()


def _write_rows(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_ground_truth(args: argparse.Namespace):
    """Use source annotations, never a stale primary-category CSV cache."""
    return parse_labeled_casas_intervals(
        args.labeled_casas, wake_window_minutes=args.wake_window_minutes,
        wake_definition="legacy-30m" if getattr(args, "label_mode", "nine") == "legacy10" else "event",
    )


def verify_saved_strict_runs(paths, release):
    from scripts.run_evaluation6_strict_ablation import _verify_formal_band
    from src.behavior_pattern_mining.evaluation.evaluation7_formal import runtime_config
    from src.behavior_pattern_mining.evaluation.strict_ablation import postprocess_strict_records
    from src.behavior_pattern_mining.generation_release import read_json

    protocol = release["payload"]["protocol"]
    config = runtime_config(protocol)
    for directory in (paths.proposed_dir, paths.llm_only_dir):
        contract = read_json(directory / "generation_contract.json")
        prompts = contract["payload"]["requests"]
        if set(prompts) != set(protocol["time_bands"]):
            raise ValueError("Strict prompt grid differs from the frozen time bands")
        runs = protocol["run_ids"]
        if {path.name for path in directory.glob("run_*.json") if path.stem[4:].isdigit()} != {
            f"run_{run}.json" for run in runs
        }:
            raise ValueError("Strict merged run grid is missing or duplicated")
        for run in runs:
            metadata = read_json(directory / f"run_{run}_metadata.json")
            normalized = []
            for entry in metadata["time_bands"]:
                band = entry["time_band"]
                _verify_formal_band(directory, run, band, prompts[band], config, release, contract, entry)
                normalized.extend(read_json(entry["normalized_output_path"]))
            if read_json(directory / f"run_{run}.json") != postprocess_strict_records(normalized):
                raise ValueError(f"Strict merged run {run} differs from durable responses")


def main() -> None:
    args = parse_args()
    from src.behavior_pattern_mining.evaluation.adl_set_policy import validate_selection_policy
    validate_selection_policy(json.loads(args.best_condition_manifest.read_text()),args)
    condition = load_strict_condition(args.best_condition_manifest)
    if args.runs < 1:
        raise ValueError("--runs must be >= 1")
    if args.n_states is not None and args.n_states != condition.n_states:
        raise ValueError("--n-states conflicts with --best-condition-manifest")
    if args.hamming_threshold is not None and args.hamming_threshold != condition.hamming_threshold:
        raise ValueError("--hamming-threshold conflicts with --best-condition-manifest")
    paths = strict_ablation_paths(
        project_root=ROOT_DIR, results_root=current_model_results_root(), output_root=current_model_output_root(),
        dataset=DATASET_NAME, condition=condition,
    )
    from src.behavior_pattern_mining.generation_release import active_release
    from src.behavior_pattern_mining.llm.formal_generation import require_formal_completion, validate_evaluation_args, validate_selection_manifest
    formal_release = active_release()
    saved_strict = getattr(args, "saved_strict_dir", None)
    end_policy = getattr(args, "end_policy", "observed")
    if end_policy != "observed" and saved_strict is None:
        raise ValueError("Calendar reference requires saved Strict scoring")
    if saved_strict is not None:
        from dataclasses import replace
        from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import selected_14_preparation

        if not formal_release or formal_release["payload"]["protocol"].get("release_scope") != "downstream_generation":
            raise ValueError("Saved Strict scoring requires a frozen downstream release")
        if args.output_dir is None or args.output_dir.exists() and any(args.output_dir.iterdir()):
            raise ValueError("Saved Strict scoring requires a fresh output directory")
        _, prepared = selected_14_preparation(args.best_condition_manifest, formal_release)
        saved = saved_strict.resolve()
        paths = replace(paths, root=saved, proposed_dir=saved / "proposed",
                        llm_only_dir=saved / "llm_only", state_series=Path(prepared["state_series"]))
        args.labeled_casas = Path(prepared["source"])
    if not paths.state_series.exists():
        raise FileNotFoundError(f"state series is missing: {paths.state_series}")
    requested = list(range(1, args.runs + 1))
    if formal_release:
        validate_evaluation_args(args, formal_release)
        validate_selection_manifest(args.best_condition_manifest, formal_release)
        from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
        validate_completion(args.best_condition_manifest, formal_release)
        from src.behavior_pattern_mining.evaluation.evaluation6_completion import validate_upstream_14
        validate_upstream_14(formal_release, args.best_condition_manifest, paths.state_series, { "proposed": (paths.proposed_dir, "strict"), "direct": (paths.llm_only_dir, "strict") }, "strict", args.labeled_casas)
        from src.behavior_pattern_mining.evaluation.evaluation6_completion import validate_generation_conditions
        validate_generation_conditions(args.best_condition_manifest, "strict", {
            "proposed": (paths.proposed_dir, "strict"),
            "direct": (paths.llm_only_dir, "strict"),
        })
        require_formal_completion(formal_release, {
            "proposed": (paths.proposed_dir, "strict"),
            "direct": (paths.llm_only_dir, "strict"),
        }, requested, expected_model=formal_release["payload"]["protocol"]["models"][0])
        if saved_strict is not None:
            verify_saved_strict_runs(paths, formal_release)
    proposed_successful = completed_run_ids(paths.proposed_dir, requested)
    llm_only_successful = completed_run_ids(paths.llm_only_dir, requested)
    common_runs = sorted(set(proposed_successful) & set(llm_only_successful))
    if not common_runs:
        raise RuntimeError("strict ablation has no common completed runs")

    scorer = _load_full_scorer()
    state_intervals = load_state_series_csv(paths.state_series)
    # Old cached primary categories can encode unconditional Wake-up. Rebuild
    # only evaluation truth from the source annotations, not state/pattern data.
    adl_intervals = load_ground_truth(args)
    from src.behavior_pattern_mining.evaluation.wakeup_output import WakeupEvaluation
    wakeup_evaluation=WakeupEvaluation(adl_intervals,args.labeled_casas)
    split = resolve_split(
        [*state_intervals, *adl_intervals], split_mode="holdout", generation_days=condition.generation_days,
        validation_start_day=condition.validation_start_day, validation_end_day=condition.validation_end_day,
        test_start_day=condition.test_start_day, test_end_day=condition.test_end_day,
    )
    start, end = split.scoring_period("test")
    from src.behavior_pattern_mining.evaluation.period_splits import (
        saved_casas_scoring_window, validate_scoring_inputs,
    )
    window_metadata = {}
    if saved_strict is not None:
        end, window_metadata = saved_casas_scoring_window(
            state_intervals, adl_intervals, start, split.day_boundary(split.test_end_day + 1),
            args.labeled_casas, policy=end_policy,
        )
    else:
        validate_scoring_inputs(state_intervals, adl_intervals, start, end)
    scorer_args = argparse.Namespace(
        match_mode="exact", max_skip_duration_minutes=1.0, min_overlap_ratio_for_true_label=0.10,
        no_overlap_label="Ambiguous", missing_pred_label="Ambiguous", unknown_pred_label="Other",
        label_mode=args.label_mode,
    )
    run_rows: list[dict] = []
    paired_rows: list[dict] = []
    detail_rows: list[dict] = []
    scoring_states = clip_intervals(state_intervals, start, end)
    scoring_truth = clip_intervals(adl_intervals, start, end)
    for run_id in common_runs:
        per_method: dict[str, dict] = {}
        for method, directory in (("proposed_strict", paths.proposed_dir), ("llm_only_strict", paths.llm_only_dir)):
            detail, summary = scorer.evaluate_method(
                method=method, patterns_path=directory / f"run_{run_id}.json",
                state_intervals=scoring_states,
                adl_intervals=scoring_truth, args=scorer_args,
                wakeup_evaluation=wakeup_evaluation,
                event_metadata=dict(run=run_id,period_start=start,period_end=end),
            )
            summary = {"run": run_id, **summary}
            run_rows.append(summary)
            detail_rows.extend([{"run": run_id, **row} for row in detail])
            per_method[method] = summary
        paired_rows.append({
            "run": run_id, "method": "paired_difference",
            "proposed_minus_llm_only_multilabel_f1": (
                per_method["proposed_strict"]["mean_multilabel_f1"]
                - per_method["llm_only_strict"]["mean_multilabel_f1"]
            ),
        })
    metric_rows = [row for row in run_rows if row["method"] != "paired_difference"]
    summary_rows = scorer.summarize_runs(metric_rows)
    output_dir = args.output_dir or paths.root / "evaluation"
    if formal_release and (output_dir / "evaluation6_completion.json").exists():
        raise FileExistsError("formal Evaluation 6 output is already complete")
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_rows(output_dir / "evaluation6_strict_ablation_by_run.csv", metric_rows)
    _write_rows(output_dir / "evaluation6_strict_ablation_paired_f1.csv", paired_rows)
    _write_rows(output_dir / "evaluation6_strict_ablation_summary.csv", summary_rows)
    _write_rows(output_dir / "evaluation6_strict_ablation_details.csv", detail_rows)
    payload = {
        **window_metadata,
        "comparison_type": COMPARISON_TYPE,
        "ablation_factor": ABLATION_FACTOR,
        "best_condition_manifest": str(args.best_condition_manifest),
        "selection_manifest": selection_manifest_provenance(args.best_condition_manifest),
        "requested_runs": requested,
        "successful_runs": {"proposed": proposed_successful, "llm_only": llm_only_successful},
        "common_completed_runs": common_runs,
        "generation_days": condition.generation_days,
        "validation_start_day": condition.validation_start_day,
        "validation_end_day": condition.validation_end_day,
        "test_start_day": condition.test_start_day,
        "test_end_day": condition.test_end_day,
        "n_states": condition.n_states,
        "hamming_threshold": condition.hamming_threshold,
        "sensor_representation": condition.sensor_representation,
        "state_series": str(paths.state_series),
        "adl_intervals": str(args.labeled_casas),
        "wake_window_minutes": args.wake_window_minutes,
        "wakeup_event_evaluation": wakeup_evaluation.write(output_dir),
        "scoring_label_mode": args.label_mode,
        "wakeup_definition": "main-sleep-event-v1" if args.label_mode == "nine" else "legacy-30m",
        "methods": {row["method"]: row for row in summary_rows},
    }
    (output_dir / "evaluation6_strict_ablation_summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if formal_release and end_policy == "observed":
        from src.behavior_pattern_mining.evaluation.evaluation6_completion import write_completion
        write_completion(output_dir, formal_release, args.best_condition_manifest, "strict", {
            "proposed": (paths.proposed_dir, "strict"),
            "direct": (paths.llm_only_dir, "strict"),
        }, metric_rows, paths.state_series, args.labeled_casas, scoring_window=window_metadata or None)
    print(f"Strict ablation evaluation saved to: {output_dir}")


if __name__ == "__main__":
    main()

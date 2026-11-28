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
    if not paths.state_series.exists():
        raise FileNotFoundError(f"state series is missing: {paths.state_series}")
    requested = list(range(1, args.runs + 1))
    from src.behavior_pattern_mining.generation_release import active_release
    from src.behavior_pattern_mining.llm.formal_generation import require_formal_completion, validate_evaluation_args, validate_selection_manifest
    formal_release = active_release()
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
        }, requested)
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
    from src.behavior_pattern_mining.evaluation.period_splits import validate_scoring_inputs
    validate_scoring_inputs(state_intervals, adl_intervals, start, end)
    scorer_args = argparse.Namespace(
        match_mode="exact", max_skip_duration_minutes=1.0, min_overlap_ratio_for_true_label=0.10,
        no_overlap_label="Ambiguous", missing_pred_label="Ambiguous", unknown_pred_label="Other",
        label_mode=args.label_mode,
    )
    run_rows: list[dict] = []
    paired_rows: list[dict] = []
    detail_rows: list[dict] = []
    for run_id in common_runs:
        per_method: dict[str, dict] = {}
        for method, directory in (("proposed_strict", paths.proposed_dir), ("llm_only_strict", paths.llm_only_dir)):
            detail, summary = scorer.evaluate_method(
                method=method, patterns_path=directory / f"run_{run_id}.json",
                state_intervals=clip_intervals(state_intervals, start, end),
                adl_intervals=clip_intervals(adl_intervals, start, end), args=scorer_args,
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
    if formal_release:
        from src.behavior_pattern_mining.evaluation.evaluation6_completion import write_completion
        write_completion(output_dir, formal_release, args.best_condition_manifest, "strict", {
            "proposed": (paths.proposed_dir, "strict"),
            "direct": (paths.llm_only_dir, "strict"),
        }, metric_rows, paths.state_series, args.labeled_casas)
    print(f"Strict ablation evaluation saved to: {output_dir}")


if __name__ == "__main__":
    main()

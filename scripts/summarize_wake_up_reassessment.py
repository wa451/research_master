#!/usr/bin/env python3
"""Compare original and separate offline Wake-up GT scores without generation."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.rescore_wake_up_ground_truth import DESTINATION, guard

MODELS = ("gpt-5.6-sol", "claude-fable-5")
EVAL7 = "7_param_search_14d_5runs_individual_holdout"
FULL = "6_adl_match_individual_holdout_test_direct_time_split"
STRICT = "6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation"
QUALITY = "5_pattern_quality_individual_fixed"
METRICS = ("mean_multilabel_precision", "mean_multilabel_recall", "mean_multilabel_f1", "mean_jaccard")


def read_rows(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write_rows(path, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def merge_eval7():
    """Recombine independent K partitions using the original eval7 aggregators."""
    import os
    os.environ["LLM_PROVIDER"] = "bedrock"
    os.environ["BEDROCK_MODEL_ID"] = "us.openai.gpt-5.6-sol"
    from scripts import evaluate_7_parameter_sensitivity_adl_interpretation as scorer
    from src.behavior_pattern_mining.evaluation.adl import load_state_series_csv
    from src.behavior_pattern_mining.evaluation.period_splits import resolve_split
    sys.argv = ["eval7-merge", "--output-dir", str(DESTINATION / "gpt-5.6-sol/eval7"),
                "--patterns-template", "results/gpt-5.6-sol/aruba_individual_{n_states}_{hamming_threshold}_{days}days/llm_sequences_modes_{n_states}_{hamming_threshold}_{days}days_{run}.json",
                "--state-series-template", "output/gpt-5.6-sol/6_adl_evaluation_aruba_individual_{n_states}_{hamming_threshold}_{days}days/state_series.csv"]
    args = scorer.parse_args()
    if args.output_dir.exists():
        raise FileExistsError("Never replace a completed merged result")
    details, runs, metadata = [], [], []
    for k in args.n_states_list:
        directory = DESTINATION / f"gpt-5.6-sol/eval7_parts/K{k}"
        payload = json.loads((directory / "evaluation7_summary.json").read_text())
        if payload["skipped_conditions"] or payload["skipped_runs"] or payload["model"]["result_name"] != "gpt-5.6-sol":
            raise ValueError("Partial/mixed-model condition partitions cannot be merged")
        if payload["n_states_list"] != [k] or payload["hamming_thresholds"] != args.hamming_thresholds or payload["runs_requested"] != 5:
            raise ValueError("Condition partition differs from the original grid")
        metadata.append(payload)
        details.extend(read_rows(directory / "evaluation7_pattern_set_details.csv"))
        runs.extend(read_rows(directory / "evaluation7_condition_summary_by_run.csv"))
    if len(runs) != 140 or len({(row["condition_id"], row["run"]) for row in runs}) != 140:
        raise ValueError("All 28 conditions × five unique runs are required")
    labels, source = scorer.load_truth_intervals(args)
    states = load_state_series_csv(scorer.resolve_state_series_path(args, 10, 0))
    split = resolve_split([*states, *labels], split_mode=args.split_mode, generation_days=args.generation_days,
                          validation_start_day=args.validation_start_day, validation_end_day=args.validation_end_day,
                          test_start_day=args.test_start_day, test_end_day=args.test_end_day)
    split_metadata = {**split.metadata("validation"), "sensor_representation": args.sensor_representation}
    for payload in metadata:
        if any(payload[key] != value for key, value in split_metadata.items()):
            raise ValueError("Scoring periods differ across partitions")
    conditions = [{**split_metadata, **row} for row in scorer.condition_summary_from_runs(runs, args.selection_metric)]
    result = {"adl_source": source, "condition_pairs": [(k,h) for k in args.n_states_list for h in args.hamming_thresholds],
              "detail_rows": details, "run_summary_rows": runs, "condition_summary_rows": conditions,
              "pred_label_rows": [{**split_metadata, **row} for row in scorer.condition_label_rows(details, "pred_adl_labels", "pred_label")],
              "true_label_rows": [{**split_metadata, **row} for row in scorer.condition_label_rows(details, "true_adl_labels", "true_label")],
              "time_band_rows": [{**split_metadata, **row} for row in scorer.condition_time_band_rows(details)],
              "best_condition": conditions[0], "skipped_conditions": [], "skipped_runs": [], "split": split}
    scorer.write_outputs(args, result)
    write_json(args.output_dir / "offline_command.json", {"action": "merge-seven-K-partitions", "api_calls": 0,
                                                         "aggregation": "original condition_summary_from_runs / condition_label_rows / condition_time_band_rows / write_outputs"})
    print("Merged 28 conditions × five runs using unchanged original aggregation")


def gate():
    before = read_rows(ROOT / "results/gpt-5.6-sol" / EVAL7 / "evaluation7_condition_summary.csv")
    after = read_rows(DESTINATION / "gpt-5.6-sol/eval7/evaluation7_condition_summary.csv")
    if len(before) != 28 or len(after) != 28 or any(int(row["num_runs"]) != 5 for row in after):
        raise ValueError("The gate requires all original 28 conditions and five runs each")
    old_best, new_best = before[0], after[0]
    if {row["condition_id"] for row in before} != {row["condition_id"] for row in after}:
        raise ValueError("Condition sets changed")
    ranks = {row["condition_id"]: row for row in after}
    comparisons = [{"condition_id": row["condition_id"], "old_rank": int(row["rank"]),
                    "new_rank": int(ranks[row["condition_id"]]["rank"]),
                    "old_f1": float(row["mean_multilabel_f1"]),
                    "new_f1": float(ranks[row["condition_id"]]["mean_multilabel_f1"]),
                    "delta_f1": float(ranks[row["condition_id"]]["mean_multilabel_f1"]) - float(row["mean_multilabel_f1"])}
                   for row in before]
    result = {"source_model": "gpt-5.6-sol", "fable_parameter_search": "not_saved_do_not_generate",
              "old_best": old_best, "new_best": new_best,
              "best_condition_unchanged": old_best["condition_id"] == new_best["condition_id"],
              "ranking_changed": any(row["old_rank"] != row["new_rank"] for row in comparisons),
              "conditions": comparisons, "original_manifest_propagated_or_overwritten": False}
    write_json(DESTINATION / "eval7_gate.json", result)
    write_rows(DESTINATION / "eval7_rank_comparison.csv", comparisons)
    print(json.dumps({k: result[k] for k in ("best_condition_unchanged", "ranking_changed")}, ensure_ascii=False))
    print("old best", old_best["condition_id"], old_best["mean_multilabel_f1"])
    print("new best", new_best["condition_id"], new_best["mean_multilabel_f1"])
    return result


def compare_tables(before, after, keys, tag):
    old = {tuple(row[key] for key in keys): row for row in read_rows(before)}
    new = {tuple(row[key] for key in keys): row for row in read_rows(after)}
    output = []
    for identity in sorted(set(old) | set(new)):
        a, b = old.get(identity, {}), new.get(identity, {})
        for field in sorted(set(a) | set(b)):
            if not field.startswith(("mean_", "std_", "conditional_", "end_to_end_", "weighted_", "num_", "avg_")) and field not in (
                "useful_non_redundant_pattern_rate", "fragmentation_rate", "contextless_useless_rate", "rank"):
                continue
            try:
                av = float(a[field]) if a.get(field) not in (None, "") else None
                bv = float(b[field]) if b.get(field) not in (None, "") else None
            except ValueError:
                continue
            if av is None and bv is None:
                continue
            output.append({"table": tag, **dict(zip(keys, identity)), "metric": field,
                           "before": av, "after": bv, "delta": bv-av if av is not None and bv is not None else None,
                           "row_status": "both" if a and b else "before_only" if a else "after_only"})
    return output


def binary_label_rows(rows, tag, status):
    output = []
    for method in sorted({row["method"] for row in rows}):
        eligible = [row for row in rows if row["method"] == method
                    and row["occurrence_status"] == "matched" and row["truth_status"] == "defined"]
        for label in ("Wake-up", "Toileting", "Hygiene"):
            tp = fp = fn = 0
            for row in eligible:
                truth = set(row["true_adl_labels"].split(";"))
                pred = set(row["pred_adl_labels"].split(";")) if row["prediction_status"] == "valid" else set()
                tp += label in truth and label in pred
                fp += label not in truth and label in pred
                fn += label in truth and label not in pred
            output.append({"evaluation": tag, "status": status, "method": method, "label": label,
                           "eligible_records": len(eligible), "tp": tp, "fp": fp, "fn": fn,
                           "precision": tp/(tp+fp) if tp+fp else None,
                           "recall": tp/(tp+fn) if tp+fn else None,
                           "f1": 2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
                           "jaccard": tp/(tp+fp+fn) if tp+fp+fn else None})
    return output


def strict_group_tables(directory):
    from src.behavior_pattern_mining.evaluation.adl_interpretation_set import aggregate_by_label, aggregate_by_time_band
    rows = read_rows(directory / "evaluation6_strict_ablation_details.csv")
    time_rows, label_rows = [], []
    for method in sorted({row["method"] for row in rows}):
        details = [row for row in rows if row["method"] == method]
        time_rows.extend({"method": method, **row} for row in aggregate_by_time_band(details))
        label_rows.extend({"method": method, **row} for row in aggregate_by_label(details, "true_adl_labels", "true_label"))
    return time_rows, label_rows


def report():
    selection = json.loads((DESTINATION / "eval7_gate.json").read_text())
    if selection["best_condition_unchanged"]:
        required = ("eval5/evaluation5_summary_by_method.csv", "eval6_full/evaluation6_method_comparison.csv",
                    "eval6_strict/evaluation6_strict_ablation_summary.csv",
                    "eval8/fixed/evaluation8_by_frequency_band_by_method.csv",
                    "eval8/tertile/evaluation8_by_frequency_band_by_method.csv")
        for model in MODELS:
            for name in required:
                if not (DESTINATION / model / name).is_file():
                    raise FileNotFoundError(f"A complete reassessment requires {model}/{name}")
    comparisons, label_scores, main = [], [], []
    old7 = ROOT / "results/gpt-5.6-sol" / EVAL7
    new7 = DESTINATION / "gpt-5.6-sol/eval7"
    for name, keys in (("condition_summary", ["condition_id"]), ("by_true_label", ["condition_id", "label"]),
                       ("by_time_band", ["condition_id", "time_band"])):
        comparisons.extend(compare_tables(old7 / f"evaluation7_{name}.csv", new7 / f"evaluation7_{name}.csv", keys, "Sol/eval7/" + name))
    for model in MODELS:
        for track, original, filename in (("full", FULL, "evaluation6_method_comparison.csv"),
                                          ("strict", STRICT, "evaluation6_strict_ablation_summary.csv")):
            old, new = ROOT / "results" / model / original, DESTINATION / model / f"eval6_{track}"
            if not (new / filename).exists():
                continue
            comparisons.extend(compare_tables(old / filename, new / filename, ["method"], f"{model}/eval6_{track}"))
            methods_before, methods_after = {}, {}
            for state, directory, target in (("before", old, methods_before), ("after", new, methods_after)):
                for row in read_rows(directory / filename):
                    target[row["method"]] = {key: float(row[key]) for key in (*METRICS, "std_multilabel_f1", "num_runs")}
                    main.append({"model": model, "track": track, "status": state, "method": row["method"], **target[row["method"]]})
                detail = "evaluation6_pattern_set_details_by_method.csv" if track == "full" else "evaluation6_strict_ablation_details.csv"
                label_scores.extend(binary_label_rows(read_rows(directory / detail), f"{model}/eval6_{track}", state))
            p = "proposed" if track == "full" else "proposed_strict"
            d = "direct_log_baseline" if track == "full" else "llm_only_strict"
            main.append({"model": model, "track": track, "status": "delta_before_after", "method": "proposed_minus_llm_only",
                         "before": methods_before[p]["mean_multilabel_f1"]-methods_before[d]["mean_multilabel_f1"],
                         "after": methods_after[p]["mean_multilabel_f1"]-methods_after[d]["mean_multilabel_f1"]})
            if track == "full":
                for suffix, keys in (("by_true_label_by_method", ["method", "true_label"]), ("by_time_band_by_method", ["method", "time_band"])):
                    comparisons.extend(compare_tables(old / f"evaluation6_{suffix}.csv", new / f"evaluation6_{suffix}.csv", keys, f"{model}/full/{suffix}"))
            else:
                for suffix, index, keys in (("by_time_band", 0, ["method", "time_band"]), ("by_true_label", 1, ["method", "true_label"])):
                    old_path, new_path = new / (suffix+"_before.csv"), new / (suffix+"_after.csv")
                    write_rows(old_path, strict_group_tables(old)[index])
                    write_rows(new_path, strict_group_tables(new)[index])
                    comparisons.extend(compare_tables(old_path, new_path, keys, f"{model}/strict/{suffix}"))
                for state, directory in (("before", old), ("after", new)):
                    deltas = [float(row["proposed_minus_llm_only_multilabel_f1"]) for row in read_rows(directory / "evaluation6_strict_ablation_paired_f1.csv")]
                    main.append({"model": model, "track": "strict", "status": state, "method": "paired_delta_f1",
                                 "mean": statistics.mean(deltas), "sd": statistics.stdev(deltas), "runs": len(deltas)})
        for name, original, filename, keys in (("eval5", QUALITY, "evaluation5_summary_by_method.csv", ["method"]),
                ("eval8/fixed", "8_vs_llm_own_id_fixed/fixed", "evaluation8_by_frequency_band_by_method.csv", ["method", "frequency_band"]),
                ("eval8/tertile", "8_vs_llm_own_id_fixed/tertile", "evaluation8_by_frequency_band_by_method.csv", ["method", "frequency_band"])):
            new = DESTINATION / model / name / filename
            if new.exists():
                comparisons.extend(compare_tables(ROOT / "results" / model / original / filename, new, keys, f"{model}/{name}"))
    write_rows(DESTINATION / "metric_comparison.csv", comparisons)
    write_rows(DESTINATION / "label_binary_comparison.csv", label_scores)
    write_rows(DESTINATION / "main_results.csv", main)
    from collections import Counter
    from src.behavior_pattern_mining.evaluation.adl import parse_labeled_casas_intervals, adl_category_set_for_label
    intervals = parse_labeled_casas_intervals(ROOT / "new_labeled_data/aruba.txt")
    old_sets = {"Bed_to_Toilet": {"Wake-up", "Toileting"}, "Bathroom": {"Wake-up", "Hygiene"},
                "Personal_Hygiene": {"Wake-up", "Hygiene"}, "Bathing": {"Wake-up", "Hygiene"}}
    truth_audit = {"source": "new_labeled_data/aruba.txt", "raw_interval_count": len(intervals),
                   "wake_window_minutes": 30, "new_clock_filter": False,
                   "changed_interval_sets": sum(set(adl_category_set_for_label(row.raw_label, row.adl_category)) != old_sets[row.raw_label]
                                                for row in intervals if row.raw_label in old_sets),
                   "activities": {label: {"interval_count": sum(row.raw_label == label for row in intervals),
                                          "primary_categories": dict(Counter(row.adl_category for row in intervals if row.raw_label == label))}
                                  for label in (*old_sets, "Meal_Preparation")}}
    write_json(DESTINATION / "ground_truth_audit.json", truth_audit)
    sources = [path for path in DESTINATION.rglob("*.csv") if path.name not in ("metric_comparison.csv", "main_results.csv", "label_binary_comparison.csv")]
    summary = {"eval7": selection, "main_results": main,
               "classification": {"eval5": "A", "eval6_full": "A", "eval6_strict": "A", "eval7_sol": "A",
                                  "eval7_fable": "A_but_missing_grid_C_if_generated_do_not_run", "eval8": "A", "eval9": "B", "eval10": "B"},
               "label_score_definition": "Binary one-vs-rest P/R/F1/Jaccard pooled across completed runs, matched and truth-defined records only; invalid/missing predictions are empty; no-support denominators are null. Different from mean pattern-set F1.",
               "time_band_and_true_label_tables": "Existing pooled pattern-set metrics, not binary category detection scores.",
               "source_csv_sha256": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sources},
               "api_calls": 0, "pattern_generation": False, "stn_boundary_issue_fixed": False}
    summary["ground_truth_audit"] = truth_audit
    summary["numeric_comparison_count"] = len(comparisons)
    # A defined-to-undefined metric transition is a change too, not delta zero.
    summary["changed_numeric_comparisons"] = [row for row in comparisons if row["before"] != row["after"]]
    label_before = {(row["evaluation"], row["method"], row["label"]): row for row in label_scores if row["status"] == "before"}
    label_after = {(row["evaluation"], row["method"], row["label"]): row for row in label_scores if row["status"] == "after"}
    summary["binary_label_comparison_count"] = len(set(label_before) | set(label_after))
    summary["changed_binary_label_comparisons"] = [key for key in set(label_before) | set(label_after)
                                                   if {k: v for k, v in label_before.get(key, {}).items() if k != "status"}
                                                   != {k: v for k, v in label_after.get(key, {}).items() if k != "status"}]
    write_json(DESTINATION / "comparison_summary.json", summary)
    print(json.dumps({"comparisons": len(comparisons), "changed": len(summary["changed_numeric_comparisons"]),
                      "changed_interval_sets": truth_audit["changed_interval_sets"]}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("merge-eval7", "gate", "report"))
    args = parser.parse_args()
    sys.addaudithook(guard)
    if args.action == "merge-eval7":
        merge_eval7()
    elif args.action == "gate":
        gate()
    else:
        report()


if __name__ == "__main__":
    main()

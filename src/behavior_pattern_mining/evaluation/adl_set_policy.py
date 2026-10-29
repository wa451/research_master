"""Keep interval ADLs, Wake-up point events and legacy sensitivity separate."""

from dataclasses import replace

from src.behavior_pattern_mining.evaluation.adl import adl_category_for_label
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import evaluate_interpretation_sets


def evaluate_adl_sets(patterns, occurrences, adl_intervals, min_overlap_ratio_for_true_label,
                      no_overlap_label=None, *, label_mode="nine"):
    if label_mode not in ("nine", "legacy10"):
        raise ValueError("event10 integration is undefined; use nine plus independent event metrics")
    if label_mode == "nine":
        patterns = [replace(p, pred_adl_labels=tuple(x for x in p.pred_adl_labels if x != "Wake-up"),
                            raw_pred_adl_labels=tuple(x for x in p.raw_pred_adl_labels if x != "Wake-up"))
                    for p in patterns]
        # Strip stale primary Wake-up categories even when a saved GT CSV is read.
        adl_intervals = [replace(a, adl_category=adl_category_for_label(a.raw_label))
                         if a.adl_category == "Wake-up" else a for a in adl_intervals
                         if a.raw_label.strip().casefold() not in {"wake-up", "wake_up", "wakeup", "wake up"}]
    details, summary = evaluate_interpretation_sets(patterns, occurrences, adl_intervals,
        min_overlap_ratio_for_true_label, no_overlap_label)
    if label_mode == "nine":
        for row in details:
            if "Wake-up" in row["true_adl_labels"].split(";"):
                raise ValueError("Wake-up point events cannot enter interval-overlap truth")
    return details, summary


def validate_selection_policy(payload, args):
    """Old manifests remain readable; explicit new scoring contracts must agree."""
    requested={"scoring_label_mode":getattr(args,"label_mode","nine"),
               "min_overlap_ratio_for_true_label":getattr(args,"min_overlap_ratio_for_true_label",0.10),
               "match_mode":getattr(args,"match_mode","exact")}
    for key,value in requested.items():
        if key in payload and payload[key]!=value:
            raise ValueError(f"{key} conflicts with Evaluation 7 selection policy: {payload[key]!r} != {value!r}")

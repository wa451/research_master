"""Offline statistics over frozen scores; no scoring or generation imports."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict

METRICS = {
    "precision": "multilabel_precision", "recall": "multilabel_recall",
    "f1": "multilabel_f1", "jaccard": "jaccard", "exact_match": "exact_set_match",
}
BANDS = ("Low", "Middle", "High")


def number(value, *, unit_interval=False):
    if value is None or value in ("", "N/A"):
        return None
    result = float(value)
    if not math.isfinite(result) or (unit_interval and not 0 <= result <= 1):
        raise ValueError(f"Invalid numeric value: {value!r}")
    return result


def mean_sd(values, *, unit_interval=False):
    values = [number(v, unit_interval=unit_interval) for v in values]
    valid = [v for v in values if v is not None]
    return {
        "mean": statistics.fmean(valid) if valid else None,
        "sd": statistics.stdev(valid) if len(valid) > 1 else None,
        "num_valid_runs": len(valid), "num_na_runs": len(values) - len(valid),
    }


def require_equal(actual, expected, context):
    """Explicit assertions also remain active under python -O."""
    a, b = number(actual), number(expected)
    if (a is None) != (b is None) or (
        a is not None and not math.isclose(a, b, abs_tol=1e-12, rel_tol=1e-10)
    ):
        raise AssertionError(f"Summary mismatch {context}: {actual!r} != {expected!r}")


def unique_rows(rows, keys):
    result = {}
    for row in rows:
        key = tuple(str(row[k]) for k in keys)
        if key in result:
            raise ValueError(f"Duplicate row {key}")
        result[key] = row
    return result


def require_model(metadata, model):
    if metadata.get("model", {}).get("result_name") != model:
        raise ValueError(f"Model identity mismatch: expected {model}")


def completed_metadata(metadata, model, method, run):
    require_model(metadata, model)
    if metadata.get("method") != method or metadata.get("run_id") != run:
        raise ValueError("Strict run/method identity mismatch")
    if metadata.get("status") != "complete":
        return False
    bands = unique_rows(metadata["time_bands"], ("time_band",))
    if set(bands) != {(b,) for b in ("Morning", "Daytime", "Night", "Midnight")}:
        raise ValueError("Completed Strict run lacks four time bands")
    if any(b["status"] != "success" for b in bands.values()):
        raise ValueError("Completed Strict run has unsuccessful band")
    return True


def paired_differences(rows, successful_runs):
    methods = ("proposed_strict", "llm_only_strict")
    if set(r["method"] for r in rows) != set(methods):
        raise ValueError("Unexpected Strict methods")
    indexed = unique_rows(rows, ("method", "run"))
    common = sorted(set(successful_runs["proposed"]) & set(successful_runs["llm_only"]))
    if not common:
        raise ValueError("No common completed runs")
    paired = []
    for run in common:
        scores = []
        for method in methods:
            if (method, str(run)) not in indexed:
                raise ValueError(f"Missing completed score: {method}/{run}")
            score = number(indexed[method, str(run)]["mean_multilabel_f1"], unit_interval=True)
            if score is None:
                raise ValueError("Completed Strict score is N/A")
            scores.append(score)
        paired.append({"run": run, "proposed_f1": scores[0], "llm_only_f1": scores[1],
                       "delta_f1": scores[0] - scores[1]})
    return paired


def paired_summary(paired):
    from scipy.stats import t

    values = [r["delta_f1"] for r in paired]
    stats = mean_sd(values)
    n = stats["num_valid_runs"]
    if n == 0 or stats["num_na_runs"]:
        raise ValueError("Paired differences must be nonempty and finite")
    margin = float(t.ppf(0.975, n - 1)) * stats["sd"] / math.sqrt(n) if n > 1 else None
    return {
        "delta_f1_mean": stats["mean"], "delta_f1_sd": stats["sd"],
        "delta_f1_min": min(values), "delta_f1_max": max(values),
        "all_runs_positive": all(v > 0 for v in values), "num_common_runs": n,
        "delta_f1_ci95_low": stats["mean"] - margin if margin is not None else None,
        "delta_f1_ci95_high": stats["mean"] + margin if margin is not None else None,
        "ci_method": "exploratory two-sided Student-t paired-run interval (df=n-1)",
    }


def verify_tertiles(details):
    """Verify saved assignments without modifying them or occurrence counts."""
    unique_rows(details, ("method", "run", "eval_pattern_id"))
    groups = defaultdict(list)
    for row in details:
        count = number(row["num_occurrences"])
        if count is None or count < 0 or not count.is_integer():
            raise ValueError("Invalid occurrence count")
        require_equal(count, row["num_occurrences_corrected"], "corrected count")
        if int(row["fallback_used"]) != 0:
            raise ValueError("Sequence fallback is not an accepted source")
        groups[row["method"], str(row["run"])].append(row)
    for records in groups.values():
        ordered = sorted(records, key=lambda r: (
            float(r["num_occurrences"]), str(r.get("eval_pattern_id") or r.get("pattern_id") or ""),
            str(r.get("group_pattern_id") or ""), str(r.get("sequence") or ""),
            str(r.get("time_band") or ""), str(r.get("run") or ""),
        ))
        base, remainder = divmod(len(ordered), 3)
        expected = [b for i, b in enumerate(BANDS) for _ in range(base + (i < remainder))]
        if [r["frequency_band"] for r in ordered] != expected:
            raise ValueError("Saved within-method/run tertiles do not match stable assignment")


def frequency_run_statistics(records):
    """Aggregate stored end-to-end scores, never reinterpret labels or occurrences."""
    if not records:
        raise ValueError("Use explicit missing-band handling, not a fabricated zero score")
    eligible = [r for r in records if int(r["is_end_to_end_evaluable"])]
    matched = sum(r["occurrence_status"] == "matched" for r in records)
    defined = sum(r["truth_status"] == "defined" for r in records)
    if defined > matched:
        raise ValueError("Truth coverage exceeds occurrence-matched denominator")
    result = {
        "num_patterns": len(records), "occurrence_coverage": matched / len(records),
        # Preserve the existing coverage convention when matched=0 (not a new ADL score).
        "truth_coverage": defined / matched if matched else 0.0,
        "min_occurrences": min(float(r["num_occurrences"]) for r in records),
        "max_occurrences": max(float(r["num_occurrences"]) for r in records),
    }
    for metric in ("multilabel_precision", "multilabel_recall", "multilabel_f1"):
        values = [number(r[f"end_to_end_{metric}"], unit_interval=True) for r in eligible]
        if any(v is None for v in values):
            raise ValueError("Eligible record has undefined stored ADL score")
        for r, value in zip(eligible, values):
            require_equal(value, r[metric], f"end-to-end alias {metric}")
        result[f"mean_{metric}"] = statistics.fmean(values) if values else None
    weight = sum(float(r["num_occurrences"]) for r in eligible)
    result["weighted_multilabel_f1"] = (
        sum(float(r["end_to_end_multilabel_f1"]) * float(r["num_occurrences"]) for r in eligible) / weight
        if weight else None
    )
    return result

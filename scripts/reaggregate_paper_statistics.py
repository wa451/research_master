#!/usr/bin/env python3
"""Build new paper tables from frozen Eval6/8 scores, strictly offline."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.behavior_pattern_mining.evaluation.saved_result_statistics import (
    BANDS, METRICS, completed_metadata, frequency_run_statistics, mean_sd,
    paired_differences, paired_summary, require_equal, require_model, unique_rows,
    verify_tertiles,
)

MODELS = ("gpt-5.6-sol", "claude-fable-5")
RUNS = [1, 2, 3, 4, 5]
FULL_METHODS = ("direct_log_baseline", "proposed")
FREQUENCY_METRICS = {
    "pattern_count": "num_patterns", "occurrence_coverage": "occurrence_coverage",
    "truth_coverage": "truth_coverage", "precision": "mean_multilabel_precision",
    "recall": "mean_multilabel_recall", "f1": "mean_multilabel_f1",
    "weighted_f1": "weighted_multilabel_f1",
}
METHOD_NAMES = {"direct_log_baseline": "LLM-only", "proposed": "Proposed",
                "llm_only_strict": "LLM-only-strict", "proposed_strict": "Proposed-strict"}
NOTES = {
    "aggregation": "Equal-weight run means; sample SD (ddof=1), not pooled patterns. N/A excluded, never zero-imputed; SD is N/A when n<2.",
    "score_scope": "Saved end-to-end ADL set consistency; no_occurrence=0; matched/no_adl_overlap excluded; no scorer or ADL logic changes.",
    "ci": "Exploratory two-sided Student-t interval of run-index-paired F1 differences: mean +/- t(0.975,n-1)*SD/sqrt(n). No bootstrap, no multiplicity correction. Assumes approximately normal, independent run differences; n=5 cannot establish these assumptions.",
    "pairing": "Only common completed runs. Matching run indices are not common random seeds or matched episodes/participants. CI describes generation-run variability on one fixed dataset, not population/generalization uncertainty or a causal input-representation effect in Full.",
    "frequency_stratification": "within-method frequency stratification: tertiles independently assigned within each method x run. Proposed Low and LLM-only Low are NOT the same absolute frequency range. Stable ID ordering splits ties; ranges can overlap.",
    "frequency_period": "Saved own-ID deduplicated counts use the full 220-day state series; ADL scores/coverage use Eval6 holdout test (Days 155-220). This is a post-hoc descriptive analysis, not test-only frequency or prospective evaluation.",
    "coverage": "Occurrence coverage = test-matched patterns / all patterns in band; truth coverage = truth-defined patterns / test-matched patterns (legacy 0 when denominator=0). Neither measures recall of all real-world activities.",
    "weighted_f1": "Within each run/band: sum(saved pattern F1 * corrected occurrence count) / sum(eligible corrected counts); exclude truth-undefined records, N/A if positive weight absent. Then equal-weight mean across valid runs, not a harmonic mean of aggregate P/R.",
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Sources:
    def __init__(self, root):
        self.root = root
        self.hashes = {}

    def path(self, path):
        path = Path(path)
        return path if path.is_absolute() else self.root / path

    def remember(self, path):
        from scripts.audit_support.artifact_aliases import canonical_artifact_path
        path = canonical_artifact_path(self.root,self.path(path))
        digest = sha256(path)
        key = str(path.relative_to(self.root))
        if key in self.hashes and self.hashes[key] != digest:
            raise AssertionError(f"Input changed during aggregation: {key}")
        self.hashes[key] = digest
        return path

    def json(self, path):
        return json.loads(self.remember(path).read_text(encoding="utf-8"))

    def csv(self, path):
        with self.remember(path).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def verify(self):
        for path, digest in self.hashes.items():
            if sha256(self.root / path) != digest:
                raise AssertionError(f"Input changed: {path}")


def require_condition(metadata, *, full=False):
    expected = {"n_states": 10, "hamming_threshold": 2}
    if full:
        expected.update(generation_days=14, validation_start_day=15, validation_end_day=154,
                        test_start_day=155, test_end_day=220, sensor_representation="individual")
    for key, value in expected.items():
        if metadata.get(key) != value:
            raise ValueError(f"Frozen condition mismatch: {key}")


def eval6_table(model, track, rows, methods, runs, summaries):
    indexed = unique_rows(rows, ("method", "run"))
    expected = {(m, str(r)) for m in methods for r in runs}
    if set(indexed) != expected:
        raise ValueError(f"{model}/{track}: missing/unexpected runs or methods")
    result = []
    for method in methods:
        selected = [indexed[method, str(r)] for r in runs]
        row = {"model": model, "track": track, "method": METHOD_NAMES[method],
               "num_runs": len(runs), "run_ids": ";".join(map(str, runs))}
        for short, metric in METRICS.items():
            for r in selected:
                require_equal(r[f"mean_{metric}"], r[f"end_to_end_mean_{metric}"], "end-to-end alias")
            stats = mean_sd([r[f"mean_{metric}"] for r in selected], unit_interval=True)
            if stats["num_na_runs"]:
                raise ValueError(f"Unexpected N/A in completed Eval6: {model}/{method}/{metric}")
            for summary in summaries:
                require_equal(len(runs), summary[method]["num_runs"], "summary run count")
                require_equal(stats["mean"], summary[method][f"mean_{metric}"], f"{track}/{method}/{metric}/mean")
                require_equal(stats["sd"], summary[method][f"std_{metric}"], f"{track}/{method}/{metric}/SD")
            row.update({f"{short}_{k}": v for k, v in stats.items()})
        result.append(row)
    return result


def frequency_table(sources, directory, model, metadata):
    require_model(metadata, model)
    require_condition(metadata)
    if (metadata["tertile_scope"] != "independent_within_method_and_run"
            or metadata["frequency_band_mode"] != "tertile_by_num_occurrences"
            or metadata["analysis_scope"] != "comparison_14days"
            or metadata["runs_evaluated"] != RUNS
            or not metadata["occurrence_weight_validation"]["all_passed"]):
        raise ValueError("Unexpected Eval8 contract or failed occurrence audit")
    details = sources.csv(directory / "evaluation8_frequency_band_details.csv")
    verify_tertiles(details)
    saved_runs = unique_rows(sources.csv(directory / "evaluation8_by_frequency_band_by_run.csv"),
                             ("method", "run", "frequency_band"))
    json_runs = unique_rows(metadata["by_run_frequency_band"], ("method", "run", "frequency_band"))
    csv_summary = unique_rows(sources.csv(directory / "evaluation8_by_frequency_band_by_method.csv"),
                              ("method", "frequency_band"))
    json_summary = unique_rows(metadata["by_method_frequency_band"], ("method", "frequency_band"))
    full_details = unique_rows(sources.csv(metadata["evaluation6_details"]), ("method", "run", "eval_pattern_id"))
    groups = defaultdict(list)
    for record in details:
        original = full_details[record["method"], record["run"], record["eval_pattern_id"]]
        for key in ("sequence", "time_band", "occurrence_status", "truth_status", "prediction_status",
                    "is_metric_evaluable", "is_end_to_end_evaluable", "pred_adl_labels", "true_adl_labels"):
            if record[key] != original[key]:
                raise ValueError(f"Eval8 versus Full frozen record mismatch: {key}")
        for metric in METRICS.values():
            require_equal(record[f"end_to_end_{metric}"], original[f"end_to_end_{metric}"], "Eval8 versus Full score")
        groups[record["method"], record["run"], record["frequency_band"]].append(record)
    if len(details) != len(full_details):
        raise ValueError("Eval8 versus Full record count mismatch")
    expected = {(m, str(r), b) for m in FULL_METHODS for r in RUNS for b in BANDS}
    # This frozen candidate requires all 5 runs and all three nonempty tertiles.
    # Missing rows are not silently zero-filled or interpreted as N/A metrics.
    if set(groups) != expected or set(saved_runs) != expected or set(json_runs) != expected:
        raise ValueError("Eval8 missing/unexpected method, run or frequency band")
    for validation in metadata["occurrence_weight_validation"]["by_method_run"]:
        records = [r for r in details if r["method"] == validation["method"] and int(r["run"]) == validation["run"]]
        count = sum(float(r["num_occurrences"]) for r in records)
        for field in ("num_occurrences_corrected", "occurrence_weight_sum", "unique_physical_occurrence_total"):
            require_equal(count, validation[field], f"Eval8 occurrence audit/{field}")
    recomputed = {}
    for key, records in groups.items():
        recomputed[key] = frequency_run_statistics(records)
        for column, value in recomputed[key].items():
            for original in (saved_runs[key], json_runs[key]):
                require_equal(value, original[column], f"Eval8 {key}/{column}")
    result = []
    for method in FULL_METHODS:
        for band in BANDS:
            selected = [recomputed[method, str(r), band] for r in RUNS]
            row = {"model": model, "method": METHOD_NAMES[method], "frequency_band": band,
                   "num_runs": len(RUNS), "run_ids": ";".join(map(str, RUNS)),
                   "stratification": "within-method frequency stratification"}
            for short, column in FREQUENCY_METRICS.items():
                stats = mean_sd([r[column] for r in selected], unit_interval=short != "pattern_count")
                sd_column = f"std_{column.removeprefix('mean_')}"
                for original in (csv_summary[method, band], json_summary[method, band]):
                    require_equal(original["num_runs"], 5, "Eval8 run count")
                    require_equal(original["num_runs_with_patterns"], 5, "Eval8 nonempty runs")
                    require_equal(stats["mean"], original[column], f"Eval8 {method}/{band}/{column}/mean")
                    require_equal(stats["sd"], original[sd_column], f"Eval8 {method}/{band}/{column}/SD")
                row.update({f"{short}_{k}": v for k, v in stats.items()})
            row["min_occurrences"] = min(r["min_occurrences"] for r in selected)
            row["max_occurrences"] = max(r["max_occurrences"] for r in selected)
            for original in (csv_summary[method, band], json_summary[method, band]):
                for col in ("min_occurrences", "max_occurrences"):
                    require_equal(row[col], original[col], f"Eval8 {col}")
            result.append(row)
    return result


def aggregate(root, source_root):
    sources = Sources(root)
    for path in ("scripts/reaggregate_paper_statistics.py",
                 "src/behavior_pattern_mining/evaluation/saved_result_statistics.py"):
        sources.remember(path)
    # Protect previously published source tables as well as all actually used inputs.
    for manifest, key in (("results/wake_up_gt_reassessment_20261005/comparison_summary.json", "source_csv_sha256"),
                          ("docs/research/main_ja_update_2026-10-05_sources.json", "sources")):
        for path, digest in sources.json(manifest)[key].items():
            if sha256(sources.remember(path)) != digest:
                raise AssertionError(f"Previously frozen source has changed: {path}")
    full, strict, paired_rows, frequency, cross = [], [], [], [], []
    audit = {}
    for model in MODELS:
        base = source_root / model
        fd, sd, ed = base / "eval6_full", base / "eval6_strict", base / "eval8/tertile"
        fm = sources.json(fd / "evaluation6_comparison_summary.json")
        require_model(fm, model)
        require_condition(fm, full=True)
        if fm["skipped_runs"] or fm["runs_requested"] != 5 or fm["split_mode"] != "holdout":
            raise ValueError("Full candidate requires all five holdout runs")
        for key, directory, template in (
            ("patterns_proposed", f"aruba_individual_10_2_14days", "llm_sequences_modes_10_2_14days_{run}.json"),
            ("patterns_direct", "llm_direct_aruba_individual_10_2_14days_time_split", "{run}.json"),
        ):
            expected = root / "results" / model / directory
            if sources.path(fm[key]).resolve() != (expected / template.format(run=1)).resolve():
                raise ValueError("Full pattern provenance differs from frozen model/condition")
            for run in RUNS:
                sources.remember(expected / template.format(run=run))
        fr = sources.csv(fd / "evaluation6_method_comparison_by_run.csv")
        json_runs = unique_rows(fm["method_runs"], ("method", "run"))
        if set(json_runs) != set(unique_rows(fr, ("method", "run"))):
            raise ValueError("Full CSV/JSON run identities disagree")
        for row in fr:
            for metric in METRICS.values():
                require_equal(row[f"mean_{metric}"], json_runs[row["method"], row["run"]][f"mean_{metric}"], "Full CSV/JSON run score")
        full.extend(eval6_table(model, "Full", fr, FULL_METHODS, RUNS, [
            {r["method"]: r for r in sources.csv(fd / "evaluation6_method_comparison.csv")}, fm["methods"],
        ]))
        sm = sources.json(sd / "evaluation6_strict_ablation_summary.json")
        require_condition(sm, full=True)
        if sources.path(sm["state_series"]).resolve() != sources.path(fm["state_series"]).resolve():
            raise ValueError("Strict versus Full state-series model/condition mismatch")
        artifact_root = root / "results" / model / "6_strict_ablation/aruba_individual_10_2_14days_holdout_test"
        manifest = sources.json(artifact_root / "manifest.json")
        require_model(manifest, model)
        require_condition(manifest, full=True)
        if sm["requested_runs"] != RUNS:
            raise ValueError("Unexpected Strict requested run IDs")
        successful = {}
        for method in ("proposed", "llm_only"):
            successful[method] = []
            for run in RUNS:
                meta = artifact_root / method / f"run_{run}_metadata.json"
                pattern = artifact_root / method / f"run_{run}.json"
                if not meta.exists() or not pattern.exists():
                    continue
                record = sources.json(meta)
                require_condition(record, full=True)
                sources.remember(pattern)
                if completed_metadata(record, model, method, run):
                    successful[method].append(run)
        if successful != sm["successful_runs"]:
            raise ValueError("Strict completion metadata disagrees with saved scoring summary")
        sr = sources.csv(sd / "evaluation6_strict_ablation_by_run.csv")
        paired = paired_differences(sr, successful)
        common = [r["run"] for r in paired]
        if common != sm["common_completed_runs"]:
            raise ValueError("Strict common-run summary mismatch")
        saved_paired = unique_rows(sources.csv(sd / "evaluation6_strict_ablation_paired_f1.csv"), ("run",))
        if set(saved_paired) != {(str(r),) for r in common}:
            raise ValueError("Strict paired source has missing/extra runs")
        for r in paired:
            require_equal(r["delta_f1"], saved_paired[str(r["run"]),]["proposed_minus_llm_only_multilabel_f1"], "paired delta")
        paired_rows.extend({"model": model, **r} for r in paired)
        strict_methods = ("llm_only_strict", "proposed_strict")
        selected = [r for r in sr if int(r["run"]) in common]
        st = eval6_table(model, "Strict", selected, strict_methods, common, [
            {r["method"]: r for r in sources.csv(sd / "evaluation6_strict_ablation_summary.csv")}, sm["methods"],
        ])
        delta = paired_summary(paired)
        strict.extend({**r, **delta} for r in st)
        em = sources.json(ed / "evaluation8_summary.json")
        if sources.path(em["evaluation6_details"]).resolve() != (fd / "evaluation6_pattern_set_details_by_method.csv").resolve():
            raise ValueError("Eval8 source is not corresponding model's Full scores")
        frequency.extend(frequency_table(sources, ed, model, em))
        for track, rows in (("Full", full[-2:]), ("Strict", st)):
            llm, proposed = rows
            cross.append({"model": model, "track": track, "num_runs": llm["num_runs"],
                          "llm_only_f1_mean": llm["f1_mean"], "llm_only_f1_sd": llm["f1_sd"],
                          "proposed_f1_mean": proposed["f1_mean"], "proposed_f1_sd": proposed["f1_sd"],
                          "delta_f1_mean": proposed["f1_mean"] - llm["f1_mean"]})
        audit[model] = {"full_runs": RUNS, "strict_successful_runs": successful,
                        "strict_common_completed_runs": common,
                        "strict_missing_runs": {k: sorted(set(RUNS) - set(v)) for k, v in successful.items()},
                        "strict_paired_statistics": delta, "eval8_runs": em["runs_evaluated"],
                        "summary_recalculation_assertions": "passed (CSV and JSON)",
                        "condition": {k: fm[k] for k in ("n_states", "hamming_threshold", "sensor_representation")}}
    sources.verify()
    return {"table_eval6_full_final": full, "table_eval6_strict_final": strict,
            "table_eval8_frequency_final": frequency, "table_cross_model_improvement": cross,
            "eval6_strict_paired_differences": paired_rows}, {"models": audit, "notes": NOTES,
            "input_sha256": sources.hashes, "source_hash_verification": "passed"}, sources


def fmt(value):
    return "N/A" if value is None else f"{value:.3f}"


def mean_cell(row, metric):
    return f"{fmt(row[metric + '_mean'])} ± {fmt(row[metric + '_sd'])}"


def markdown_table(title, headers, rows, notes):
    return "\n".join([f"# {title}", "", "| " + " | ".join(headers) + " |",
                      "| " + " | ".join("---" for _ in headers) + " |",
                      *("| " + " | ".join(map(str, row)) + " |" for row in rows), "", *notes, ""])


def render_table(name, rows):
    if name == "table_eval8_frequency_final":
        headers = ["Model", "Method", "Band", "n", "Patterns/run", "Occurrence coverage", "Truth coverage", "P", "R", "F1", "Weighted F1", "Count range"]
        values = [[r["model"], r["method"], r["frequency_band"], r["num_runs"],
                   *(mean_cell(r, m) for m in FREQUENCY_METRICS),
                   f"{r['min_occurrences']:g}–{r['max_occurrences']:g}"] for r in rows]
        notes = list(NOTES.values())
    elif name == "table_cross_model_improvement":
        headers = ["Model", "Track", "n", "LLM-only F1", "Proposed F1", "ΔF1"]
        values = [[r["model"], r["track"], r["num_runs"], mean_cell(r, "llm_only_f1"),
                   mean_cell(r, "proposed_f1"), fmt(r["delta_f1_mean"])] for r in rows]
        notes = [NOTES[k] for k in ("aggregation", "score_scope", "pairing")]
    else:
        headers = ["Model", "Method", "n", "P", "R", "F1", "Jaccard", "Exact Match"]
        values = [[r["model"], r["method"], r["num_runs"], *(mean_cell(r, m) for m in METRICS)] for r in rows]
        notes = [NOTES[k] for k in ("aggregation", "score_scope")]
        if "strict" in name:
            headers += ["Paired ΔF1", "min–max", "All positive", "Exploratory 95% CI"]
            for cells, r in zip(values, rows):
                cells.extend([mean_cell(r, "delta_f1"), f"{fmt(r['delta_f1_min'])}–{fmt(r['delta_f1_max'])}",
                              str(r["all_runs_positive"]), f"[{fmt(r['delta_f1_ci95_low'])}, {fmt(r['delta_f1_ci95_high'])}]"])
            notes += [NOTES["ci"], NOTES["pairing"], "Paired Δ columns describe the method pair and are repeated on both method rows."]
    return markdown_table(name, headers, values, [n + "\n" for n in notes])


def write_outputs(output, tables, metadata):
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in tables.items():
        with (output / f"{name}.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        if name.startswith("table_"):
            with (output / f"{name}.md").open("x", encoding="utf-8") as stream:
                stream.write(render_table(name, rows))
    metadata["output_sha256"] = {p.name: sha256(p) for p in sorted(output.iterdir())}
    with (output / "summary_metadata.json").open("x", encoding="utf-8") as stream:
        json.dump(metadata, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def install_offline_guard(output):
    audit = {"api_calls": 0, "network_or_process_attempts": 0, "external_write_attempts": 0,
             "network_and_subprocess_blocked": True, "writes_restricted_to_new_output": True}

    def hook(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.sendmsg",
                     "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork"}:
            audit["network_or_process_attempts"] += 1
            raise RuntimeError(f"Offline-only aggregation blocked {event}")
        if event == "open":
            path, mode, flags = args
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and (not isinstance(path, (str, bytes, os.PathLike))
                            or not Path(os.fsdecode(path)).resolve().is_relative_to(output)):
                audit["external_write_attempts"] += 1
                raise RuntimeError("Cannot write outside new output directory")
        if event in {"os.remove", "os.rmdir", "os.rename"}:
            raise RuntimeError(f"Destructive operation forbidden: {event}")

    sys.addaudithook(hook)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT / "results/wake_up_gt_reassessment_20261005")
    parser.add_argument("--output-dir", type=Path, required=True, help="Must not exist; old results are never overwritten.")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists():
        raise FileExistsError(f"Output must be new: {output}")
    audit = install_offline_guard(output)
    tables, metadata, sources = aggregate(ROOT, args.source_root.resolve())
    metadata["offline_audit"] = audit
    metadata["software"] = {"python": sys.version.split()[0], "scipy": sys.modules["scipy"].__version__}
    write_outputs(output, tables, metadata)
    sources.verify()
    print(json.dumps({"output": str(output), "offline_audit": audit, "models": metadata["models"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

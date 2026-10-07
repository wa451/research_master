#!/usr/bin/env python3
"""Reaggregate saved Evaluation 5 sufficient statistics; never generate patterns.

Checks saved pattern identities and comparison opportunities against the detail
rows. ADL matches/containment decisions and all unrelated scores remain frozen.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.evaluate_adl_correspondence import aggregate_run_summaries
from src.behavior_pattern_mining.evaluation.adl_correspondence import (
    is_contiguous_subsequence, load_method_patterns, parse_sequence,
    write_pattern_groundedness_outputs,
)
from src.behavior_pattern_mining.evaluation.pattern_quality_semantics import (
    FRAGMENTATION_DEFINITION, fragmentation_fields,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reaggregate(source: Path, output: Path, *, root: Path = ROOT) -> dict:
    if output.exists():
        raise FileExistsError(f"Output must be new: {output}")
    summary_path = source / "evaluation5_summary.json"
    details_path = source / "evaluation5_pattern_details.csv"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    with details_path.open(encoding="utf-8", newline="") as handle:
        details = list(csv.DictReader(handle))
    sources = {str(p.resolve()): sha256(p) for p in source.iterdir() if p.is_file()}
    grouped = defaultdict(list)
    for row in details:
        grouped[(int(row.get("run", 1)), row["method"])].append(row)

    runs = summary["summary_by_method_by_run"]
    keys = [(int(row["run"]), row["method"]) for row in runs]
    if len(keys) != len(set(keys)) or set(grouped) - set(keys):
        raise ValueError("Run summary/detail identities disagree")
    for row in runs:
        run, method = int(row["run"]), row["method"]
        records = grouped[(run, method)]
        if len(records) != int(row["output_record_count"]):
            raise ValueError(f"Output record count mismatch: {run}/{method}")
        pattern_path = summary["pattern_paths_by_run"].get(str(run), {}).get(method)
        if method == "proposed" and not pattern_path:
            raise ValueError(f"Missing saved LLM pattern path for run {run}")
        if pattern_path:
            path = Path(pattern_path)
            path = path if path.is_absolute() else root / path
            sources[str(path.resolve())] = sha256(path)
            patterns, _ = load_method_patterns(path, method)
            expected = Counter((p.pattern_id, p.sequence, p.time_band or "All") for p in patterns)
            actual = Counter((r["pattern_id"], parse_sequence(r["sequence"]), r.get("time_band") or "All") for r in records)
            if expected != actual:
                raise ValueError(f"Saved patterns differ from evaluated records: {path}")
        # The formal denominator includes no_assigned_adl records with support.
        eligible = [r for r in records if int(r["train_support"]) > 0 and (
            int(r["test_support"]) > 0 or summary["include_no_test_support_in_denominator"]
        )]
        pair_count = 0
        for child in eligible:
            parents = {parent["pattern_id"] for parent in eligible
                       if (parent.get("time_band") or "All") == (child.get("time_band") or "All")
                       and is_contiguous_subsequence(parse_sequence(child["sequence"]), parse_sequence(parent["sequence"]))}
            saved_parents = set(filter(None, child["comparable_fragment_parent_ids"].split("|")))
            if parents != saved_parents:
                raise ValueError(f"Comparable pairs changed: {run}/{method}/{child['pattern_id']}")
            pair_count += len(parents)
        fragmented = sum(int(r["is_fragmented"]) for r in eligible)
        if (len(eligible), fragmented, pair_count) != (
            int(row["num_evaluable_patterns"]), int(row["num_fragmented"]),
            int(row["num_comparable_fragment_pairs"]),
        ):
            raise ValueError(f"Frozen sufficient statistics disagree: {run}/{method}")
        row.update(fragmentation_fields(fragmented, len(eligible), pair_count))

    aggregates, by_method = aggregate_run_summaries(runs)
    # A semantics-only change must preserve every non-fragmentation result.
    for method, old in summary["summary_by_method"].items():
        for key, value in old.items():
            if key.startswith("fragmentation_"):
                continue
            if by_method[method].get(key) != value:
                raise ValueError(f"Unrelated result changed: {method}/{key}")
    summary["summary_by_method"] = by_method
    summary["primary_metrics"]["fragmentation_rate"] = FRAGMENTATION_DEFINITION
    summary["fragmentation_definition"]["zero_pair_policy"] = FRAGMENTATION_DEFINITION
    summary["metric_semantics_version"] = "evaluation5_reviewer_fixed_v1"
    summary["reaggregation"] = {
        "source_directory": str(source.resolve()),
        "source_sha256": sources,
        "mode": "saved_patterns_and_frozen_per_pattern_sufficient_statistics",
        "llm_api_calls": 0,
        "patterns_generated": 0,
        "groundedness": "ADL support is unchanged; not Structural Groundedness or rationale faithfulness",
        "strict_structural_validity": "not computed; thresholded legacy score is inapplicable",
    }
    for path, digest in sources.items():
        if sha256(Path(path)) != digest:
            raise RuntimeError(f"Source changed during aggregation: {path}")
    write_pattern_groundedness_outputs(output, details, aggregates, summary, runs)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    attempts = {"network_attempts": 0, "process_attempts": 0}

    def deny_external_calls(event, _args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
            attempts["network_attempts"] += 1
            raise RuntimeError("Network is disabled for artifact-only aggregation")
        if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"}:
            attempts["process_attempts"] += 1
            raise RuntimeError("External processes are disabled for artifact-only aggregation")

    sys.addaudithook(deny_external_calls)
    result = reaggregate(args.source_dir, args.output_dir)
    audit = {**attempts, "llm_api_calls": 0, "patterns_generated": 0,
             "source_hashes_verified": len(result["reaggregation"]["source_sha256"])}
    if any(attempts.values()):
        raise RuntimeError(f"Blocked external attempt: {attempts}")
    (args.output_dir / "offline_audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    print(json.dumps(audit))
    print(json.dumps(result["summary_by_method"]["proposed"], ensure_ascii=False))


if __name__ == "__main__":
    main()

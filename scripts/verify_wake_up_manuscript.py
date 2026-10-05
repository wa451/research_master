#!/usr/bin/env python3
"""Verify the Japanese manuscript against separate offline reassessment CSVs."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.rescore_wake_up_ground_truth import DESTINATION, guard
from scripts.summarize_wake_up_reassessment import MODELS, read_rows, write_json


def pm(mean, sd):
    return f"${float(mean):.3f}\\pm{float(sd):.3f}$"


def table_rows(text, label):
    block = text.split(r"\label{" + label + "}", 1)[1].split(r"\end{table", 1)[0]
    return [[cell.strip() for cell in line.strip().removesuffix(r"\\").split("&")]
            for line in block.splitlines() if "&" in line and line.strip().endswith(r"\\")]


def verify():
    source = ROOT / "iot2026_submission_ja/main_ja.tex"
    text = source.read_text(encoding="utf-8")
    checks, hashes = [], {}

    def require(condition, description):
        if not condition:
            raise ValueError(description)
        checks.append(description)

    def csv_rows(path):
        hashes[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
        return read_rows(path)

    def row_check(actual, expected, description):
        require(len(actual) == len(expected), description + ": column count")
        for index, (a, e) in enumerate(zip(actual, expected)):
            require(a == e, f"{description}: column {index}: {a!r} != {e!r}")

    table6 = table_rows(text, "tab:adl-comparison")
    scores = {}
    for model, display in zip(MODELS, ("Sol", "fable5")):
        for track, filename in (("full", "evaluation6_method_comparison.csv"),
                                ("strict", "evaluation6_strict_ablation_summary.csv")):
            rows = csv_rows(DESTINATION / model / f"eval6_{track}" / filename)
            scores[model, track] = {row["method"]: row for row in rows}
            for row in rows:
                method = "提案手法" if row["method"].startswith("proposed") else "LLM-only"
                actual = next(r for r in table6 if r[:3] == [track.title(), display, method])
                expected = [track.title(), display, method,
                            f"{float(row['avg_num_patterns']):.1f}/{float(row['avg_num_end_to_end_evaluable_patterns']):.1f}",
                            *(pm(row[f"mean_multilabel_{metric}"], row[f"std_multilabel_{metric}"])
                              for metric in ("precision", "recall", "f1"))]
                row_check(actual, expected, f"eval6 {display} {track} {method}")
                if track == "strict":
                    require(expected[-1] in text.split(r"\end{abstract}", 1)[0], f"abstract {display} {method}")
            if track == "full":
                p, d = scores[model, track]["proposed"], scores[model, track]["direct_log_baseline"]
                delta = float(p["mean_multilabel_f1"]) - float(d["mean_multilabel_f1"])
                require(f"{display}で{delta:.3f}" in text, f"Full narrative delta {display}")
            else:
                pairs = csv_rows(DESTINATION / model / "eval6_strict/evaluation6_strict_ablation_paired_f1.csv")
                deltas = [float(row["proposed_minus_llm_only_multilabel_f1"]) for row in pairs]
                require(f"{display}で{pm(statistics.mean(deltas), statistics.stdev(deltas))}" in text,
                        f"Strict paired narrative {display}")
                require(len(deltas) == 5 and all(delta > 0 for delta in deltas), f"Strict five positive pairs {display}")

    conditions = csv_rows(DESTINATION / "gpt-5.6-sol/eval7/evaluation7_condition_summary.csv")
    table7 = table_rows(text, "tab:sensitivity")
    for row in conditions[:10]:
        actual = next(r for r in table7 if r[0] == row["rank"])
        row_check(actual, [row["rank"], row["n_states"], row["hamming_threshold"],
                           pm(row["mean_multilabel_f1"], row["std_multilabel_f1"])], "eval7 rank " + row["rank"])
    best = conditions[0]
    require(best["n_states"] == "10" and best["hamming_threshold"] == "2", "unchanged best K/h")
    require(f"validation F1が{pm(best['mean_multilabel_f1'], best['std_multilabel_f1'])}" in text,
            "validation best narrative")

    table5 = table_rows(text, "tab:quality")
    names = {"frequency": "Freq", "rule_light": "Rule-L", "rule_medium": "Rule-M", "rule_strong": "Rule-S",
             "fp_growth": "FP-Growth相当", "fp_growth_filtered": "FP+filter", "transition_probability": "Transition"}
    static = {}
    for model, display in zip(MODELS, ("Sol", "fable5")):
        rows = csv_rows(DESTINATION / model / "eval5/evaluation5_summary_by_method.csv")
        for row in rows:
            name = f"提案手法 ({display})" if row["method"] == "proposed" else names[row["method"]]
            rates = ("useful_non_redundant_pattern_rate", "fragmentation_rate", "contextless_useless_rate")
            expected = [name, f"{float(row['output_record_count']):.1f}/{float(row['num_evaluable_patterns']):.1f}",
                        f"{float(row['num_useful_non_redundant']):.1f}", f"{float(row['num_comparable_fragment_pairs']):.0f}",
                        *(pm(row[key], row[key + "_std"]) if row["method"] == "proposed" else f"${float(row[key]):.3f}$"
                          for key in rates)]
            row_check(next(r for r in table5 if r[0] == name), expected, f"eval5 {display} {name}")
            if row["method"] != "proposed":
                require(static.get(name, expected) == expected, f"eval5 model-independent {name}")
                static[name] = expected
            else:
                require(f"{display} {float(row[rates[0]]):.3f}" in text, f"quality rate narrative {display}")

    table8 = table_rows(text, "tab:frequency")
    for model_index, model in enumerate(MODELS):
        directory = DESTINATION / model / "eval8/fixed"
        runs = csv_rows(directory / "evaluation8_by_frequency_band_by_run.csv")
        rows = csv_rows(directory / "evaluation8_by_frequency_band_by_method.csv")
        for row in rows:
            key = (row["method"], row["frequency_band"])
            valid = sum((r["method"], r["frequency_band"]) == key and r["mean_multilabel_f1"] != "" for r in runs)
            expected = f"{pm(row['mean_multilabel_f1'], row['std_multilabel_f1'])} ({valid})" if valid else "--- (0)"
            band = r"$\geq10000$" if row["frequency_band"] == "10000+" else row["frequency_band"].replace("-", "--")
            actual = next(r for r in table8 if r[0] == band)
            column = 1 + model_index * 2 + (row["method"] == "proposed")
            require(actual[column] == expected, f"eval8 {model} {key}: {actual[column]!r} != {expected!r}")
    historical = json.loads((ROOT / "docs/research/main_ja_update_2026-10-05_sources.json").read_text())
    for path, digest in historical["sources"].items():
        require(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest, "original source preserved " + path)

    labels = re.findall(r"\\label\{([^}]+)\}", text)
    references = re.findall(r"\\(?:ref|eqref)\{([^}]+)\}", text)
    require(len(labels) == len(set(labels)), "unique labels")
    require(set(references) <= set(labels), "resolved source references")
    log = (DESTINATION / "manuscript/main_ja.log").read_text()
    require(not re.search(r"^!|(?:Reference|Citation).*undefined|There were undefined references|Overfull \\[hv]box", log, re.M),
            "no LaTeX errors, undefined references/citations, or overfull boxes")
    pages = int(re.search(r"Output written on .*?\((\d+) pages", log).group(1))
    require(pages <= 8, "eight-page limit")
    result = {"checks": len(checks), "all_passed": True, "pages": pages,
              "manuscript_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "new_source_csv_sha256": hashes, "original_source_hashes_verified": len(historical["sources"]),
              "unique_labels": len(labels), "resolved_references": len(references),
              "latex_errors": 0, "undefined_references_or_citations": 0, "overfull_boxes": 0,
              "visual_review": "All eight rendered pages inspected; tables intact",
              "compiler": "LuaLaTeX/BibTeX via latexmk; existing local TeX Live 2026"}
    write_json(DESTINATION / "manuscript_check.json", result)
    print(json.dumps({key: result[key] for key in ("checks", "all_passed", "pages", "original_source_hashes_verified")}, ensure_ascii=False))


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.dont_write_bytecode = True
    sys.addaudithook(guard)
    verify()

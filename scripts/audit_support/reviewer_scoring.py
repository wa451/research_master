"""Offline counterfactual scoring of saved patterns; no producer/cache writes."""
from collections import defaultdict, Counter
from dataclasses import replace
from datetime import datetime, timedelta
import csv
import json
import statistics

from src.behavior_pattern_mining.data.temporal import split_state_intervals, within_daily_band
from src.behavior_pattern_mining.evaluation.adl import load_state_series_csv, ADLInterval
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import (
    load_interpretation_patterns, PatternOccurrenceInterval, evaluate_interpretation_sets,
    summary_from_details, time_band_for_timestamp,
)
from src.behavior_pattern_mining.evaluation.adl_set_policy import evaluate_adl_sets
from src.behavior_pattern_mining.evaluation.period_splits import clip_intervals
from src.behavior_pattern_mining.evaluation.wakeup import infer_wakeup_events, score_wakeup_events

MODELS = ("gpt-5.6-sol", "claude-fable-5")


def load_json(path):
    return json.loads(path.read_text())


def datasets(root):
    jobs = []
    for model in MODELS:
        results = root/"results"/model
        full = results/"6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json"
        if not full.exists():
            continue
        meta = load_json(full)
        start, end = (datetime.fromisoformat(meta[k]) for k in ("evaluation_start", "evaluation_end"))
        state = root/"output"/model/"6_adl_evaluation_aruba_individual_10_2_14days/state_series.csv"
        for method, key in (("proposed", "patterns_proposed"), ("llm_only", "patterns_direct")):
            first = root/meta[key] if not str(meta[key]).startswith("/") else __import__('pathlib').Path(meta[key])
            files = [first.with_name(first.name.replace("_1.json", f"_{run}.json")) if method == "proposed"
                     else first.with_name(f"{run}.json") for run in range(1,6)]
            jobs.append(dict(evaluation="6 Full", model=model, method=method, condition="10_2_14days",
                             state=state, start=start, end=end, files=files))
        strict = results/"6_strict_ablation/aruba_individual_10_2_14days_holdout_test"
        for method, name in (("proposed", "proposed"), ("llm_only", "llm_only")):
            jobs.append(dict(evaluation="6 Strict",model=model,method=method,condition="10_2_14days",
                             state=state,start=start,end=end,files=[strict/name/f"run_{run}.json" for run in range(1,6)]))
        selection = results/"7_param_search_14d_5runs_individual_holdout/evaluation7_summary.json"
        if selection.exists():
            meta7 = load_json(selection)
            a,b = (datetime.fromisoformat(meta7[k]) for k in ("evaluation_start", "evaluation_end"))
            for folder in sorted(results.glob("aruba_individual_*_14days")):
                cond = folder.name.removeprefix("aruba_individual_")
                jobs.append(dict(evaluation="7",model=model,method="proposed",condition=cond,
                    state=root/"output"/model/f"6_adl_evaluation_aruba_individual_{cond}/state_series.csv",start=a,end=b,
                    files=[folder/f"llm_sequences_modes_{cond}_{run}.json" for run in range(1,6)]))
    return jobs


def indexes(intervals, requested, corrected):
    spans = split_state_intervals(intervals) if corrected else intervals
    labels = [x.state_id for x in spans]
    matches = defaultdict(list)
    for length in sorted({len(seq) for seq in requested}):
        wanted = {seq for seq in requested if len(seq) == length}
        for i in range(len(spans)-length+1):
            seq = tuple(labels[i:i+length])
            if seq not in wanted:
                continue
            window = spans[i:i+length]
            if corrected and (any(a.end_time != b.start_time for a,b in zip(window,window[1:]))
                              or not within_daily_band(window[0].start_time, window[-1].end_time)):
                continue
            matches[seq].append((window[0].start_time,window[-1].end_time))
    return matches


def select_matches(pattern, index, corrected):
    result = []
    for start, end in index.get(pattern.sequence, []):
        if pattern.time_band != "All":
            if corrected:
                accepted = within_daily_band(start,end,pattern.time_band)
            else:
                accepted = time_band_for_timestamp(start) == pattern.time_band == time_band_for_timestamp(end-timedelta(microseconds=1))
            if not accepted:
                continue
        result.append(PatternOccurrenceInterval(pattern.pattern_id,pattern.pattern_name,pattern.sequence,start,end))
    return result


def metric_fields(summary):
    return {"precision":summary["mean_multilabel_precision"],"recall":summary["mean_multilabel_recall"],
            "f1":summary["mean_multilabel_f1"],"jaccard":summary["mean_jaccard"],"exact_set_match":summary["mean_exact_set_match"],"patterns":summary["num_patterns"],
            "occurrences":summary["num_pattern_occurrences"] if "num_pattern_occurrences" in summary else None,
            "na_patterns":summary.get("num_matched_but_no_adl_overlap",0)}


def score_prefiltered(patterns, occurrences, truth, mode):
    """Score own-ID, already-band-filtered matches without legacy sequence fallback."""
    by_id=defaultdict(list)
    for occurrence in occurrences:
        by_id[occurrence.pattern_id].append(occurrence)
    rows=[]
    for pattern in patterns:
        details,_=evaluate_adl_sets([replace(pattern,time_band="All")],by_id[pattern.pattern_id],
                                    truth,0.10,label_mode=mode)
        rows.extend(details)
    return rows,summary_from_details(rows)


def run_scoring(root, output, legacy_truth, raw_truth, observed_start, observed_end, source):
    run_rows, pattern_rows, event_rows, unavailable, frequency_rows = [], [], [], [], []
    event_decisions = {}
    for model in MODELS:
        for relative in ('6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json',
                         '7_param_search_14d_5runs_individual_holdout/evaluation7_summary.json',
                         '6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_summary.json'):
            source(root/'results'/model/relative)
    jobs = datasets(root)
    for model in MODELS:
        if not any(j["evaluation"]=="7" and j["model"]==model for j in jobs):
            unavailable.append(dict(evaluation="7",model=model,reason="saved_parameter_search_missing"))
    # Bound cache memory to one state/period, while sharing indexes across methods/runs.
    grouped = defaultdict(list)
    for job in jobs:
        grouped[(str(job["state"]),job["start"],job["end"])].append(job)
    for (state_path,start,end), group in grouped.items():
        from pathlib import Path
        state_path=Path(state_path)
        if not state_path.exists():
            unavailable.extend(dict(evaluation=j["evaluation"], model=j["model"], condition=j["condition"], reason="state_series_missing") for j in group)
            continue
        source(state_path)
        full_intervals=load_state_series_csv(state_path)
        intervals=clip_intervals(full_intervals, start,end)
        if not full_intervals or full_intervals[0].start_time > start or full_intervals[-1].end_time < end:
            raise ValueError(f"state coverage does not enclose requested period: {state_path}")
        old_labels=clip_intervals(legacy_truth,start,end)
        new_labels=clip_intervals(raw_truth,start,end)
        decisions=infer_wakeup_events(raw_truth, coverage_start=observed_start,coverage_end=observed_end,
                                     period_start=start,period_end=end)
        event_decisions[f"{start.isoformat()}/{end.isoformat()}"]=[d.to_dict() for d in decisions]
        loaded=[]
        sequences=set()
        for job in group:
            for run,path in enumerate(job["files"],1):
                if not path.exists():
                    unavailable.append(dict(evaluation=job["evaluation"],model=job["model"],condition=job["condition"],run=run,reason="pattern_missing"))
                    continue
                if job["evaluation"] == "6 Strict":
                    metadata=path.with_name(f"run_{run}_metadata.json")
                    source(metadata)
                    if not metadata.exists() or load_json(metadata).get("status") != "complete":
                        unavailable.append(dict(evaluation=job["evaluation"],model=job["model"],condition=job["condition"],run=run,reason="strict_not_complete"))
                        continue
                source(path)
                patterns=load_interpretation_patterns(path)
                sequences.update(p.sequence for p in patterns)
                loaded.append((job,run,path,patterns))
        before=indexes(intervals,sequences,False)
        after=indexes(intervals,sequences,True)
        # Independent regression check: indexed current results agree with production matcher.
        from src.behavior_pattern_mining.evaluation.adl import find_exact_occurrences, PatternRecord
        for seq in sorted(sequences)[:3]:
            oracle=find_exact_occurrences(PatternRecord("oracle","oracle",seq),intervals)
            assert [(o.start_time,o.end_time) for o in oracle] == after.get(seq,[])
        native_details=defaultdict(list)
        for job,run,path,patterns in loaded:
            prefix={k:job[k] for k in ("evaluation","model","method","condition")}
            prefix.update(run=run,period_start=str(start),period_end=str(end))
            old_by_id={p.pattern_id:select_matches(p,before,False) for p in patterns}
            new_by_id={p.pattern_id:select_matches(p,after,True) for p in patterns}
            old_occ=[o for values in old_by_id.values() for o in values]
            new_occ=[o for values in new_by_id.values() for o in values]
            changes={}
            for p in patterns:
                a={(o.start_time,o.end_time) for o in old_by_id[p.pattern_id]}
                b={(o.start_time,o.end_time) for o in new_by_id[p.pattern_id]}
                changes[p.pattern_id]=(len(a-b),len(b-a))
            # Filtering is already done above; All avoids applying today's band filter to the legacy counterfactual.
            variant_f1={}
            for variant,occ,truth,mode in (("legacy_h7_legacy10",old_occ,old_labels,"legacy10"),
                                            ("fixed_h7_legacy10",new_occ,old_labels,"legacy10"),
                                            ("fixed_h7_nine",new_occ,new_labels,"nine")):
                rows,summary=score_prefiltered(patterns,occ,truth,mode)
                variant_f1[variant]=summary["mean_multilabel_f1"]
                summary["num_pattern_occurrences"]=sum(r["num_occurrences"] for r in rows)
                run_rows.append({**prefix,"variant":variant,**metric_fields(summary),
                                 "na_patterns":sum(r["truth_status"]=="no_adl_overlap" for r in rows),
                                 "non_evaluable_patterns":sum(not r["is_end_to_end_evaluable"] for r in rows)})
                if job["evaluation"] == "6 Full":
                    native_details[variant].extend({**row, "method": job["method"], "run": run,
                        "time_band": p.time_band} for p,row in zip(patterns,rows))
                for p,row in zip(patterns,rows):
                    pattern_rows.append({**prefix,"variant":variant,"pattern_id":p.pattern_id,"time_band":p.time_band,
                        "sequence":"->".join(p.sequence),"occurrences":row["num_occurrences"],
                        "removed_legacy_occurrences":changes[p.pattern_id][0],"added_carry_in_occurrences":changes[p.pattern_id][1],
                        "true_labels":row["true_adl_labels"],"predicted_labels":row["pred_adl_labels"],
                        "precision":row["multilabel_precision"],"recall":row["multilabel_recall"],"f1":row["multilabel_f1"],
                        "truth_status":row["truth_status"],"evaluable":row["is_end_to_end_evaluable"]})
            event=score_wakeup_events(patterns,new_occ,decisions)
            event_rows.append({**prefix, **{k: json.dumps(v,ensure_ascii=False) if isinstance(v,list) else v for k,v in event.items()},
                               "legacy_h7_legacy10_f1":variant_f1["legacy_h7_legacy10"],
                               "fixed_h7_legacy10_f1":variant_f1["fixed_h7_legacy10"],
                               "fixed_h7_nine_f1":variant_f1["fixed_h7_nine"],
                               "legacy_wakeup_interval_proxies":sum(a.adl_category=="Wake-up" for a in old_labels),
                               "new_event10_f1":None,"new_event10_status":"integration_pending_independent_event_fallback"})
        if native_details:
            full_old=indexes(full_intervals,sequences,False)
            full_new=indexes(full_intervals,sequences,True)
            for variant,details in native_details.items():
                frequency_rows.extend(frequency_sensitivity(details, full_old if variant.startswith("legacy") else full_new,
                    not variant.startswith("legacy"), group[0]["model"], variant))
        print(f"Scoring {group[0]['model']} {group[0]['condition']} {start.date()}..{end.date()}: {len(loaded)} saved runs",flush=True)
    (output/"wakeup_events_by_period.json").write_text(json.dumps(event_decisions,ensure_ascii=False,indent=2)+"\n")
    return run_rows,pattern_rows,event_rows,frequency_rows,unavailable


def frequency_sensitivity(details, index, corrected, model, variant):
    """Use Evaluation 8's ownership/binning/aggregation on counterfactual matches."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from scripts import evaluate_8_frequency_stratified_adl_consistency as native
    from src.behavior_pattern_mining.evaluation.adl_interpretation_set import parse_sequence
    groups=defaultdict(list)
    for row in details:
        groups[(row["method"],row["run"])].append(dict(row))
    counted=[]
    for group in groups.values():
        bands={row["eval_pattern_id"]:row["time_band"] for row in group}
        def matcher(records, intervals, **kwargs):
            return [o for record in records for o in select_matches(SimpleNamespace(
                pattern_id=record.pattern_id, pattern_name=record.pattern_name, sequence=record.sequence,
                time_band=bands[record.pattern_id]), index, corrected)]
        for row in group:
            row["time_band"]="All"  # Already assigned above, so legacy counterfactual keeps its own boundary rule.
        with patch.object(native,"find_pattern_occurrences",matcher):
            native.attach_own_id_occurrences(group,[],"exact",1.0)
        for row in group:
            row["time_band"]=bands[row["eval_pattern_id"]]
        counted.extend(group)
    rows=[]
    for mode in ("fixed","tertile"):
        copy=[dict(row) for row in counted]
        native.assign_frequency_bands(copy,mode,native.DEFAULT_FIXED_FREQUENCY_BIN_EDGES)
        bands=native.frequency_bands_for_mode(mode,native.DEFAULT_FIXED_FREQUENCY_BIN_EDGES)
        summaries=native.summaries_by_method_and_frequency_band(copy,bands)
        rows.extend({"model":model,"variant":variant,"frequency_mode":mode,**row} for row in summaries)
    return rows

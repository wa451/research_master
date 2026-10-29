"""Aruba STN comparisons using fixed saved tables and the production interval kernel."""
from collections import Counter
import json
from pathlib import Path

from scripts.audit_stn_boundary_inputs import definitions, raw_points, read, file_sha
from scripts.audit_support.stn_boundary import legacy_stats, payload, compare_json, dump, diff, artificial_edges, BANDS
from src.behavior_pattern_mining.evaluation.adl import _load_mapped_binary_events
from src.behavior_pattern_mining.network.transitions import StateInterval, compute_interval_statistics
from src.behavior_pattern_mining.visualization.state_transition_visualizer import StateTransitionVisualizer


MODELS = ("gpt-5.6-sol", "claude-fable-5")


def production_payload(columns, mapping, intervals, band):
    stats = compute_interval_statistics([StateInterval(a,b,s) for a,b,s in intervals],
                                       list(mapping.values()) + ["その他"],
                                       (f"{BANDS[band][0]:02}:00", f"{BANDS[band][1]:02}:00"))
    viz = StateTransitionVisualizer()
    viz.sensor_list = columns
    viz.representative_states = list(mapping)
    viz.state_labels = {vector: label for vector,label in mapping.items()}
    viz.state_labels["Other"] = "その他"
    lookup = {label: vector for vector,label in mapping.items()}
    lookup["その他"] = "Other"
    graph = viz._build_transition_export_payload(
        [state for state in [*mapping, "Other"] if viz.state_labels[state] in stats.occurrences],
        {lookup[s]:value for s,value in stats.durations.items()}, stats.num_days,
        {lookup[a]:{lookup[b]:p for b,p in targets.items()} for a,targets in stats.probabilities.items()})
    return graph, stats


def run_c1(root, output, source):
    source(root / "configs/aruba_sensor_map_individual.json")
    aruba_map = read(root / "configs/aruba_sensor_map_individual.json")
    conditions = sorted({p.name for model in MODELS for p in (root/"results"/model).glob("aruba_individual_*_14days")})
    if (root/"state/aruba_individual_10_2_154days.txt").exists():
        conditions.append("aruba_individual_10_2_154days")
    events_cache, vector_cache = {}, {}
    rows, details = [], []
    for condition in conditions:
        h, days = int(condition.split("_")[-2]), int(condition.split("_")[-1].replace("days", ""))
        table = root/"state"/(condition+".txt")
        if not table.exists():
            continue
        source(table)
        columns, mapping, definitions_ = definitions(table)
        if tuple(columns) not in events_cache:
            events_cache[tuple(columns)] = _load_mapped_binary_events(root/"new_labeled_data/aruba.txt", aruba_map, columns)
        points, intervals = raw_points(events_cache[tuple(columns)], columns, mapping, h, days, 5, vector_cache=vector_cache)
        for band in BANDS:
            saved = root/"picture"/condition/f"state_transition_{band}.json"
            if not saved.exists():
                continue
            source(saved)
            original = saved.read_bytes()
            before = json.loads(original)
            old_dwell, old_pairs, old_days, _ = legacy_stats(points, band)
            reconstructed = payload(definitions_, old_dwell, old_pairs, old_days)
            reproduction = compare_json(original, dump(reconstructed))
            verified = reproduction in ("Byte-for-byte identical", "Semantic JSON identical")
            current, stats = production_payload(columns, mapping, intervals, band)
            new_pairs = Counter()
            # The independent audit interval oracle supplies counts; production supplies probabilities/dwell.
            from scripts.audit_support.stn_boundary import corrected_stats
            oracle_dwell, new_pairs, oracle_days = corrected_stats(intervals, band)
            assert oracle_days == stats.num_days
            assert all(oracle_dwell[s] == seconds for s,seconds in stats.durations.items())
            assert payload(definitions_, oracle_dwell, new_pairs, oracle_days) == current
            target = output/"corrected_stn"/condition/saved.name
            target.parent.mkdir(parents=True, exist_ok=True)
            raw = dump(current, newline=original.endswith(b"\n"))
            target.write_bytes(raw)
            changed = diff(before, current, old_pairs if verified else None, new_pairs)
            artificial = artificial_edges(points, intervals, band)
            details.append(dict(condition=condition, time_band=band, legacy_reproduction=reproduction,
                                counts_before=dict((f"{a}->{b}",n) for (a,b),n in old_pairs.items()) if verified else None,
                                counts_after=dict((f"{a}->{b}",n) for (a,b),n in new_pairs.items()), **changed))
            for model in MODELS:
                patterns = root/"results"/model/condition
                if not patterns.exists():
                    continue
                row = dict(model=model,condition=condition,time_band=band,
                    generation_start=intervals[0][0].isoformat(),generation_end=intervals[-1][1].isoformat(),
                    sensor_count=len(columns),smoothing_seconds=5,
                    table_sha256=file_sha(table), saved_stn_sha256=file_sha(saved), corrected_stn_sha256=file_sha(target),
                    legacy_reproduction=reproduction, json_comparison=compare_json(original, raw),
                    nodes_before=len(before["nodes"]), nodes_after=len(current["nodes"]),
                    edges_before=len(before["edges"]), edges_after=len(current["edges"]),
                    transition_count_before=sum(old_pairs.values()) if verified else None,
                    transition_count_after=sum(new_pairs.values()),
                    artificial_occurrences_before=len(artificial) if verified else None,
                    artificial_occurrences_after=0, dwell_seconds_after=sum(stats.durations.values()),
                    observed_days_after=stats.num_days,
                    edge_probabilities_changed=len(changed["probability_changes"]), dwell_nodes_changed=len(changed["dwell_changes"]),
                    historical_request_verdict="INDETERMINATE", reuse_class="evidence_insufficient",
                    regeneration_recommendation="changed_saved_STN_regenerate" if before != current else "verify_historical_request_before_reuse")
                rows.append(row)
        print(f"C1 {condition}: production kernel and independent oracle agree", flush=True)
    (output/"c1_stn_diff_details.json").write_bytes(dump(details, True))
    return rows

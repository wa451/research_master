"""Offline, audit-only interval STNs. Never imported by production generation."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta

BANDS = {"Morning": (6, 10), "Daytime": (10, 18), "Night": (18, 24), "Midnight": (0, 6)}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compare_json(before: bytes | None, after: bytes | None) -> str:
    if before is None or after is None:
        return "Comparison impossible"
    if before == after:
        return "Byte-for-byte identical"
    # Sorting object keys only: arrays (including edges/nodes) retain their order.
    normalize = lambda raw: json.dumps(json.loads(raw), sort_keys=True, ensure_ascii=False)
    return "Semantic JSON identical" if normalize(before) == normalize(after) else "Different values"


def request_verdict(historical: bytes | None, corrected: bytes | None) -> str:
    return {"Comparison impossible": "INDETERMINATE", "Byte-for-byte identical": "EXACT_MATCH",
            "Semantic JSON identical": "SEMANTIC_MATCH_ONLY", "Different values": "DIFFERENT"}[compare_json(historical, corrected)]


def band_at(t: datetime) -> str:
    return next(b for b, (lo, hi) in BANDS.items() if lo <= t.hour < hi)


def split_intervals(intervals):
    """Split known half-open intervals, retain gaps and carry-in states explicitly."""
    pieces = defaultdict(list)
    previous_end = None
    for start, end, state in intervals:
        if end <= start or (previous_end is not None and start < previous_end):
            raise ValueError("intervals must be positive, ordered and non-overlapping")
        previous_end = end
        cursor = start
        while cursor < end:
            band = band_at(cursor)
            midnight = cursor.replace(hour=0, minute=0, second=0, microsecond=0)
            stop = min(end, midnight + timedelta(hours=BANDS[band][1]))
            pieces[(cursor.date(), band)].append((cursor, stop, state))
            cursor = stop
    return pieces


def corrected_stats(intervals, band):
    durations, pairs, examples = Counter(), Counter(), []
    groups = split_intervals(intervals)
    days = set()
    for (day, name), pieces in sorted(groups.items()):
        if name != band:
            continue
        days.add(day)
        for start, end, state in pieces:
            durations[state] += (end - start).total_seconds()
        for left, right in zip(pieces, pieces[1:]):
            if left[1] == right[0] and left[2] != right[2]:
                pairs[(left[2], right[2])] += 1
    return durations, pairs, max(len(days), 1)


def artificial_edges(change_points, intervals, band):
    """Only mark a filtered edge if its occurrence has no true within-band edge.

    A compressed source timestamp on a previous day alone is insufficient: the
    same mapped state may genuinely carry into today's band and then change.
    """
    valid = set()
    for (_, name), pieces in split_intervals(intervals).items():
        if name == band:
            valid.update((right[0], left[2], right[2]) for left, right in zip(pieces,pieces[1:])
                         if left[1] == right[0] and left[2] != right[2])
    filtered = [(t,s) for t,s in change_points if band_at(t) == band]
    seq = [(t,s) for i,(t,s) in enumerate(filtered) if i == 0 or s != filtered[i-1][1]]
    return [dict(from_state=a[1],to_state=b[1],left_time=a[0].isoformat(),right_time=b[0].isoformat(),
                 cause="day_boundary_and_excluded_time_bands" if a[0].date()!=b[0].date() else "excluded_time_band_join")
            for a,b in zip(seq,seq[1:]) if (b[0],a[1],b[1]) not in valid]


def legacy_stats(change_points, band):
    """Mirror current visualizer: filter raw changes, compress labels, final 1 s."""
    filtered = [(time, state) for time, state in change_points if band_at(time) == band]
    seq = [(t, s) for i, (t, s) in enumerate(filtered) if i == 0 or s != filtered[i-1][1]]
    pairs = Counter((a[1], b[1]) for a, b in zip(seq, seq[1:]))
    durations = Counter()
    for i, (time, state) in enumerate(filtered):
        durations[state] += (filtered[i+1][0] - time).total_seconds() if i+1 < len(filtered) else 1
    artificial = [dict(from_state=a[1], to_state=b[1], left_time=a[0].isoformat(),
                       right_time=b[0].isoformat(), cause="day_boundary_and_excluded_time_bands")
                  for a, b in zip(seq, seq[1:]) if a[0].date() != b[0].date()]
    return durations, pairs, max(len({t.date() for t, _ in filtered}), 1), artificial


def payload(definitions, durations, pairs, days, pair_order=False):
    nodes = [dict(state_id=state, active_sensors=sensors,
                  avg_duration_minutes_per_day=round(durations[state] / days / 60, 3))
             for state, sensors in definitions.items() if state in durations]
    outgoing = Counter()
    for (source, _), count in pairs.items():
        outgoing[source] += count
    order = list(pairs)
    if not pair_order:
        order = [pair for source in dict.fromkeys(s for s, _ in pairs) for pair in pairs if pair[0] == source]
    edges = [dict(**{"from": a, "to": b}, probability=round(pairs[(a, b)] / outgoing[a], 3)) for a, b in order]
    return dict(nodes=nodes, edges=edges)


def dump(payload, newline=False):
    return (json.dumps(payload, ensure_ascii=False, indent=2) + ("\n" if newline else "")).encode()


def diff(before, after, old_pairs=None, new_pairs=None):
    old_nodes = {n["state_id"]: n for n in before["nodes"]}
    new_nodes = {n["state_id"]: n for n in after["nodes"]}
    old_edges = {(e["from"], e["to"]): e["probability"] for e in before["edges"]}
    new_edges = {(e["from"], e["to"]): e["probability"] for e in after["edges"]}
    shared = old_edges.keys() & new_edges.keys()
    return dict(node_count_before=len(old_nodes), node_count_after=len(new_nodes),
                edge_count_before=len(old_edges), edge_count_after=len(new_edges),
                removed_edges=[list(p) for p in sorted(old_edges.keys()-new_edges.keys())],
                added_edges=[list(p) for p in sorted(new_edges.keys()-old_edges.keys())],
                probability_changes=[dict(source=p[0], target=p[1], before=old_edges[p], after=new_edges[p])
                                     for p in sorted(shared) if old_edges[p] != new_edges[p]],
                dwell_changes=[dict(state=s, before=old_nodes[s]["avg_duration_minutes_per_day"],
                                    after=new_nodes[s]["avg_duration_minutes_per_day"])
                               for s in sorted(old_nodes.keys() & new_nodes.keys())
                               if old_nodes[s]["avg_duration_minutes_per_day"] != new_nodes[s]["avg_duration_minutes_per_day"]],
                state_definition_changes=[s for s in sorted(old_nodes.keys() & new_nodes.keys())
                                          if old_nodes[s]["active_sensors"] != new_nodes[s]["active_sensors"]],
                occurrence_count_changes=None if old_pairs is None else [dict(source=p[0], target=p[1], before=old_pairs[p], after=new_pairs[p])
                       for p in sorted(old_pairs.keys() | new_pairs.keys()) if old_pairs[p] != new_pairs[p]])


def full_prompt(template, graph, band, hestia=False):
    lo, hi = BANDS[band]
    label = f"{band}: {lo:02d}:00-{hi:02d}:00"
    # Hestia adapter assigns its saved prompt without stripping it first.
    return (template if hestia else template.strip()).replace("{JSON_DATA}", f"```json\n{graph.strip()}\n```").replace("{MODE}", label)


def strict_prompt(template, table, graph, band):
    return template.replace("{STATE_TABLE}", table.strip()).replace("{TIME_BAND}", band).replace(
        "{REPRESENTATION_DESCRIPTION}", "入力は状態遷移ネットワークです。nodesとedgesに記録された情報だけを読み取ってください。"
    ).replace("{REPRESENTATION_DATA}", graph.strip())


def bedrock_candidate(model_id, message, max_tokens=8192):
    """Application kwargs only, NOT historical SDK/HTTP serialization."""
    return dump(dict(modelId=model_id, messages=[dict(role="user", content=[dict(text=message)])],
                     inferenceConfig=dict(maxTokens=max_tokens)))

"""Versioned main-sleep Wake-up events, without post-sleep ADL relabeling."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta


DEFINITION_VERSION = "main-sleep-event-v1"
REENTRY_WINDOW = timedelta(minutes=60)


@dataclass(frozen=True)
class WakeUpDecision:
    event_id: str
    timestamp: datetime
    sleep_day_start: datetime
    episode_start: datetime
    sleep_seconds: float
    status: str
    reason: str

    def to_dict(self):
        return {key: value.isoformat() if isinstance(value, datetime) else value
                for key, value in asdict(self).items()}


def sleep_day(timestamp):
    noon = timestamp.replace(hour=12, minute=0, second=0, microsecond=0)
    return noon if timestamp >= noon else noon - timedelta(days=1)


def _night_seconds(pieces):
    """A nocturnal episode must contain observed sleep in the 00:00--06:00 core."""
    total = 0.0
    for start, end in pieces:
        day = start.replace(hour=0, minute=0, second=0, microsecond=0)
        while day < end:
            total += max(0, (min(end, day + timedelta(hours=6)) - max(start, day)).total_seconds())
            day += timedelta(days=1)
    return total


def infer_wakeup_events(intervals, *, coverage_start, coverage_end, period_start=None, period_end=None):
    """Derive events using only the requested period's labels and coverage.

    Sleep days are noon-to-noon. Overlap is unioned; episodes join when the next
    Sleeping begins within 60 minutes (including exactly 60). Among nocturnal
    episodes of each fully observed sleep day, maximum cumulative sleep wins;
    ties use the earlier start. Afternoon-only naps are not main sleep. The
    clock anchor is an explicit Aruba nocturnal-sleep assumption, not a duration
    or score-tuned threshold. Endpoints in incomplete sleep days are unknown.
    """
    start = max(coverage_start, period_start or coverage_start)
    end = min(coverage_end, period_end or coverage_end)
    if end <= start:
        raise ValueError("Wake-up observation period must have positive duration")
    sleeps = sorted((max(item.start_time, start), min(item.end_time, end))
                    for item in intervals if item.raw_label == "Sleeping"
                    and item.end_time > start and item.start_time < end)
    union = []
    raw_ends = sorted({item.end_time for item in intervals if item.raw_label == "Sleeping"
                       and start <= item.end_time < end and item.end_time > item.start_time})
    for left, right in sleeps:
        if right <= left:
            raise ValueError("Sleeping intervals must have positive duration")
        if union and left <= union[-1][1]:
            union[-1] = (union[-1][0], max(right, union[-1][1]))
        else:
            union.append((left, right))
    episodes = []
    for piece in union:
        if episodes and piece[0] - episodes[-1][-1][1] <= REENTRY_WINDOW:
            episodes[-1].append(piece)
        else:
            episodes.append([piece])
    by_day = {}
    for episode in episodes:
        key = sleep_day(episode[0][0])
        if _night_seconds(episode) > 0:
            by_day.setdefault(key, []).append(episode)
    primary = {day: min(options, key=lambda e: (-sum((b-a).total_seconds() for a,b in e), e[0][0]))
               for day, options in by_day.items()}
    decisions = []
    for timestamp in raw_ends:
        if timestamp == start:
            decisions.append(WakeUpDecision(f"wake:{timestamp.isoformat()}", timestamp,
                sleep_day(timestamp), start, 0, "unknown", "left_boundary_sleep_context"))
            continue
        episode = next(e for e in episodes if e[0][0] < timestamp <= e[-1][1])
        key = sleep_day(episode[0][0])
        duration = sum((b-a).total_seconds() for a,b in episode)
        if timestamp != episode[-1][1]:
            status, reason = "rejected", "resleep_within_60m_or_overlapping_sleep"
        elif key < start or key + timedelta(days=1) > end:
            status, reason = "unknown", "incomplete_sleep_day"
        elif episode is not primary.get(key):
            status, reason = "rejected", "not_main_nocturnal_sleep"
        elif timestamp + REENTRY_WINDOW >= end:
            status, reason = "unknown", "insufficient_60m_lookahead"
        elif any(timestamp <= a <= timestamp + REENTRY_WINDOW for a,b in union if a > episode[0][0]):
            status, reason = "rejected", "resleep_within_60m"
        else:
            status, reason = "confirmed", "main_sleep_ended_without_60m_reentry"
        decisions.append(WakeUpDecision(
            event_id=f"wake:{timestamp.isoformat()}", timestamp=timestamp, sleep_day_start=key,
            episode_start=episode[0][0], sleep_seconds=duration, status=status, reason=reason))
    return decisions


def score_wakeup_events(patterns, occurrences, decisions):
    """Independent event-containment proxy; each event and occurrence match at most once.

    Prediction denominator is distinct physical occurrence intervals of Wake-up
    patterns; truth denominator is distinct confirmed event IDs. Unknown truth
    candidates are reported and supporting predictions excluded, never negative.
    Temporal support is start <= event < end, without an added tolerance window.
    """
    from src.behavior_pattern_mining.evaluation.adl_interpretation_set import relevant_occurrences_for_pattern
    predicted = set()
    for pattern in patterns:
        if "Wake-up" in pattern.pred_adl_labels:
            predicted.update((o.start_time, o.end_time) for o in relevant_occurrences_for_pattern(pattern, occurrences))
    confirmed = {d.event_id: d.timestamp for d in decisions if d.status == "confirmed"}
    unknown = {d.timestamp for d in decisions if d.status == "unknown"}
    excluded = {span for span in predicted if any(span[0] <= t < span[1] for t in unknown)}
    predicted = sorted(predicted - excluded)
    edges = {i: [event for event, t in confirmed.items() if start <= t < end]
             for i, (start, end) in enumerate(predicted)}
    matched = {}

    def augment(index, seen):
        for event in edges[index]:
            if event in seen:
                continue
            seen.add(event)
            if event not in matched or augment(matched[event], seen):
                matched[event] = index
                return True
        return False

    for index in edges:
        augment(index, set())
    tp = len(matched)
    fp, fn = len(predicted) - tp, len(confirmed) - tp
    p = tp / len(predicted) if predicted else None
    r = tp / len(confirmed) if confirmed else None
    f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None
    return {"definition_version": DEFINITION_VERSION, "event_tp": tp, "event_fp": fp, "event_fn": fn,
            "event_precision": p, "event_recall": r, "event_f1": f1,
            "predicted_occurrence_count": len(predicted), "confirmed_event_count": len(confirmed),
            "unknown_event_count": len(unknown), "unknown_prediction_count": len(excluded),
            "matched_event_ids": sorted(matched), "temporal_support": "start <= event < end",
            "support_threshold": "one containment; no ratio threshold; not mixed with seconds"}

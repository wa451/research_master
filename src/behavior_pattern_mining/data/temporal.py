"""Interval validity and daily time-band boundaries shared by scoring paths."""

from datetime import timedelta

from experiment_config import TIME_MODES


def validate_state_intervals(intervals):
    """Reject invalid/overlapping/unordered intervals; gaps remain explicit."""
    previous_end = None
    for interval in intervals:
        if interval.end_time <= interval.start_time:
            raise ValueError("state intervals must have positive duration")
        if previous_end is not None and interval.start_time < previous_end:
            raise ValueError("state intervals must be ordered and non-overlapping")
        if not str(interval.state_id).strip():
            raise ValueError("state intervals must have a state ID")
        previous_end = interval.end_time


def daily_band_key(timestamp):
    minute = timestamp.hour * 60 + timestamp.minute
    for name, (start, end) in TIME_MODES.items():
        lo = sum(
            int(value) * weight for value, weight in zip(start.split(":"), (60, 1))
        )
        hi = sum(int(value) * weight for value, weight in zip(end.split(":"), (60, 1)))
        if lo <= minute < hi or (lo > hi and (minute >= lo or minute < hi)):
            return timestamp.date(), name
    raise ValueError(f"timestamp outside configured time bands: {timestamp}")


def within_daily_band(start, end, band=None):
    if end <= start:
        return False
    first = daily_band_key(start)
    last = daily_band_key(end - timedelta(microseconds=1))
    return first == last and (band is None or first[1] == band)


def split_state_intervals(intervals):
    """Clip persistent states at daily/band boundaries, preserving carry-in."""
    from bisect import bisect_right
    from dataclasses import replace
    validate_state_intervals(intervals)
    if not intervals:
        return []
    day = intervals[0].start_time.replace(hour=0, minute=0, second=0, microsecond=0)
    boundaries = set()
    while day <= intervals[-1].end_time:
        boundaries.add(day + timedelta(days=1))
        for start, end in TIME_MODES.values():
            for clock in (start, end):
                hour, minute = map(int, clock.split(":"))
                boundaries.add(day + timedelta(hours=hour, minutes=minute))
        day += timedelta(days=1)
    boundaries = sorted(boundaries)
    output = []
    for interval in intervals:
        cursor = interval.start_time
        boundary_index = bisect_right(boundaries, cursor)
        if interval.end_time <= boundaries[boundary_index]:
            output.append(interval)
            continue
        while cursor < interval.end_time:
            stop = min(interval.end_time, boundaries[boundary_index])
            output.append(replace(interval, start_time=cursor, end_time=stop))
            cursor = stop
            boundary_index += 1
    return output

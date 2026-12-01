"""Shared chronological scoring windows for Evaluations 6 and 7.

The generated state definition and LLM patterns are always learned from the
initial ``generation_days``.  This module only controls which later intervals
are visible to a scoring evaluation; it never re-learns a state table.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Literal, Sequence, TypeVar


SPLIT_MODES = ("holdout", "legacy")
SplitMode = Literal["holdout", "legacy"]
EvaluationRole = Literal["validation", "test"]
T = TypeVar("T")


@dataclass(frozen=True)
class EvaluationSplit:
    """Resolved half-open calendar windows, anchored at the first data day."""

    split_mode: SplitMode
    dataset_start: datetime
    dataset_end: datetime
    generation_days: int
    validation_start_day: int
    validation_end_day: int
    test_start_day: int
    test_end_day: int

    def day_boundary(self, day: int) -> datetime:
        return self.dataset_start + timedelta(days=day - 1)

    @property
    def generation_start(self) -> datetime:
        return self.dataset_start

    @property
    def generation_end(self) -> datetime:
        return self.dataset_start + timedelta(days=self.generation_days)

    def scoring_period(self, role: EvaluationRole) -> tuple[datetime, datetime]:
        if role not in ("validation", "test"):
            raise ValueError(f"unknown evaluation role: {role}")
        if self.split_mode == "legacy":
            return self.dataset_start, self.dataset_end
        if role == "validation":
            start, end = self.day_boundary(self.validation_start_day), min(
                self.day_boundary(self.validation_end_day + 1), self.dataset_end
            )
        else:
            start, end = self.day_boundary(self.test_start_day), min(
                self.day_boundary(self.test_end_day + 1), self.dataset_end
            )
        if end <= start:
            raise ValueError(f"no observed data in requested {role} period")
        return start, end

    def metadata(self, role: EvaluationRole) -> dict[str, object]:
        start, end = self.scoring_period(role)
        return {
            "split_mode": self.split_mode,
            "evaluation_role": role,
            "generation_start": self.generation_start.isoformat(sep=" "),
            "generation_end": self.generation_end.isoformat(sep=" "),
            "evaluation_start": start.isoformat(sep=" "),
            "evaluation_end": end.isoformat(sep=" "),
            "generation_days": self.generation_days,
            "validation_start_day": self.validation_start_day,
            "validation_end_day": self.validation_end_day,
            "test_start_day": self.test_start_day,
            "test_end_day": self.test_end_day,
        }


def add_split_arguments(parser, *, use_defaults: bool = True) -> None:
    """Add split options, optionally preserving whether each value was explicit."""
    parser.add_argument("--split-mode", choices=SPLIT_MODES, default="holdout" if use_defaults else None)
    parser.add_argument("--generation-days", type=int, default=None)
    parser.add_argument("--validation-start-day", type=int, default=15 if use_defaults else None)
    parser.add_argument("--validation-end-day", type=int, default=154 if use_defaults else None)
    parser.add_argument("--test-start-day", type=int, default=155 if use_defaults else None)
    parser.add_argument("--test-end-day", type=int, default=220 if use_defaults else None)


def resolve_split(
    intervals: Sequence[object],
    *,
    split_mode: str,
    generation_days: int,
    validation_start_day: int,
    validation_end_day: int,
    test_start_day: int,
    test_end_day: int,
) -> EvaluationSplit:
    if not intervals:
        raise ValueError("cannot resolve an evaluation split without intervals")
    starts = [item.start_time for item in intervals]
    ends = [item.end_time for item in intervals]
    first = min(starts)
    # Keep the timestamp implementation (including pandas-compatible datetime
    # subclasses) and anchor chronological "Day 1" at its local midnight.
    dataset_start = first.replace(hour=0, minute=0, second=0, microsecond=0)
    dataset_end = max(ends)
    if split_mode not in SPLIT_MODES:
        raise ValueError(f"unknown split mode: {split_mode}")
    values = (generation_days, validation_start_day, validation_end_day, test_start_day, test_end_day)
    if any(value < 1 for value in values):
        raise ValueError("split day indexes must be >= 1")
    if validation_start_day > validation_end_day or test_start_day > test_end_day:
        raise ValueError("split start day must not exceed its end day")
    if split_mode == "holdout" and not (
        generation_days < validation_start_day <= validation_end_day < test_start_day <= test_end_day
    ):
        raise ValueError("holdout windows must be ordered and non-overlapping")
    return EvaluationSplit(
        split_mode=split_mode, dataset_start=dataset_start, dataset_end=dataset_end,
        generation_days=generation_days, validation_start_day=validation_start_day,
        validation_end_day=validation_end_day, test_start_day=test_start_day,
        test_end_day=test_end_day,
    )


def validate_scoring_inputs(state_intervals, truth_intervals, start, end):
    """Check each input envelope; sparse ADL annotation is not continuous coverage."""
    for name, intervals in (("state", state_intervals), ("ground truth", truth_intervals)):
        if not intervals or min(item.start_time for item in intervals) > start or max(item.end_time for item in intervals) < end:
            raise ValueError(f"{name} input does not cover the requested scoring period")


def casas_record_bounds(path: Path) -> tuple[datetime, datetime]:
    """Return the first and last record timestamps of the chronological CASAS source."""
    from src.behavior_pattern_mining.evaluation.adl import parse_timestamp

    first = last = None
    with path.open("rb") as source:
        for record in source:
            if record.strip():
                if first is None:
                    first = record
                last = record
    if first is None:
        raise ValueError(f"CASAS source has no recorded sensor events: {path}")

    def timestamp(record):
        fields = record.decode("utf-8").split()
        if len(fields) < 4:
            raise ValueError(f"Invalid CASAS source boundary record: {path}")
        return parse_timestamp(fields[0], fields[1])

    return timestamp(first), timestamp(last)


def add_saved_casas_end_argument(parser):
    parser.add_argument(
        "--end-policy", choices=("observed", "calendar-reference"), default="observed",
        help="Saved CASAS scoring only. Use the observed end, or the planned calendar end for sensitivity.",
    )


def saved_casas_scoring_end(bounds, start, planned_end, *, policy="observed"):
    """Return the exclusive end for Evaluation 6 without changing its planned days."""
    first, last = bounds
    if first > start or last <= start:
        raise ValueError("CASAS sensor records do not cover the start of the requested scoring period")
    if planned_end <= start:
        raise ValueError("planned test period must have positive duration")
    if policy == "observed":
        return min(last, planned_end)
    if policy == "calendar-reference":
        return planned_end
    raise ValueError(f"unknown saved CASAS end policy: {policy}")


def saved_casas_scoring_window(states, truth, start, planned_end, source: Path, *, policy="observed"):
    """Resolve the scoring window and record source and calendar endpoints."""
    bounds = casas_record_bounds(source)
    end = saved_casas_scoring_end(bounds, start, planned_end, policy=policy)
    if not states or min(row.start_time for row in states) > start or max(row.end_time for row in states) < end:
        raise ValueError("state input does not cover the requested scoring period")
    observed_end = min(bounds[1], planned_end)
    if not any(row.start_time < observed_end and row.end_time > start for row in truth):
        raise ValueError("ground truth contains no annotated interval in the observed scoring period")
    return end, {
        "scoring_end_policy": policy,
        "evaluation_start": start.isoformat(sep=" "),
        "evaluation_end": end.isoformat(sep=" "),
        "planned_test_end_exclusive": planned_end.isoformat(sep=" "),
        "last_sensor_record": bounds[1].isoformat(sep=" "),
        "excluded_tail_seconds": (planned_end - end).total_seconds(),
        "interpretation_status": "verified_scoring" if policy == "observed" else "reference",
    }


def clip_intervals(intervals: Iterable[T], start: datetime, end: datetime) -> list[T]:
    """Clip interval dataclasses to ``[start, end)`` without double counting."""
    if end <= start:
        raise ValueError("clipping period must have positive duration")
    clipped: list[T] = []
    for interval in intervals:
        interval_start = max(interval.start_time, start)
        interval_end = min(interval.end_time, end)
        if interval_end > interval_start:
            clipped.append(replace(interval, start_time=interval_start, end_time=interval_end))
    return clipped

"""Common records, validation and aggregation; never score predictions here."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
import json
import math
import statistics
from typing import Any

QUALITY = ('precision', 'recall', 'f1', 'jaccard', 'adl_macro_f1')
USAGE = ('execution_time', 'input_tokens', 'output_tokens', 'total_tokens',
         'request_count', 'estimated_cost_usd', 'actual_cost_usd')
NATIVE = ('useful_non_redundant_pattern_rate', 'fragmentation_rate', 'contextless_useless_rate',
          'test_supported_pattern_fraction', 'mean_test_day_recurrence', 'test_transition_coverage',
          'future_recurrence_rate', 'mean_test_support_count')
METRICS = QUALITY + USAGE + NATIVE


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


@dataclass
class ResultRecord:
    evaluation: int | None = None
    experiment: str | None = None
    record_type: str = 'metric'
    method: str | None = None
    model: str | None = None
    model_id: str | None = None
    provider: str | None = None
    seed: int | None = None
    run: int | None = None
    dataset: str | None = None
    condition: str | None = None
    K: int | None = None
    h: int | None = None
    input_days: int | None = None
    matching_days: int | None = None
    sequence_length: str | None = None
    time_band: str | None = None
    frequency_band: str | None = None
    metric_scope: str = 'saved_primary'
    grain: str = 'run'
    status: str = 'complete'
    parameters: dict = field(default_factory=dict)
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    jaccard: float | None = None
    adl_macro_f1: float | None = None
    execution_time: float | None = None
    execution_time_scope: str | None = None
    input_tokens: float | None = None
    output_tokens: float | None = None
    total_tokens: float | None = None
    request_count: float | None = None
    estimated_cost_usd: float | None = None
    actual_cost_usd: float | None = None
    useful_non_redundant_pattern_rate: float | None = None
    fragmentation_rate: float | None = None
    contextless_useless_rate: float | None = None
    test_supported_pattern_fraction: float | None = None
    mean_test_day_recurrence: float | None = None
    test_transition_coverage: float | None = None
    future_recurrence_rate: float | None = None
    mean_test_support_count: float | None = None
    timestamp: str | None = None
    source_path: str = ''
    source_row: int | None = None
    metadata_path: str | None = None
    usage_source_path: str | None = None
    expected_runs: list[int] | None = None
    expected_seeds: int | None = None
    extra_metrics: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


GROUP_FIELDS = ('evaluation', 'experiment', 'record_type', 'method', 'model', 'model_id',
                'provider', 'dataset', 'condition', 'K', 'h', 'input_days', 'matching_days',
                'sequence_length', 'time_band', 'frequency_band', 'metric_scope', 'grain',
                'parameters')


class Diagnostics:
    def __init__(self):
        self.items: list[dict] = []
        self._seen = set()

    def warn(self, code, path, message):
        key = code, str(path), message
        if key not in self._seen:
            self._seen.add(key)
            self.items.append({'code': code, 'source_path': str(path), 'message': message})

    def number(self, value, path, name, *, unit_interval=False, integer=False):
        if value is None or str(value).strip() in ('', 'None', 'null'):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = float('nan')
        if (isinstance(value, bool) or not math.isfinite(number) or number < 0
                or (unit_interval and number > 1) or (integer and not number.is_integer())):
            self.warn('invalid_value', path, f'{name}={value!r}; retained as null')
            return None
        return int(number) if integer else number


def group_key(record):
    return canonical({k: getattr(record, k) for k in GROUP_FIELDS})


def deduplicate(records, diagnostics):
    """Exact duplicates count once; conflicting observations are all quarantined."""
    groups = defaultdict(list)
    for r in records:
        groups[(group_key(r), r.seed, r.run)].append(r)
    result = []
    for items in groups.values():
        if len(items) == 1:
            result.extend(items)
            continue
        signatures = {canonical({k: v for k, v in r.to_dict().items()
                                 if k not in ('source_path', 'source_row', 'metadata_path')}) for r in items}
        conflict = len(signatures) > 1
        diagnostics.warn('duplicate_conflict' if conflict else 'duplicate', items[0].source_path,
                         f'{len(items)} observations for same identity; '
                         + ('all excluded' if conflict else 'first retained')
                         + '; rows=' + str([r.source_row for r in items]))
        if not conflict:
            result.append(items[0])
    return result


def aggregate(records, diagnostics, expected_runs=None, expected_seeds=None, validate=True):
    groups = defaultdict(list)
    for r in records:
        if r.grain != 'pooled_patterns':
            groups[group_key(r)].append(r)
    summaries = []
    for key, items in sorted(groups.items()):
        row = json.loads(key)
        first = items[0]
        time_scopes = {r.execution_time_scope for r in items if r.execution_time_scope}
        row['execution_time_scope'] = next(iter(time_scopes)) if len(time_scopes) == 1 else None
        is_seed = first.grain == 'seed_run'
        by_seed = defaultdict(list)
        for r in items:
            by_seed[r.seed].append(r)
        wanted = set(range(1, expected_runs + 1)) if expected_runs else set(first.expected_runs or [])
        sampling_wanted = set(first.expected_runs or []) or wanted
        usable = []
        for seed, values in by_seed.items():
            actual = {r.run for r in values if r.status in ('complete', 'empty_band')}
            if validate and wanted and actual != wanted:
                diagnostics.warn('missing_runs', first.source_path,
                                 f'{first.method} {first.condition} seed={seed}: Expected {len(wanted)} runs, '
                                 f'found {len(actual & wanted)}; missing={sorted(wanted - actual)}; '
                                 f'unexpected={sorted(actual - wanted, key=str)}')
            if is_seed:
                if seed is None:
                    diagnostics.warn('missing_seed', first.source_path, 'Seed identity missing; excluded')
                elif all(r.status == 'complete' for r in values) and (not sampling_wanted or actual == sampling_wanted):
                    usable.append(values)
            else:
                usable.extend([[r] for r in values if r.status == 'complete'])
        seed_target = expected_seeds or first.expected_seeds
        if validate and is_seed and seed_target and len(usable) != seed_target:
            diagnostics.warn('missing_seeds', first.source_path,
                             f'{first.method} {first.condition}: Expected {seed_target} seeds, found {len(usable)} complete')
        row.update(n=len(usable), n_records=len(items), n_complete_records=sum(r.status == 'complete' for r in items),
                   aggregation='mean_within_seed_then_across_seeds' if is_seed else 'equal_weight_runs',
                   runs=sorted({r.run for r in items if r.run is not None}),
                   seeds=sorted({r.seed for r in items if r.seed is not None}),
                   source_paths=sorted({r.source_path for r in items}))
        for metric in METRICS:
            values = []
            for unit in usable:
                scores = [getattr(r, metric) for r in unit]
                if all(v is not None for v in scores):
                    values.append(statistics.mean(scores))
            row.update({f'{metric}_n': len(values),
                        f'{metric}_mean': statistics.mean(values) if values else None,
                        f'{metric}_std': statistics.stdev(values) if len(values) > 1 else
                        (0.0 if values and first.evaluation in (5, 6, 7, 8) else None),
                        f'{metric}_min': min(values) if values else None,
                        f'{metric}_max': max(values) if values else None})
        summaries.append(row)
    return summaries


def model_usage(records):
    """Only the canonical usage ledger contributes to totals (never metric copies)."""
    groups = defaultdict(list)
    for r in records:
        if r.record_type == 'usage':
            groups[(r.model, r.model_id, r.provider)].append(r)
    rows = []
    for (model, model_id, provider), items in sorted(groups.items(), key=lambda x: str(x[0])):
        row = dict(model=model, model_id=model_id, provider=provider, n_records=len(items),
                   scope='recorded_calls_only; incomplete retry/billing coverage')
        for metric in USAGE:
            values = [getattr(r, metric) for r in items if getattr(r, metric) is not None]
            row[metric + '_known_sum'] = sum(values) if values else None
            row[metric + '_n_known'] = len(values)
            row[metric + '_n_missing'] = len(items) - len(values)
        rows.append(row)
    return rows

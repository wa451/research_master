"""Adapters for existing evaluation 6--9 and extractor usage artifacts."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
import csv
import hashlib
import json
import math
from pathlib import Path
import re

from .core import Diagnostics, NATIVE, QUALITY, USAGE, ResultRecord, canonical
from ...llm.pricing import calculate_cost, DEFAULT_PRICING_PATH

# Deliberate exclusions are inventoried; selecting one explicitly as --results is allowed.
EXCLUDED = {'final_evaluation_snapshot', 'model_comparison', 'reviewer_response',
            'api_smoke_tests', 'invalid_completed'}
ADAPTERS = {
    'evaluation6_method_comparison_by_run.csv': (6, 'evaluation6_comparison_summary.json', 'run'),
    'evaluation6_strict_ablation_by_run.csv': (6, 'evaluation6_strict_ablation_summary.json', 'run'),
    'evaluation7_condition_summary_by_run.csv': (7, 'evaluation7_summary.json', 'run'),
    'evaluation8_by_frequency_band_by_run.csv': (8, 'evaluation8_summary.json', 'run'),
    'evaluation6_by_time_band_by_method.csv': (6, 'evaluation6_comparison_summary.json', 'pooled_patterns'),
    'evaluation7_by_time_band.csv': (7, 'evaluation7_summary.json', 'pooled_patterns'),
}
HES_JSON = {'evaluation9_summary.json', 'evaluation9_duration_summary.json'}
NATIVE_ADAPTERS = {
    'evaluation5_summary_by_method_by_run.csv': (5, 'evaluation5_summary.json'),
    'evaluation10_summary_by_run.csv': (10, 'evaluation10_summary.json'),
    'evaluation10_by_time_band.csv': (10, 'evaluation10_summary.json'),
    'evaluation10_by_pattern_length.csv': (10, 'evaluation10_summary.json'),
}
META_KEYS = (
    'split_mode', 'evaluation_role', 'generation_start', 'generation_end', 'evaluation_start',
    'evaluation_end', 'validation_start_day', 'validation_end_day', 'test_start_day', 'test_end_day',
    'sensor_representation', 'match_mode', 'min_overlap_ratio_for_true_label', 'max_skip_duration_minutes',
    'comparison_type', 'analysis_scope', 'frequency_band_mode', 'fixed_frequency_bin_edges',
    'occurrence_id_policy', 'cross_id_physical_occurrence_owner_policy', 'sequence_fallback_enabled',
    'conditional_metric_denominator', 'end_to_end_metric_denominator', 'legacy_mean_metric_alias',
    'time_band_occurrence_policy', 'no_adl_overlap_end_to_end_policy', 'llm_only_time_mode',
    'evaluation_protocol', 'evaluation_sources', 'protocol', 'test_days', 'sequence_lengths',
    'min_sequence_length', 'max_sequence_length', 'temperature', 'max_tokens',
    'thresholds', 'train_period', 'test_period', 'fragmentation_definition',
    'low_information_ratio_policy', 'include_no_test_support_in_denominator',
    'train_start', 'train_end_exclusive', 'test_start', 'test_end_exclusive',
    'smoothing_window_sec', 'sampling_seconds', 'min_train_occurrences', 'top_k_per_mode',
)


class Reader:
    def __init__(self, root: Path, diagnostics: Diagnostics, pricing_path: Path = DEFAULT_PRICING_PATH):
        self.root = root.resolve()
        self.d = diagnostics
        self.pricing_path = pricing_path
        self.cache = {}
        self.inventory = {'root': str(self.root), 'excluded': {}, 'files_by_suffix': {},
                          'read_sources': {}, 'unsupported_evaluations': []}
        self.saved_tables = []

    def mark(self, path):
        self.inventory['read_sources'][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()

    def json(self, path, required=True):
        if path in self.cache:
            return self.cache[path]
        if not path.is_file():
            if required:
                self.d.warn('missing_file', path, 'Result/metadata file missing')
            return {}
        try:
            self.mark(path)
            data = json.loads(path.read_text(encoding='utf-8'),
                              parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f'non-finite {x}')))
            if not isinstance(data, dict):
                raise ValueError('Expected JSON object')
        except (OSError, UnicodeError, ValueError) as exc:
            self.d.warn('json_parse_error', path, str(exc))
            data = {}
        self.cache[path] = data
        return data

    def csv(self, path):
        try:
            self.mark(path)
            with path.open(encoding='utf-8-sig', newline='') as f:
                reader = csv.DictReader(f, strict=True)
                if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
                    raise ValueError('Missing or duplicate CSV headers')
                rows = []
                for index, row in enumerate(reader, 2):
                    if None in row or any(v is None for v in row.values()):
                        self.d.warn('csv_parse_error', path, f'Ragged row {index}; skipped')
                    else:
                        rows.append((index, row))
                if not rows:
                    self.d.warn('empty_result', path, 'No result rows')
                return rows
        except (OSError, UnicodeError, csv.Error, ValueError) as exc:
            self.d.warn('csv_parse_error', path, str(exc))
            return []

    def identity(self, path, metadata, row):
        identity = {}
        # Only ancestors inside the selected tree; never read environment credentials/config.
        for parent in reversed([p for p in path.parents if p == self.root or self.root in p.parents]):
            identity.update(self.json(parent / 'model_metadata.json', required=False))
        model_meta = metadata.get('model')
        if isinstance(model_meta, dict):
            identity.update(model_meta)
        row_model = row.get('model') or row.get('model_id')
        if row_model and isinstance(row_model, str):
            if identity.get('model_id') and identity['model_id'] != row_model:
                self.d.warn('model_conflict', path, f'Metadata {identity["model_id"]} != row model {row_model}')
            identity['model_id'] = row_model
        identity['provider'] = row.get('provider') or identity.get('provider')
        # A baseline has a model namespace, but is not an LLM prediction.
        return identity

    def base(self, path, metadata, row, evaluation, grain='run'):
        identity = self.identity(path, metadata, row)
        merged = {**metadata, **{k: v for k, v in row.items() if v not in ('', None)}}
        number = lambda key: self.d.number(merged.get(key), path, key, integer=True)
        params = {k: merged[k] for k in META_KEYS if k in merged and merged[k] is not None}
        dataset = merged.get('dataset')
        # Parse an explicit producer path, never today's defaults or an arbitrary parent number.
        evidence = ' '.join(str(merged.get(k) or '') for k in
                            ('patterns_path', 'patterns_proposed', 'state_series', 'adl_intervals',
                             'state_series_path', 'labeled_casas_path'))
        match = re.search(r'(aruba(?:_individual)?)_(\d+)_(\d+)_(\d+)days', evidence + ' ' + str(path))
        K, h = number('n_states'), number('hamming_threshold')
        days = number('generation_days') if merged.get('generation_days') is not None else number('days')
        if match:
            dataset = dataset or match[1]
            K = K if K is not None else int(match[2])
            h = h if h is not None else int(match[3])
            days = days if days is not None else int(match[4])
        if dataset == 'aruba_individual':
            dataset = 'aruba'
            params.setdefault('sensor_representation', 'individual')
        if not dataset and re.search(r'(?:^|/)aruba\.(txt|csv)', evidence):
            dataset = 'aruba'
        if evaluation == 9:
            dataset = 'hestia'
        matching_days = number('matching_days')
        if merged.get('test_days') is not None:
            matching_days = number('test_days')
        role = merged.get('evaluation_role')
        if matching_days is None and role in ('test', 'validation'):
            start, end = number(role + '_start_day'), number(role + '_end_day')
            if start is not None and end is not None and end >= start:
                matching_days = end - start + 1
        requested = merged.get('run_ids_requested', merged.get('requested_runs'))
        if requested is None and isinstance(merged.get('runs_requested'), int):
            requested = list(range(1, merged['runs_requested'] + 1))
        if requested is not None:
            if not isinstance(requested, list) or any(not isinstance(x, int) or isinstance(x, bool) for x in requested):
                self.d.warn('invalid_metadata', path, 'Invalid requested run IDs')
                requested = None
        model = identity.get('result_name')
        if not model:
            # A path namespace is explicit evidence for the short label, not a full model ID.
            model = next((part for part in path.parts if re.match(r'^(gemini|gpt|claude)-', part)), None)
        return ResultRecord(
            evaluation=evaluation, experiment=str(path.parent.relative_to(self.root)),
            method=row.get('method'), model=model, model_id=identity.get('model_id'),
            provider=identity.get('provider'), seed=number('seed'),
            run=number('run') if merged.get('run') not in (None, '') else number('run_id'),
            dataset=dataset, condition=row.get('condition_id') or row.get('condition'), K=K, h=h,
            input_days=number('train_days') if merged.get('train_days') is not None else days,
            matching_days=matching_days, sequence_length=merged.get('sequence_length'),
            time_band=row.get('time_band'), frequency_band=row.get('frequency_band'),
            grain=grain, status=row.get('status') or row.get('evaluation_status') or 'complete',
            parameters=params, timestamp=row.get('executed_at') or row.get('timestamp'),
            source_path=str(path), expected_runs=requested)

    def metric_rows(self, path):
        evaluation, meta_name, grain = ADAPTERS[path.name]
        meta_path = path.with_name(meta_name)
        meta = self.json(meta_path)
        records = []
        for index, row in self.csv(path):
            base = self.base(path, meta, row, evaluation, grain)
            base.source_row = index
            base.metadata_path = str(meta_path)
            if evaluation == 8 and base.status == 'evaluated':
                base.status = 'complete'
            if evaluation == 8 and meta.get('frequency_band_mode') == 'fixed_ranges_by_num_occurrences':
                base.expected_runs = meta.get('runs_evaluated')
            if grain == 'run' and (base.run is None or base.method is None):
                self.d.warn('missing_identity', path, f'row {index}: method/run missing; excluded')
                continue
            # Empty bands exist as observations but have no estimable quality metric.
            if base.status == 'empty_band':
                self.d.warn('empty_band', path, f'row {index}: no patterns; metrics remain null')
            scopes = [('saved_primary', 'mean_')]
            if any(k.startswith('end_to_end_mean_') for k in row):
                scopes = [('end_to_end', 'end_to_end_mean_'), ('conditional', 'conditional_mean_')]
            elif any(k.startswith('conditional_mean_') for k in row):
                scopes.append(('conditional', 'conditional_mean_'))
            if any(k.startswith('weighted_multilabel_') for k in row):
                scopes.append(('occurrence_weighted', 'weighted_'))
            for scope, prefix in scopes:
                r = replace(base, metric_scope=scope)
                missing = []
                for metric in QUALITY[:4]:
                    key = prefix + ('jaccard' if metric == 'jaccard' else 'multilabel_' + metric)
                    value = self.d.number(row.get(key), path, f'row {index} {key}', unit_interval=True)
                    setattr(r, metric, value)
                    if value is None:
                        missing.append(key)
                if missing and base.status != 'empty_band':
                    self.d.warn('missing_metric', path, f'row {index}: ' + ', '.join(missing))
                r.extra_metrics = {k: v for k, v in row.items() if k.startswith(('num_', 'mean_', 'weighted_', 'conditional_', 'end_to_end_'))}
                if row.get('evaluation_status'):
                    r.extra_metrics['source_evaluation_status'] = row['evaluation_status']
                if evaluation == 6 and grain == 'run':
                    saved_usage = next((u for u in meta.get('llm_usage_comparison', {}).get('run_rows', [])
                                        if u.get('method') == r.method and u.get('run') == r.run), None)
                    if saved_usage:
                        r.usage_source_path = saved_usage.get('source_path')
                        for target, source in [('execution_time', 'api_response_duration_sec'),
                                               ('input_tokens', 'prompt_tokens'), ('output_tokens', 'response_tokens'),
                                               ('total_tokens', 'total_tokens'), ('request_count', 'recorded_api_calls')]:
                            setattr(r, target, self.d.number(saved_usage.get(source), meta_path, source))
                        r.execution_time_scope = 'api_response_seconds'
                elif evaluation == 7 and row.get('patterns_path'):
                    prediction = Path(row['patterns_path'])
                    match = re.fullmatch(r'llm_sequences_modes_(\d+_\d+_\d+days)_(\d+)\.json', prediction.name)
                    if match and int(match[2]) == r.run:
                        r.usage_source_path = str(prediction.with_name(f'llm_modes_metrics_{match[1]}_run{r.run}.csv'))
                records.append(r)
        self.check_expected_conditions(path, meta, records)
        return records

    def native_rows(self, path):
        evaluation, meta_name = NATIVE_ADAPTERS[path.name]
        meta_path = path.with_name(meta_name)
        meta = self.json(meta_path)
        prep = meta.get('preparation', {})
        merged = {**meta, **prep.get('parameters', {}), **prep.get('split', {})}
        records = []
        for index, row in self.csv(path):
            r = self.base(path, merged, row, evaluation)
            r.metadata_path, r.source_row = str(meta_path), index
            r.metric_scope = 'pattern_quality' if evaluation == 5 else 'future_recurrence'
            if evaluation == 10:
                r.dataset = 'switchbot'
                saved = next((s for s in meta.get('summary', []) if s.get('method') == r.method), {})
                count = self.d.number(saved.get('requested_runs'), path, 'requested_runs', integer=True)
                r.expected_runs = list(range(1, count + 1)) if count else None
                if path.name == 'evaluation10_by_time_band.csv':
                    r.time_band = row.get('group')
                if path.name == 'evaluation10_by_pattern_length.csv':
                    r.sequence_length = row.get('group')
                # Breakdowns omit absent bands/lengths, rather than fabricating zero metrics.
                if path.name != 'evaluation10_summary_by_run.csv':
                    r.expected_runs = None
            elif r.method in meta.get('baseline_run_policy', {}).get('static_baseline_methods', []):
                completed = meta.get('runs_completed', [])
                r.expected_runs = completed[:1] or None
                r.model_id, r.provider = None, None
            if r.run is None or r.method is None:
                self.d.warn('missing_identity', path, f'row {index}: missing method/run; excluded')
                continue
            keys = NATIVE[:3] if evaluation == 5 else (NATIVE[3:6] if path.name == 'evaluation10_summary_by_run.csv' else NATIVE[6:])
            for key in keys:
                setattr(r, key, self.d.number(row.get(key), path, key, unit_interval=key != 'mean_test_support_count'))
                if getattr(r, key) is None:
                    self.d.warn('missing_metric', path, f'row {index}: {key} undefined/missing')
            r.extra_metrics = row
            if r.status != 'complete':
                self.d.warn('incomplete_run', path, f'row {index}: {r.status}')
            records.append(r)
        self.check_expected_conditions(path, meta, records)
        return records

    def check_expected_conditions(self, path, meta, records):
        if path.name in (k for k, value in ADAPTERS.items() if value[2] == 'run') or path.name in NATIVE_ADAPTERS:
            methods = meta.get('methods', [])
            if isinstance(methods, (dict, list)):
                for method in methods:
                    if isinstance(method, str) and method not in {r.method for r in records}:
                        self.d.warn('missing_method', path, f'No result for expected method {method}')
        for key in ('skipped_runs', 'skipped_conditions'):
            if meta.get(key):
                self.d.warn(key, path, canonical(meta[key]))
        if meta.get('llm_usage_comparison', {}).get('missing_metrics'):
            self.d.warn('producer_missing_usage', path,
                        canonical(meta['llm_usage_comparison']['missing_metrics']))
        if path.name == 'evaluation7_condition_summary_by_run.csv':
            actual = {(r.K, r.h) for r in records}
            for pair in meta.get('condition_pairs', []):
                if isinstance(pair, dict) and (pair.get('n_states'), pair.get('hamming_threshold')) not in actual:
                    self.d.warn('missing_condition', path, f'No result for requested condition {pair}')
        if path.name == 'evaluation6_strict_ablation_by_run.csv':
            requested = set(meta.get('requested_runs', []))
            common = set(meta.get('common_completed_runs', []))
            if requested - common:
                self.d.warn('missing_paired_runs', path, f'Expected {len(requested)} paired runs, found {len(common)}')

    def hestia(self, path):
        data = self.json(path)
        runs = data.get('runs')
        if not isinstance(runs, list):
            self.d.warn('invalid_schema', path, 'Missing runs array; no run statistics generated')
            return []
        records = []
        summaries = data.get('summary', [])
        if not isinstance(summaries, list):
            self.d.warn('invalid_schema', path, 'summary must be an array')
            summaries = []
        for index, row in enumerate(runs):
            if not isinstance(row, dict):
                self.d.warn('invalid_schema', path, f'runs[{index}] must be an object')
                continue
            r = self.base(path, data, row, 9, 'seed_run')
            r.source_row = index
            r.metric_scope = 'canonical_exact_match'
            if row.get('method') == 'frequency':
                r.model_id = None  # The namespace still identifies the study containing this baseline.
                r.provider = None
            metrics = row.get('metrics') or {}
            if not isinstance(metrics, dict):
                self.d.warn('invalid_schema', path, f'runs[{index}].metrics must be an object')
                metrics = {}
            for metric in QUALITY:
                value = ((metrics.get('adl') or {}).get('macro_f1')
                         if metric == 'adl_macro_f1' and isinstance(metrics.get('adl'), dict)
                         else metrics.get(metric))
                setattr(r, metric, self.d.number(value, path, metric, unit_interval=True))
            r.extra_metrics = {k: v for k, v in metrics.items() if not isinstance(v, (dict, list))}
            if any(getattr(r, k) is None for k in ('precision', 'recall', 'f1')):
                self.d.warn('missing_metric', path, f'runs[{index}]: undefined/missing primary metric; no zero imputation')
            if r.run is None or r.seed is None or r.method is None:
                self.d.warn('missing_identity', path, f'runs[{index}] missing method/seed/run; excluded')
                continue
            if r.status != 'complete':
                self.d.warn('incomplete_run', path, f'{r.condition} {r.method} seed={r.seed} run={r.run}: {r.status}')
            saved = next((s for s in summaries if s.get('condition') == r.condition
                          and s.get('method') == r.method and s.get('train_days') == row.get('train_days')), {})
            r.expected_seeds = self.d.number(saved.get('expected_seeds'), path, 'expected_seeds', integer=True)
            total = self.d.number(saved.get('expected_runs'), path, 'expected_runs', integer=True)
            if total and r.expected_seeds and total % r.expected_seeds == 0:
                # Hestia producer enumerates run IDs 1..llm_runs (frequency always 1).
                r.expected_runs = list(range(1, total // r.expected_seeds + 1))
            else:
                self.d.warn('unknown_expectation', path, f'{r.condition} {r.method}: expected repetitions unavailable')
            records.append(r)
        for saved in summaries:
            if saved.get('condition') == 'overall':
                continue
            actual = [r for r in records if r.condition == saved.get('condition') and r.method == saved.get('method')
                      and r.input_days == saved.get('train_days')]
            # Non-duration results do not save train_days.
            if len(actual) != saved.get('expected_runs', len(actual)):
                self.d.warn('missing_results', path,
                            f'{saved.get("condition")} {saved.get("method")}: Expected {saved.get("expected_runs")} rows, found {len(actual)}')
        self.saved_tables.extend({'source_path': str(path), 'table': 'producer_summary', 'row': s} for s in summaries)
        return records

    def usage(self, path):
        by_run = defaultdict(list)
        for index, row in self.csv(path):
            run = self.d.number(row.get('run'), path, 'run', integer=True)
            if run is None:
                self.d.warn('missing_identity', path, f'usage row {index}: missing run')
                continue
            by_run[run].append((index, row))
        result = []
        for run, indexed in by_run.items():
            # One saved call per run/time band. Never bill duplicated CSV rows twice.
            unique = {}
            conflict = False
            for index, row in indexed:
                key = row.get('mode_file') or row.get('time_period') or 'whole_input'
                if key in unique:
                    is_conflict = row != unique[key][1]
                    self.d.warn('duplicate_usage_conflict' if is_conflict else 'duplicate_usage', path,
                                f'run {run}, {key}: duplicate saved call; '
                                + ('run excluded' if is_conflict else 'first retained'))
                    conflict |= is_conflict
                else:
                    unique[key] = (index, row)
            if conflict:
                continue
            indexed = list(unique.values())
            rows = [row for _, row in indexed]
            proposed = path.name.startswith('llm_modes_metrics_')
            method = 'proposed' if proposed else 'direct_log_baseline'
            if '6_strict_ablation' in path.parts:
                method = 'llm_only_strict' if 'llm_only' in str(path) else 'proposed_strict'
            evaluation = next((int(m[1]) for part in path.parts
                               if (m := re.match(r'^(5|6|7|8|9|10)_', part))), None)
            r = self.base(path, {}, {**rows[0], 'method': method}, evaluation)
            r.run = run
            r.record_type, r.metric_scope = 'usage', 'recorded_api_calls'
            r.execution_time_scope = 'api_response_seconds'
            r.source_row = indexed[0][0]
            # Hestia usage identities reside in the explicit directory layout.
            for part in path.parts:
                if m := re.fullmatch(r'seed_(\d+)', part):
                    r.seed = int(m[1])
                if m := re.fullmatch(r'train_(\d+)d', part):
                    r.input_days = int(m[1])
            if not r.model_id:
                self.d.warn('missing_model', path, 'No model ID available for usage')
            period_key = 'mode_file' if proposed else 'time_period'
            periods = [row.get(period_key) for row in rows]
            expected = 4 if proposed or any(periods) else 1
            expected_periods = {'Morning', 'Daytime', 'Night', 'Midnight'}
            actual_periods = {str(period).removeprefix('state_transition_').removesuffix('.json') for period in periods}
            if len(rows) != expected or (expected == 4 and actual_periods != expected_periods):
                self.d.warn('incomplete_usage', path, f'run {run}: Expected {expected} time-band rows, found {len(rows)}')
                r.status = 'incomplete'
            if len({row.get('model') for row in rows}) > 1:
                self.d.warn('model_conflict', path, f'run {run}: mixed model IDs; excluded')
                continue
            values = defaultdict(list)
            times = []
            for index, row in indexed:
                no_input = row.get('status') == 'no_input'
                if row.get('status') not in (None, '', 'success', 'no_input', 'empty_prediction'):
                    self.d.warn('usage_status', path, f'row {index}: {row.get("status")}')
                    r.status = 'incomplete'
                for target, source in [('input_tokens', 'prompt_tokens'), ('output_tokens', 'response_tokens'),
                                       ('total_tokens', 'total_tokens'), ('execution_time', 'duration_sec')]:
                    v = 0 if no_input else self.d.number(row.get(source), path, f'row {index} {source}', integer=target.endswith('tokens'))
                    values[target].append(v)
                values['request_count'].append(0 if no_input else 1)
                if proposed and row.get('mode_file'):
                    cp = path.parent / f'llm_mode_records_run{run}' / (Path(row['mode_file']).stem + '_metrics.json')
                    checkpoint = self.json(cp, required=False)
                    if checkpoint.get('executed_at'):
                        times.append(checkpoint['executed_at'])
            for field, nums in values.items():
                setattr(r, field, sum(nums) if all(v is not None for v in nums) else None)
            if any(getattr(r, field) is None for field in ('input_tokens', 'output_tokens', 'total_tokens', 'execution_time')):
                self.d.warn('missing_usage', path, f'run {run}: incomplete token/time fields; no zero imputation')
            r.timestamp = min(times) if times and len(times) == len(rows) else None
            r.parameters['cost_currency'] = 'USD'
            r.parameters['usage_coverage'] = 'saved_calls_only'
            balanced = (r.input_tokens is not None and r.output_tokens is not None and r.total_tokens is not None
                        and r.total_tokens == r.input_tokens + r.output_tokens)
            if not balanced and r.total_tokens is not None:
                self.d.warn('token_accounting', path, f'run {run}: total != input + visible output (or fields missing); no cost estimate')
            if r.provider == 'bedrock' or any('bedrock' in row.get('backend', '') for row in rows):
                r.provider = 'bedrock'
                if balanced and r.status == 'complete':
                    try:
                        cost = calculate_cost(int(r.input_tokens), int(r.output_tokens), r.model_id, self.pricing_path)
                        r.estimated_cost_usd = float(cost.total_cost_usd)
                        if not math.isfinite(r.estimated_cost_usd):
                            raise ValueError('Non-finite configured price')
                        self.mark(self.pricing_path)
                        r.parameters['pricing_source'] = str(self.pricing_path.resolve())
                        r.parameters['pricing_sha256'] = self.inventory['read_sources'][str(self.pricing_path)]
                    except (RuntimeError, ValueError, OSError, ArithmeticError) as exc:
                        r.estimated_cost_usd = None
                        self.d.warn('cost_unavailable', path, str(exc))
            else:
                self.d.warn('cost_unavailable', path, f'run {run}: no supported provider pricing; actual bill unavailable')
            result.append(r)
        return result

    def discover(self):
        if not self.root.is_dir():
            raise ValueError(f'Results directory does not exist: {self.root}')
        files = []
        excluded = Counter()
        suffixes = Counter()
        for p in sorted(self.root.rglob('*')):
            if not p.is_file():
                continue
            parts = p.relative_to(self.root).parts
            exclusion = next((part for part in parts if part in EXCLUDED), None)
            if exclusion:
                excluded[exclusion] += 1
                continue
            if p.is_symlink():
                self.d.warn('symlink_skipped', p, 'Symlink input excluded')
                continue
            files.append(p)
            suffixes[p.suffix] += 1
        self.inventory['excluded'] = dict(excluded)
        self.inventory['files_by_suffix'] = dict(suffixes)
        records = []
        for p in files:
            adapter = None
            if p.name in ADAPTERS:
                adapter = self.metric_rows
            elif p.name in NATIVE_ADAPTERS:
                adapter = self.native_rows
            elif p.name in HES_JSON:
                adapter = self.hestia
            elif re.fullmatch(r'llm_modes_metrics_\d+_\d+_\d+days_run\d+\.csv', p.name) or re.fullmatch(r'llm_direct_metrics.*\.csv', p.name):
                adapter = self.usage
            if adapter:
                try:
                    records.extend(adapter(p))
                except (KeyError, TypeError, ValueError, AttributeError) as exc:
                    self.d.warn('invalid_schema', p, f'{exc}; file excluded')
        # Missing primary CSVs, legacy aggregate-only results and unsupported evaluations are explicit.
        primary_meta = {v[1]: k for k, v in ADAPTERS.items() if v[2] == 'run'}
        primary_meta.update({'evaluation5_summary.json': 'evaluation5_summary_by_method_by_run.csv',
                             'evaluation10_summary.json': 'evaluation10_summary_by_run.csv'})
        unsupported = set()
        for p in files:
            if p.name in ('evaluation9_summary_runs.csv', 'evaluation9_duration_summary_runs.csv'):
                summary_path = p.with_name(p.name.replace('_runs.csv', '.json'))
                if not summary_path.is_file():
                    self.d.warn('missing_file', summary_path, 'Hestia JSON provenance/status source missing; CSV not guessed')
            if p.name in primary_meta:
                self.json(p)
                if not p.with_name(primary_meta[p.name]).is_file():
                    self.d.warn('missing_file', p, f'Missing {primary_meta[p.name]}; saved aggregate tables only')
            if p.suffix == '.csv' and re.match(r'evaluation(?:5|6|7|8|9|10).*', p.name) and p.name not in ADAPTERS and p.name not in NATIVE_ADAPTERS:
                # Keep saved tables available separately. Never treat summary, detail or label rows as runs.
                if ('details' not in p.name and 'by_pred_label' not in p.name and 'by_true_label' not in p.name
                        and not p.name.endswith('_runs.csv')):
                    self.saved_tables.extend({'source_path': str(p), 'table': p.stem, 'row': row} for _, row in self.csv(p))
            if m := re.match(r'evaluation(\d+).*\.(csv|json|xlsx)$', p.name):
                if int(m[1]) not in (5, 6, 7, 8, 9, 10):
                    unsupported.add(int(m[1]))
        for number in sorted(unsupported):
            self.d.warn('unsupported_evaluation', self.root, f'Evaluation {number}: no verified adapter; excluded from statistics')
        self.inventory['unsupported_evaluations'] = sorted(unsupported)
        if not records:
            self.d.warn('no_results', self.root, 'No supported result observations found')
        ledger = {(str(Path(r.source_path).resolve()), r.run): r for r in records if r.record_type == 'usage'}
        for r in records:
            if r.record_type == 'metric' and r.usage_source_path:
                source = Path(r.usage_source_path)
                usage = ledger.get((str(source.resolve()), r.run))
                if usage and usage.status == 'complete':
                    if usage.model_id and r.model_id and usage.model_id != r.model_id:
                        self.d.warn('model_conflict', r.source_path, 'Linked usage belongs to another model; not attached')
                        r.usage_source_path = None
                        continue
                    for field in USAGE:
                        setattr(r, field, getattr(usage, field))
                    r.execution_time_scope = usage.execution_time_scope
                    r.timestamp = usage.timestamp
                elif r.execution_time_scope is None:
                    self.d.warn('missing_linked_usage', r.source_path, f'run {r.run}: {r.usage_source_path}')
        return records

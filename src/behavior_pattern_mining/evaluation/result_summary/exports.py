"""Lossless machine-readable exports and conservative paper table fragments."""
from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import fields
import json
from pathlib import Path

from .core import METRICS, ResultRecord, canonical


def csv_export(path, rows, columns=None):
    if columns is None:
        columns = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows({k: canonical(v) if isinstance(v, (dict, list)) else v for k, v in row.items()} for row in rows)


def json_export(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + '\n', encoding='utf-8')


def latex_escape(value):
    substitutions = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$', '#': r'\#',
                     '_': r'\_', '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}'}
    return ''.join(substitutions.get(c, c) for c in str(value))


def md_escape(value):
    return str(value).replace('\\', '\\\\').replace('|', '\\|').replace('\n', '<br>').replace('<', '&lt;').replace('>', '&gt;')


def format_metric(row, metric, latex=False):
    value, std = row.get(metric + '_mean'), row.get(metric + '_std')
    if value is None:
        return '--' if latex else 'N/A'
    if std is None:
        return f'{value:.4f}' + (' (std N/A)' if row.get('grain') != 'pooled_patterns' else '')
    return f'{value:.4f} ' + (r'$\pm$' if latex else '±') + f' {std:.4f}'


def table_metrics(row):
    if row.get('evaluation') == 5:
        return [('useful_non_redundant_pattern_rate', 'Useful'), ('fragmentation_rate', 'Fragmentation'),
                ('contextless_useless_rate', 'Contextless')]
    if row.get('evaluation') == 10:
        if row.get('time_band') or row.get('sequence_length'):
            return [('future_recurrence_rate', 'Future recurrence'), ('mean_test_support_count', 'Test support')]
        return [('test_supported_pattern_fraction', 'FRR'), ('mean_test_day_recurrence', 'Day recurrence'),
                ('test_transition_coverage', 'Transition coverage')]
    metrics = [('precision', 'Precision'), ('recall', 'Recall'), ('f1', 'F1'), ('jaccard', 'Jaccard')]
    if row.get('evaluation') == 9:
        metrics.append(('adl_macro_f1', 'ADL macro-F1'))
    return metrics


def table_groups(rows, view='comparison'):
    groups = defaultdict(list)
    for r in rows:
        # Presentation can align studies, but never combines their observations.
        context = {k: r.get(k) for k in ('evaluation', 'dataset', 'condition', 'K', 'h',
                    'input_days', 'matching_days', 'sequence_length', 'time_band', 'frequency_band',
                    'metric_scope', 'grain', 'parameters', 'aggregation')}
        if view == 'parameters':
            for key in ('condition', 'K', 'h', 'input_days', 'matching_days', 'sequence_length'):
                context.pop(key)
        groups[canonical(context)].append(r)
    return groups


def table_identity(r, view):
    cells = [r.get('experiment') or 'N/A', r.get('model') or 'N/A', r.get('method') or 'N/A']
    if view == 'parameters':
        cells += [r.get(k) if r.get(k) is not None else 'N/A'
                  for k in ('condition', 'K', 'h', 'input_days', 'matching_days', 'sequence_length')]
    cells.append(r.get('n') if r.get('n') is not None else 'N/A')
    return cells


def table_headers(view, metrics):
    return (['Source study', 'Model', 'Method']
            + (['Condition', 'K', 'h', 'Input days', 'Matching days', 'Length'] if view == 'parameters' else [])
            + ['n'] + [label + ' (n)' for _, label in metrics])


def markdown_export(rows, view='comparison'):
    lines = ['# Saved result comparison', '',
             'Values are mean ± sample std of saved metrics. N/A is not zero. '
             'For evaluation 9, n counts complete seeds; otherwise n counts runs. '
             'Each metric also reports its own n. Studies are not pooled. '
             'Placing rows together does not certify scientific comparability.', '']
    for context, items in sorted(table_groups(rows, view).items()):
        metrics = table_metrics(items[0])
        headers = table_headers(view, metrics)
        lines.extend(['## Context', '', '`' + context.replace('`', '\\u0060') + '`', '',
                      '| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |'])
        for r in items:
            cells = [md_escape(v) for v in table_identity(r, view)]
            cells += [format_metric(r, m) + f' ({r.get(m + "_n") if r.get(m + "_n") is not None else "N/A"})' for m, _ in metrics]
            lines.append('| ' + ' | '.join(cells) + ' |')
        lines.append('')
    return '\n'.join(lines)


def latex_export(rows, view='comparison'):
    lines = ['% Table fragments; use \\usepackage{graphicx}. No document preamble.',
             '% n = runs, or complete seeds for evaluation 9. Per-metric n in parentheses.',
             '% N/A is never imputed as zero. Context and source studies must remain with tables.']
    for context, items in sorted(table_groups(rows, view).items()):
        metrics = table_metrics(items[0])
        headers = table_headers(view, metrics)
        first = items[0]
        caption_fields = ('evaluation', 'dataset', 'condition', 'metric_scope', 'grain', 'K', 'h',
                          'input_days', 'matching_days', 'sequence_length', 'time_band', 'frequency_band')
        if view == 'parameters':
            caption_fields = ('evaluation', 'dataset', 'metric_scope', 'grain')
        caption = '; '.join(f'{k}={first[k]}' for k in caption_fields if first.get(k) is not None)
        lines.extend(['% Context: ' + context.replace('\n', ' '), r'\begin{table}[htbp]', r'\centering',
                      r'\caption{' + latex_escape(caption) + '}',
                      r'\resizebox{\textwidth}{!}{%', r'\begin{tabular}{' + 'l' * len(headers) + '}', r'\hline',
                      ' & '.join(latex_escape(v) for v in headers) + r' \\', r'\hline'])
        for r in items:
            cells = [latex_escape(v) for v in table_identity(r, view)]
            cells += [format_metric(r, m, True) + f' ({r.get(m + "_n") if r.get(m + "_n") is not None else "N/A"})' for m, _ in metrics]
            lines.append(' & '.join(cells) + r' \\')
        lines.extend([r'\hline', r'\end{tabular}%', '}', r'\end{table}', ''])
    return '\n'.join(lines)


def export_all(output: Path, records, summaries, usage, diagnostics, inventory, saved_tables, formats):
    output.mkdir(parents=True, exist_ok=False)
    raw = [r.to_dict() for r in records]
    if 'csv' in formats:
        csv_export(output / 'raw_results.csv', raw, [f.name for f in fields(ResultRecord)])
        csv_export(output / 'summary.csv', summaries,
                   None if summaries else ['evaluation', 'experiment', 'method', 'model', 'n'])
        csv_export(output / 'api_usage.csv', usage, None if usage else ['model', 'n_records'])
        csv_export(output / 'warnings.csv', diagnostics.items, ['code', 'source_path', 'message'])
    audit = {'schema_version': 1, 'inventory': inventory, 'warnings': diagnostics.items,
             'semantics': {'std_ddof': 1, 'single_run_std_eval6_8': 0,
                           'single_seed_std_eval9': None, 'missing': 'null; metric-specific n',
                           'prediction_rescoring': False, 'billing': 'recorded calls only; cost is configured-rate estimate'}}
    # Audit/provenance is always written, even for --format csv.
    json_export(output / 'audit.json', audit)
    if 'json' in formats:
        json_export(output / 'results.json', {**audit, 'raw_results': raw, 'summary': summaries, 'api_usage': usage})
        json_export(output / 'saved_aggregates.json', saved_tables)
    quality = [r for r in summaries if r['record_type'] == 'metric']
    pooled = []
    for r in records:
        if r.grain == 'pooled_patterns':
            row = r.to_dict()
            row['n'] = None
            for m in METRICS:
                row[m + '_mean'], row[m + '_std'], row[m + '_n'] = getattr(r, m), None, None
            pooled.append(row)
    tables = {'models/model_comparison': quality, 'parameters/parameter_sensitivity': quality,
              'tables/seed_run_variability': quality, 'tables/time_bands_pooled': pooled}
    for evaluation in sorted({r['evaluation'] for r in quality}):
        tables[f'tables/evaluation{evaluation}'] = [r for r in quality if r['evaluation'] == evaluation]
    for name, rows in tables.items():
        if not rows:
            continue
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if 'markdown' in formats:
            path.with_suffix('.md').write_text(markdown_export(rows, 'parameters' if name.startswith('parameters/') else 'comparison'), encoding='utf-8')
        if 'latex' in formats:
            path.with_suffix('.tex').write_text(latex_export(rows, 'parameters' if name.startswith('parameters/') else 'comparison'), encoding='utf-8')
    (output / 'README.md').write_text(
        '# Result summary\n\nSee audit.json for source hashes, exclusions and warnings.\n\n'
        'raw_results.csv / results.json retain per-run metrics and an independent usage ledger.\n'
        'Do not sum costs across metric scopes or across copied experiments.\n'
        'summary.csv has metric-specific n/mean/std/min/max. Evaluation 9 uses complete seeds.\n'
        'saved_aggregates.json preserves producer tables without reinterpreting their sample size.\n'
        'Time-band pooled tables have no run standard deviation.\n'
        'Model/parameter tables retain source studies; they do not certify comparability.\n', encoding='utf-8')

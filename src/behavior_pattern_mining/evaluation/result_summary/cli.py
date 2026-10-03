"""Offline CLI: discover, validate, summarize and export saved results."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import sys

from .core import Diagnostics, aggregate, deduplicate, model_usage
from .exports import export_all
from .readers import Reader
from ...llm.pricing import DEFAULT_PRICING_PATH


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('must be >= 1')
    return number


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--results', type=Path, default=Path('results'), help='Read-only input root')
    p.add_argument('--output', type=Path, default=Path('results_summary'), help='New output directory (must not exist)')
    p.add_argument('--experiment', type=int, nargs='+', choices=(5, 6, 7, 8, 9, 10), help='Evaluation ID(s); default: all supported')
    p.add_argument('--model', action='append', help='Exact short model name or saved model ID; repeatable')
    p.add_argument('--method', action='append')
    p.add_argument('--seed', type=int, action='append')
    p.add_argument('--run', type=int, action='append')
    p.add_argument('--dataset', action='append')
    p.add_argument('--format', nargs='+', choices=('all', 'csv', 'markdown', 'latex', 'json'), default=['all'])
    p.add_argument('--expected-runs', type=positive, help='Validate IDs 1..N per method/condition/seed')
    p.add_argument('--expected-seeds', type=positive, help='Validate number of complete seeds')
    p.add_argument('--pricing', type=Path, default=DEFAULT_PRICING_PATH, help='Existing Bedrock pricing JSON; no network')
    p.add_argument('--strict', action='store_true', help='Exit 2 after export if any warnings occur')
    return p


def selected(r, args):
    return (not args.experiment or r.evaluation in args.experiment) and (
        not args.model or r.model in args.model or r.model_id in args.model) and all(
        not getattr(args, name) or getattr(r, name) in getattr(args, name)
        for name in ('method', 'seed', 'run', 'dataset'))


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    root, output = args.results.resolve(), args.output.resolve()
    if output == root or root in output.parents:
        p.error('--output must be outside the input results tree')
    repo = Path(__file__).resolve().parents[4]
    if any(output == repo / name or repo / name in output.parents for name in ('results', 'output', 'picture', 'state')):
        p.error('--output cannot overwrite repository experiment artifacts')
    if output.exists():
        p.error('--output already exists; choose a new directory to preserve previous summaries')
    diagnostics = Diagnostics()
    reader = Reader(root, diagnostics, args.pricing)
    try:
        all_records = deduplicate(reader.discover(), diagnostics)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    # Validate against the full discovered population before applying display filters.
    all_summary = aggregate(all_records, diagnostics, args.expected_runs, args.expected_seeds)
    records = [r for r in all_records if selected(r, args)]
    linked_usage = {(str(Path(r.usage_source_path).resolve()), r.run) for r in records if r.usage_source_path}
    records.extend(r for r in all_records if r.record_type == 'usage' and not selected(r, args)
                   and (str(Path(r.source_path).resolve()), r.run) in linked_usage)
    filtered = len(records) != len(all_records)
    summaries = aggregate(records, diagnostics, args.expected_runs, args.expected_seeds, validate=False) if filtered else all_summary
    if not records:
        diagnostics.warn('empty_selection', root, 'No records match the requested filters')
    formats = {'csv', 'markdown', 'latex', 'json'} if 'all' in args.format else set(args.format)
    reader.inventory['filters'] = {name: getattr(args, name) for name in ('experiment', 'model', 'method', 'seed', 'run', 'dataset')}
    reader.inventory['validation_scope'] = 'entire discovered tree before filters'
    reader.inventory['validation_overrides'] = {'expected_runs': args.expected_runs, 'expected_seeds': args.expected_seeds}
    reader.inventory['implementation_sha256'] = {
        source.name: hashlib.sha256(source.read_bytes()).hexdigest()
        for source in sorted(Path(__file__).parent.glob('*.py'))
    }
    # Saved tables remain explicitly marked as unfiltered source evidence.
    reader.inventory['saved_aggregates_scope'] = 'entire discovered tree; not filtered or recomputed'
    export_all(output, records, summaries, model_usage(records), diagnostics, reader.inventory, reader.saved_tables, formats)
    counts = Counter(item['code'] for item in diagnostics.items)
    for code, count in sorted(counts.items()):
        example = next(item for item in diagnostics.items if item['code'] == code)
        message = example['message']
        preview = message[:350] + '… (see audit.json)' if len(message) > 350 else message
        print(f'WARNING {code} ({count}): {example["source_path"]}: {preview}', file=sys.stderr)
    if counts:
        print(f'WARNING Full diagnostic list: {output / "audit.json"}', file=sys.stderr)
    print(f'{len(records)} records; {len(summaries)} groups; {len(diagnostics.items)} warnings; output: {output}')
    return 2 if args.strict and diagnostics.items else 0

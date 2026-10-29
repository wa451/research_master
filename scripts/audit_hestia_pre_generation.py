#!/usr/bin/env python3
"""Offline Hestia C1/M5 audit with frozen historical inputs and protected outputs."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from scripts.audit_c1_h7_h3 import guard, inventory, sha, write_csv, write_json
from scripts.audit_stn_boundary_inputs import csv_events, definitions, raw_points
from scripts.audit_support.reviewer_c1 import production_payload
from scripts.audit_support.stn_boundary import (
    BANDS, artificial_edges, compare_json, corrected_stats, diff, dump, legacy_stats, payload,
)
from smart_home_sim.experiments.artifacts import verify_files
from smart_home_sim.experiments.plan import load_plan


def compare_fixed_input(csv_path, table, plan):
    """A=historical preprocessing+legacy kernel; B=C1 only; C=C1+stable ties."""
    columns, mapping, state_definitions = definitions(table)
    result = {}
    for order in ('visualizer', 'stable'):
        events = csv_events(csv_path, columns, tie_order=order)
        points, spans = raw_points(events, columns, mapping, plan['hamming_threshold'],
                                   plan['train_days'], plan['smoothing_window_sec'])
        bands = {}
        for band in BANDS:
            graph, stats = production_payload(columns, mapping, spans, band)
            dwell, pairs, days = corrected_stats(spans, band)
            assert days == stats.num_days and dict(dwell) == {k:v for k,v in stats.durations.items() if v}
            assert payload(state_definitions, dwell, pairs, days) == graph
            old_dwell, old_pairs, old_days, _ = legacy_stats(points, band)
            bands[band] = dict(graph=graph, old_graph=payload(state_definitions,old_dwell,old_pairs,old_days),
                count=sum(pairs.values()), old_count=sum(old_pairs.values()), dwell=sum(stats.durations.values()),
                old_dwell=sum(old_dwell.values()), days=days,
                artificial=len(artificial_edges(points,spans,band)))
        result[order] = bands
    return result


def audit(output, commit, counters):
    current = load_plan(ROOT/'Hestia/examples/experiments/noise_free.yaml')
    source_hashes = {}
    def source(path):
        if path.is_file(): source_hashes[str(path.relative_to(ROOT))] = sha(path)
    for directory in ('Hestia/src/smart_home_sim/experiments','src/behavior_pattern_mining','scripts/audit_support'):
        for path in (ROOT/directory).rglob('*.py'): source(path)
    for relative in ('scripts/audit_hestia_pre_generation.py','scripts/audit_stn_boundary_inputs.py',
                     'scripts/audit_c1_h7_h3.py','Hestia/examples/experiments/noise_free.yaml',
                     'Hestia/examples/experiments/noise_free_duration.yaml'):
        source(ROOT/relative)
    cache, rows, details, preparations, missing = {}, [], [], [], []
    for model in ('gpt-5.6-sol','claude-fable-5'):
        base = ROOT/'output'/model/'9_hestia'
        for marker in sorted(base.rglob('prepared.json')):
            run = marker.parent
            plan_payload = json.loads((run/'run.json').read_text())['plan']
            analysis = run/'analysis'
            table, events = analysis/'states.txt', analysis/'train.csv'
            if not table.exists() or not events.exists():
                missing.append(dict(run=str(run.relative_to(ROOT)),reason='saved_training_inputs_missing'))
                continue
            generated = json.loads((run/'generated.json').read_text())
            prepared = json.loads(marker.read_text())
            verify_files(run,generated['files'])
            verify_files(run,prepared['files'])
            relative = run.relative_to(base)
            artifact = ROOT/'results'/model/'9_hestia'/relative.parts[0]/'artifacts'/Path(*relative.parts[1:])/'predictions/llm'
            request = artifact/'request.json'
            fingerprint = json.loads(request.read_text()) if request.exists() else None
            if fingerprint is not None and fingerprint['prepared_sha256'] != sha(marker):
                raise ValueError(f'prepared request fingerprint mismatch: {request}')
            for path in (marker,run/'run.json',run/'generated.json',events,table,analysis/'prompt.md',
                         analysis/'llm_settings.json',request): source(path)
            key = (sha(events),sha(table),plan_payload['train_days'],plan_payload['hamming_threshold'],plan_payload['smoothing_window_sec'])
            if key not in cache: cache[key] = compare_fixed_input(events,table,plan_payload)
            compared = cache[key]
            settings = json.loads((analysis/'llm_settings.json').read_text())
            recorded_model = None
            model_metadata = artifact/'model_metadata.json'
            if model_metadata.exists():
                source(model_metadata)
                recorded_model = json.loads(model_metadata.read_text()).get('model_id')
            actual_requests = sorted(str(p.relative_to(ROOT)) for p in (artifact/'requests').glob('*.json'))
            for path in actual_requests: source(ROOT/path)
            old_params = {name:plan_payload[name] for name in ('n_states','hamming_threshold','smoothing_window_sec','llm_runs')}
            current_params = {name:getattr(current,name) for name in old_params}
            preparations.append(dict(model=model,run=str(run.relative_to(ROOT)),legacy_parameters=old_params,
                current_formal_parameters=current_params,train_days=plan_payload['train_days'],
                requires_fresh_preparation=True,reason='changed research provenance; fixed-table diagnostic is not new-formal preparation',
                historical_request_fingerprint_present=fingerprint is not None,
                actual_application_requests=actual_requests,recorded_actual_model=recorded_model,
                legacy_saved_model_setting=settings['model']))
            for band in BANDS:
                path = analysis/'networks'/f'state_transition_{band}.json'
                source(path)
                before_raw = path.read_bytes(); before = json.loads(before_raw)
                historical, stable = compared['visualizer'][band], compared['stable'][band]
                reproduction = compare_json(before_raw,dump(historical['old_graph']))
                verified = reproduction in ('Byte-for-byte identical','Semantic JSON identical')
                boundary, corrected = historical['graph'],stable['graph']
                difference = diff(before,boundary)
                assert not difference['state_definition_changes']
                target = output/'corrected_stn'/model/relative/f'state_transition_{band}.json'
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(dump(corrected,True))
                rows.append(dict(model=model,run=str(relative),time_band=band,
                    train_days=plan_payload['train_days'],test_days=plan_payload['test_days'],
                    n_states=plan_payload['n_states'],hamming_threshold=plan_payload['hamming_threshold'],
                    smoothing_seconds=plan_payload['smoothing_window_sec'],llm_runs=plan_payload['llm_runs'],
                    saved_sha256=sha(path),corrected_sha256=sha(target),table_sha256=sha(table),
                    legacy_reproduction=reproduction,c1_only_comparison=compare_json(before_raw,dump(boundary)) if verified else 'INDETERMINATE',
                    c1_plus_stable_order_comparison=compare_json(before_raw,dump(corrected)),
                    stable_order_changes_json=boundary!=corrected,
                    nodes_before=len(before['nodes']),nodes_after=len(corrected['nodes']),
                    edges_before=len(before['edges']),edges_after=len(corrected['edges']),
                    transitions_before=historical['old_count'] if verified else None,
                    transitions_c1_only=historical['count'],transitions_current=stable['count'],
                    artificial_before=historical['artificial'] if verified else None,artificial_after=0,
                    dwell_seconds_before=historical['old_dwell'] if verified else None,dwell_seconds_after=stable['dwell'],
                    historical_request_verdict='INDETERMINATE' if not actual_requests else 'candidate_records_require_separate_validation',
                    recommendation='fresh_formal_preparation_then_regenerate'))
                details.append(dict(model=model,run=str(relative),band=band,legacy_reproduction=reproduction,
                    c1_only=difference,c1_and_stable=diff(before,corrected)))
            print(f'Hestia {model}/{relative}: fixed-input audit complete',flush=True)
    write_csv(output/'hestia_stn_diff.csv',rows)
    write_json(output/'hestia_stn_details.json',details)
    write_json(output/'hestia_preparation_inventory.json',preparations)
    manifest=dict(version='hestia-pre-generation-v1',source_commit=commit,source_sha256=source_hashes,safety=counters,
        saved_runs=len(preparations),stn_rows=len(rows),distinct_fixed_training_inputs=len(cache),missing=missing,
        c1_reproductions=dict(Counter(r['legacy_reproduction'] for r in rows)),
        c1_differences=dict(Counter(r['c1_only_comparison'] for r in rows)),
        stable_order_changed_rows=sum(r['stable_order_changes_json'] for r in rows),
        artificial_before=sum(r['artificial_before'] or 0 for r in rows),artificial_after=0,
        new_formal_parameters=current.model_dump(mode='json'),
        fixed_table_only=True,new_formal_input_prepared=False,patterns_regenerated=False,
        interpretation='C1 is isolated using historical tie order; current stable sort is reported separately; old K/h/smoothing unchanged in comparisons; actual historical request bytes not inferred from fingerprints')
    write_json(output/'audit_manifest.json',manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,default=ROOT/'results/reviewer_pre_generation_20261030')
    parser.add_argument('--source-commit',required=True)
    parser.add_argument('--stage',choices=('audit','verify','all'),default='all')
    args=parser.parse_args();output=args.output_dir.resolve()
    if output.parent != ROOT/'results' or not output.name.startswith('reviewer_pre_generation_'):
        raise ValueError('use a fresh dedicated pre-generation audit directory')
    baseline=output/'protected_inventory_before.json'
    if not baseline.exists():
        if output.exists():raise ValueError('output already exists without a baseline; use a fresh directory')
        output.mkdir()
        write_json(baseline,inventory(output))
    counters=guard(output)
    if args.stage in ('audit','all'):audit(output,args.source_commit,counters)
    if args.stage in ('verify','all'):
        before=json.loads(baseline.read_text());after=inventory(output)
        preparation=output/'formal_preparation.json'
        permitted=json.loads(preparation.read_text()).get('permitted_new_artifact_roots',[]) if preparation.exists() else []
        if any(key==prefix or key.startswith(prefix+'/') for key in before for prefix in permitted):
            raise ValueError('new preparation roots overlapped protected baseline files')
        after={key:value for key,value in after.items() if not any(key==prefix or key.startswith(prefix+'/') for prefix in permitted)}
        changed=sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k))
        write_json(output/'preservation_check.json',dict(files_before=len(before),files_after=len(after),changed_files=changed,unchanged=not changed))
        if changed:raise RuntimeError(f'protected artifact changes: {changed[:5]}')
    write_json(output/f'safety_{args.stage}.json',counters)
    print(json.dumps(dict(stage=args.stage,safety=counters)),flush=True)


if __name__ == '__main__':main()

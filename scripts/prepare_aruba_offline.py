#!/usr/bin/env python3
"""Prepare fixed-table Aruba inputs in a fresh namespace using native sparse functions."""
from __future__ import annotations
import argparse
import csv
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
from scripts.audit_c1_h7_h3 import sha,write_json
from scripts.prepare_hestia_offline import offline_guard
from src.behavior_pattern_mining.evaluation.adl import (
    _load_mapped_binary_events,_build_one_second_sensor_updates,
    _build_delayed_off_intervals_by_sensor,_build_state_intervals_from_sensor_boundaries,
    load_sensor_id_map,write_state_series_csv,
)
from src.behavior_pattern_mining.states.state_mapping import load_state_mapping
import json


def fixed_table_series(source, table, sensor_map, h, smoothing, cache):
    columns,mapping=load_state_mapping(table)
    key=(str(source.resolve()),str(sensor_map.resolve()),tuple(columns),smoothing)
    if key not in cache:
        events=_load_mapped_binary_events(source,load_sensor_id_map(sensor_map),columns)
        start,end,updates=_build_one_second_sensor_updates(events,None)
        sensors=_build_delayed_off_intervals_by_sensor(columns,updates,start,end,smoothing)
        cache[key]=(start,end,sensors)
    start,end,sensors=cache[key]
    spans=_build_state_intervals_from_sensor_boundaries(sensors,columns,mapping,h,start,end)
    assert spans[0].start_time==start and spans[-1].end_time==end
    return spans


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-dir',required=True,type=Path)
    parser.add_argument('--source-commit',required=True)
    args=parser.parse_args();audit=args.audit_dir.resolve()
    protocol=json.loads((ROOT/'configs/regeneration_protocol_20261030.json').read_text())
    from src.behavior_pattern_mining.generation_release import active_release
    from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import write_14_preparation
    release=active_release()
    if not release or release['payload']['source_commit'] != args.source_commit:
        raise ValueError('matching formal release and source commit are required')
    namespace=protocol['protocol_id'];models=('gpt-5.6-sol','claude-fable-5')
    roots=[ROOT/'output'/model/namespace for model in models]
    marker=audit/'formal_preparation_aruba.json'
    if marker.exists() or any(p.exists() for p in roots):raise ValueError('Aruba preparation requires fresh owned output namespaces')
    counters=offline_guard([audit,*roots])
    source=ROOT/'new_labeled_data/aruba.txt';sensor_map=ROOT/'configs/aruba_sensor_map_individual.json'
    source_hash=sha(source);sensor_map_hash=sha(sensor_map)
    old_audit=audit.parent/'reviewer_c1_h7_h3_audit'
    with (old_audit/'c1_stn_diff.csv').open() as stream:
        historical={(r['condition'],r['time_band']):r for r in csv.DictReader(stream)}
    record=dict(source_commit=args.source_commit,frozen_source_root=str(ROOT),namespace=namespace,
        source_sha256=source_hash,sensor_map_sha256=sensor_map_hash,raw_source=str(source),
        preprocessing='native sparse 1-second sample-and-hold; delayed OFF 5 seconds; fixed saved 14-day state tables',
        source_preprocessing_cache='model-independent native sensor intervals only; no state extraction or ADL labels',
        permitted_new_artifact_roots=[str(p.relative_to(ROOT)) for p in roots],safety=counters,states=[],
        llm_patterns_generated=False,metrics_computed=False)
    write_json(marker,record);cache={};training_check_cache={}
    for k in protocol['aruba']['n_states']:
        for h in protocol['aruba']['hamming_thresholds']:
            condition=f'aruba_individual_{k}_{h}_14days';table=ROOT/'state'/f'{condition}.txt'
            expected=historical[(condition,'Morning')]
            if sha(table)!=expected['table_sha256']:raise ValueError(f'state table changed after C1 audit: {table}')
            spans=fixed_table_series(source,table,sensor_map,h,protocol['aruba']['smoothing_window_sec'],cache)
            for model,root in zip(models,roots):
                state=root/f'6_adl_evaluation_{condition}'/'state_series.csv'
                if model==models[0]:write_state_series_csv(spans,state)
                else:
                    state.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(roots[0]/f'6_adl_evaluation_{condition}'/'state_series.csv',state)
                inputs=root/'inputs'/condition;inputs.mkdir(parents=True,exist_ok=True)
                shutil.copy2(table,inputs/'states.txt')
                networks={}
                for band in protocol['time_bands']:
                    original=old_audit/'corrected_stn'/condition/f'state_transition_{band}.json'
                    if sha(original)!=historical[(condition,band)]['corrected_stn_sha256']:raise ValueError('audited STN changed')
                    target=inputs/original.name;shutil.copy2(original,target);networks[target.name]=sha(target)
                row=dict(model=model,condition=condition,state_series=str(state.relative_to(ROOT)),state_series_sha256=sha(state),
                    state_table=str((inputs/'states.txt').relative_to(ROOT)),state_table_sha256=sha(inputs/'states.txt'),
                    network_dir=str(inputs.relative_to(ROOT)),networks=networks,
                    interval_count=len(spans),period_start=spans[0].start_time.isoformat(),period_end_exclusive=spans[-1].end_time.isoformat())
                write_json(inputs/'input_preparation.json',row)
                write_14_preparation(source, sensor_map, inputs, state, release, k, h, mapping_spans=spans, training_check_cache=training_check_cache)
                record['states'].append(row)
            write_json(marker,record)
            print(f'Aruba K={k}, h={h}: {len(spans)} intervals prepared for both models',flush=True)
    if sha(source)!=source_hash or sha(sensor_map)!=sensor_map_hash:raise ValueError('raw source/map changed during preparation')
    record['status']='complete';record['sensor_preprocessing_cache_entries']=len(cache)
    write_json(marker,record)
    print(json.dumps(dict(prepared_state_series=len(record['states']),safety=counters)),flush=True)


if __name__=='__main__':main()

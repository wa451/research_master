#!/usr/bin/env python3
"""Prepare fresh formal Hestia inputs, never running baseline/extract/evaluate or APIs."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'Hestia/src'));sys.dont_write_bytecode=True


def offline_guard(roots):
    roots=[p.resolve() for p in roots]
    counts=dict(api_calls=0,network_attempts=0,allowed_python_version_processes=0,denied_processes=0,denied_writes=0)
    def hook(event,args):
        if event in ('socket.connect','socket.connect_ex','socket.getaddrinfo','http.client.connect'):
            counts['network_attempts']+=1;raise RuntimeError('offline preparation forbids network')
        if event=='subprocess.Popen':
            if list(args[1])==[str(ROOT/'.venv/bin/python'),'--version']:
                counts['allowed_python_version_processes']+=1
            else:
                counts['denied_processes']+=1;raise RuntimeError('only local Python version checking is allowed')
        if event in ('os.system','os.posix_spawn','os.exec'):
            counts['denied_processes']+=1;raise RuntimeError('child execution is forbidden')
        paths=[]
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            mode,flags=args[1:]
            if (isinstance(mode,str) and any(c in mode for c in 'wax+')) or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC):paths=[args[0]]
        elif event in ('os.remove','os.rmdir','os.mkdir','os.rename','os.link','os.symlink'):
            paths=list(args[:2] if event in ('os.rename','os.link','os.symlink') else args[:1])
        for value in paths:
            path=Path(os.fsdecode(value)).resolve()
            if not any(path==root or root in path.parents for root in roots):
                counts['denied_writes']+=1;raise RuntimeError(f'write outside fresh namespaces: {path}')
    sys.addaudithook(hook)
    return counts


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-dir',type=Path,default=ROOT/'results/reviewer_pre_generation_20261030')
    parser.add_argument('--source-commit',required=True)
    parser.add_argument('--namespace',default='full_regeneration_20261030')
    parser.add_argument('--duration',action='store_true',help='Prepare the fixed 3/7/14/28-day windows with shared Day 29-35 test.')
    parser.add_argument('--record-name',default='formal_preparation.json',help='Separate formal_preparation*.json record for a new frozen source.')
    parser.add_argument('--resume',action='store_true',help='Resume only this recorded fresh preparation; native hashes must still agree.')
    args=parser.parse_args()
    from src.behavior_pattern_mining.evaluation.evaluation6_manifest import validate_artifact_namespace
    validate_artifact_namespace(args.namespace)
    audit=args.audit_dir.resolve()
    if not (audit/'protected_inventory_before.json').exists():raise ValueError('capture the audit baseline first')
    models=('gpt-5.6-sol','claude-fable-5')
    targets=[ROOT/'output'/model/'9_hestia'/args.namespace for model in models]
    if Path(args.record_name).name!=args.record_name or not args.record_name.startswith('formal_preparation') or not args.record_name.endswith('.json'):
        raise ValueError('record-name must be a formal_preparation*.json basename')
    marker=audit/args.record_name
    previous=json.loads(marker.read_text()) if marker.exists() else None
    if previous and not args.resume:raise ValueError('use --resume for the recorded preparation')
    if args.resume and not previous:raise ValueError('no owned preparation record to resume')
    if not previous and any(path.exists() for path in targets):raise ValueError('preparation targets must be new directories')
    if previous and previous['namespace']!=args.namespace:raise ValueError('namespace differs from the recorded preparation')
    os.environ['MPLCONFIGDIR']=str(audit/'matplotlib_cache')
    from smart_home_sim.experiments.artifacts import generate,write_json,file_hash
    from smart_home_sim.experiments.plan import load_plan
    from smart_home_sim.experiments import research, research_worker
    from scripts.audit_c1_h7_h3 import write_json as save_json
    # Imports/font discovery finish before guarding native execution. The guarded
    # work reuses the exact worker prepare function, in process, to forbid extract.
    counts=offline_guard([audit,*targets])
    plan=load_plan(ROOT/'Hestia/examples/experiments'/('noise_free_duration.yaml' if args.duration else 'noise_free.yaml'))
    record=dict(source_commit=args.source_commit,created_at=datetime.now(timezone.utc).isoformat(),
        namespace=args.namespace,plan=plan.model_dump(mode='json'),duration_windows=[3,7,14,28] if args.duration else None,safety=counts,runs=[],
        permitted_new_artifact_roots=[str(p.relative_to(ROOT)) for p in targets],
        llm_patterns_generated=False,frequency_patterns_generated=False,
        worker_mode='native prepare worker in-process; only local --version subprocess permitted')
    if previous:
        if previous['plan']!=record['plan'] or previous['permitted_new_artifact_roots']!=record['permitted_new_artifact_roots']:
            raise ValueError('recorded plan/artifact roots changed')
        record['previous_preparation_source_commit']=previous['source_commit']
    record['frozen_source_root']=str(ROOT)
    save_json(marker,record)
    def worker(action,run,root,run_id=1,llm_output_dir=None,expected_model_id=None):
        if action!='prepare' or llm_output_dir is not None:raise RuntimeError('only prepare is permitted')
        with patch.object(sys,'argv',['research_worker','prepare','--research-root',str(root),'--run',str(run)]):
            research_worker.main()
    with patch.object(research,'_worker',worker):
        for model,target in zip(models,targets):
            if args.duration:
                from smart_home_sim.experiments.duration import generate_duration
                runs=generate_duration(plan,target,[3,7,14,28])
            else:
                runs=generate(plan,target)
            for run in runs:
                research.prepare(run,ROOT)
                research.verify_prepared(run)
                record['runs'].append(dict(model=model,run=str(Path('output')/model/'9_hestia'/args.namespace/run.relative_to(target.resolve())),
                    generated_sha256=file_hash(run/'generated.json'),prepared_sha256=file_hash(run/'prepared.json'),
                    state_table_sha256=file_hash(run/'analysis/states.txt'),
                    networks={p.name:file_hash(p) for p in sorted((run/'analysis/networks').glob('*.json'))}))
                save_json(marker,record)
                print(f'Prepared {model}/{run.parent.name}/{run.name}',flush=True)
    record['status']='complete'
    save_json(marker,record)
    print(json.dumps(dict(prepared_runs=len(record['runs']),safety=counts)),flush=True)


if __name__=='__main__':main()

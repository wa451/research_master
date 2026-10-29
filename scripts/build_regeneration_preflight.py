#!/usr/bin/env python3
"""Verify prepared inputs and build unsent generation contracts, with no API calls."""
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
from scripts.audit_c1_h7_h3 import sha,write_json
from scripts.prepare_hestia_offline import offline_guard
from src.behavior_pattern_mining.generation_release import active_release,check_release,RELEASE_ENV
from src.behavior_pattern_mining.llm import pattern_extractor as extractor
from src.behavior_pattern_mining.llm.client import resolve_llm_runtime_config
from src.behavior_pattern_mining.llm.provenance import generation_contract,ensure_generation_contract
from src.behavior_pattern_mining.evaluation.evaluation9_hestia import build_commands
from src.behavior_pattern_mining.evaluation.evaluation9_duration import build_duration_commands
from smart_home_sim.experiments.research import verify_prepared,extraction_budget,research_provenance


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release',required=True,type=Path)
    parser.add_argument('--audit-dir',required=True,type=Path)
    args=parser.parse_args();audit=args.audit_dir.resolve();release_path=args.release.resolve()
    counters=offline_guard([audit])
    native_source=research_provenance(ROOT)
    release=check_release(release_path,ROOT);protocol=release['payload']['protocol'];namespace=protocol['protocol_id']
    report=dict(version='regeneration-preflight-v1',created_at=datetime.now(timezone.utc).isoformat(),
        release_sha256=release['sha256'],frozen_source_root=str(ROOT),source_commit=release['payload']['source_commit'],
        safety=counters,actual_requests_sent=False,actual_response_records_created=False,
        run_ids=protocol['run_ids'],label_mode='nine',wakeup_event_definition=protocol['wakeup']['event_definition'],
        new_event10_f1=None,aruba_selection=[],hestia_prepared=[],deferred_after_selection=['Full/Strict both models','Evaluation 8','SwitchBot'],
        model_environments={},non_api_commands=[],hestia_budget_only_commands=[],unsent_contracts=[])
    model_names={'us.openai.gpt-5.6-sol':'gpt-5.6-sol','us.anthropic.claude-fable-5':'claude-fable-5'}
    def runtime(model):
        environment={'LLM_PROVIDER':'bedrock','BEDROCK_MODEL_ID':model,'BEDROCK_REGION':protocol['runtime']['region_name'],RELEASE_ENV:str(release_path)}
        report['model_environments'][model]=environment
        return environment
    def config(model):
        p=protocol['runtime']
        result=resolve_llm_runtime_config(default_provider='bedrock',gemini_model_name='unused',temperature=0.2,
            bedrock_region=p['region_name'],bedrock_model_id=model,bedrock_max_tokens=p['max_tokens'],bedrock_estimated_output_tokens=None)
        if result.model_name!=model:raise ValueError('preflight resolved an unexpected model')
        active_release(result)
        return result
    def contract(config_,files,days,k,h,target,key,prompt=None):
        if prompt is not None:
            with patch.object(extractor,'PROMPT_TEMPLATE',prompt):
                messages={p.name:extractor.build_mode_user_message(p) for p in files}
        else:messages={p.name:extractor.build_mode_user_message(p) for p in files}
        value=generation_contract(config_,messages,dict(days=days,K=k,h=h,max_parse_retries=extractor.MAX_PARSE_RETRIES))
        ensure_generation_contract(target,value,existing_outputs=list(target.glob('llm_mode_records_run*/*.json'))+list(target.glob('llm_sequences_modes_*.json')),read_only=True)
        destination=audit/'unsent_contracts'/f'{key}.json';destination.parent.mkdir(parents=True,exist_ok=True)
        write_json(destination,dict(sent=False,planned_output=str(target),contract=value))
        report['unsent_contracts'].append(dict(key=key,path=str(destination),sha256=sha(destination)))
    aruba=json.loads((audit/'formal_preparation_aruba.json').read_text())
    if aruba.get('status')!='complete':raise ValueError('Aruba preparation incomplete')
    prepared_states={(r['model'],r['condition']):r for r in aruba['states']}
    model=protocol['aruba']['selection_model'];name=model_names[model]
    results=ROOT/'results'/name/namespace;output=ROOT/'output'/name/namespace
    with patch.dict(os.environ,runtime(model)):
        cfg=config(model)
        for k in protocol['aruba']['n_states']:
            for h in protocol['aruba']['hamming_thresholds']:
                condition=f'aruba_individual_{k}_{h}_14days';directory=output/'inputs'/condition
                prepared_state=prepared_states[(name,condition)]
                files=extractor.find_mode_json_files(directory)
                if {p.stem.removeprefix('state_transition_') for p in files}!=set(protocol['time_bands']):raise ValueError(f'missing audited band: {directory}')
                target=results/condition
                contract(cfg,files,14,k,h,target,f'aruba_sol_{k}_{h}')
                command=[str(ROOT/'.venv/bin/python'),str(ROOT/'scripts/run_llm_extraction.py'),'--days','14','--n-states',str(k),'--hamming-threshold',str(h),'--sensor-representation','individual','--run-ids',*[str(r) for r in protocol['run_ids']],'--input-modes-dir',str(directory),'--output-dir',str(target),'--expected-model-id',model]
                state=output/f'6_adl_evaluation_{condition}'/'state_series.csv'
                prep=[str(ROOT/'.venv/bin/python'),str(ROOT/'scripts/evaluate_adl_labels.py'),'--labeled-casas',str(ROOT/'new_labeled_data/aruba.txt'),'--state-table',str(ROOT/'state'/f'{condition}.txt'),'--sensor-map',str(ROOT/'configs/aruba_sensor_map_individual.json'),'--hamming-threshold',str(h),'--state-series-preprocessing','network-equivalent','--smoothing-window-sec','5','--state-series-only','--write-state-series',str(state),'--output-dir',str(state.parent)]
                report['aruba_selection'].append(dict(K=k,h=h,stn_sha256={p.name:sha(p) for p in files},table_sha256=sha(directory/'states.txt'),generation_command=command,state_series=str(state),state_series_ready=state.exists()))
                if not state.exists():report['non_api_commands'].append(prep)
                elif sha(state)!=prepared_state['state_series_sha256']:raise ValueError('prepared state-series checksum mismatch')
    score=[str(ROOT/'.venv/bin/python'),str(ROOT/'scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py'),'--dataset','aruba','--sensor-representation','individual','--days','14','--runs','5','--n-states-list',*[str(k) for k in protocol['aruba']['n_states']],'--hamming-thresholds',*[str(h) for h in protocol['aruba']['hamming_thresholds']],'--artifact-namespace',namespace,'--patterns-template',str(results/'aruba_individual_{n_states}_{hamming_threshold}_{days}days/llm_sequences_modes_{n_states}_{hamming_threshold}_{days}days_{run}.json'),'--state-series-template',str(output/'6_adl_evaluation_aruba_individual_{n_states}_{hamming_threshold}_{days}days/state_series.csv'),'--labeled-casas',str(ROOT/'new_labeled_data/aruba.txt'),'--output-dir',str(results/'evaluation7_validation'),'--label-mode','nine','--split-mode','holdout']
    report['aruba_validation_score_command']=score
    paired_inputs={}
    for filename,kind in [('formal_preparation_final.json','full'),('formal_preparation_duration.json','duration')]:
        prepared=json.loads((audit/filename).read_text())
        if prepared.get('status')!='complete':raise ValueError(f'preparation incomplete: {filename}')
        for row in prepared['runs']:
            run=ROOT/row['run'];verify_prepared(run)
            if json.loads((run/'prepared.json').read_text())['research']!=native_source:
                raise ValueError('prepared Hestia inputs do not match the frozen research code/settings')
            settings=json.loads((run/'run.json').read_text())['plan']
            model=next(model for model,name in model_names.items() if name==row['model'])
            relative=run.relative_to(ROOT/'output'/row['model']/'9_hestia'/prepared['namespace'])
            pair_key=(kind,str(relative));signature=(row['state_table_sha256'],row['networks'])
            if pair_key in paired_inputs and paired_inputs[pair_key]!=signature:
                raise ValueError('model-specific Hestia inputs differ for the same controlled condition/seed')
            paired_inputs[pair_key]=signature
            target=ROOT/'results'/row['model']/namespace/'9_hestia'/kind/'artifacts'/relative/'predictions/llm'
            with patch.dict(os.environ,runtime(model)):
                cfg=config(model)
                files=extractor.find_mode_json_files(run/'analysis/networks')
                contract(cfg,files,settings['train_days'],settings['n_states'],settings['hamming_threshold'],target,
                    f"hestia_{row['model']}_{kind}_{str(relative).replace('/','_')}",(run/'analysis/prompt.md').read_text())
            report['hestia_prepared'].append(dict(kind=kind,model=row['model'],run=str(run),prepared_sha256=sha(run/'prepared.json'),llm_output=str(target),native_budget=extraction_budget(run,target.parent.parent)))
        for model,name in model_names.items():
            experiment=ROOT/'output'/name/'9_hestia'/prepared['namespace'];result=ROOT/'results'/name/namespace/'9_hestia'/kind
            builder=build_duration_commands if kind=='duration' else build_commands
            kwargs=dict(stage='budget',hestia_root=ROOT/'Hestia',experiment=experiment,output_dir=result,allow_api=False,model_id=model)
            if kind=='duration':kwargs.update(plan=ROOT/'Hestia/examples/experiments/noise_free_duration.yaml',train_days=[3,7,14,28])
            report['hestia_budget_only_commands'].extend(builder(**kwargs))
    report['aruba_fresh_mode_call_upper_bound']=len(report['aruba_selection'])*len(protocol['run_ids'])*len(protocol['time_bands'])
    report['hestia_duration_fresh_mode_call_upper_bound']=sum(row['kind']=='duration' for row in report['hestia_prepared'])*len(protocol['run_ids'])*len(protocol['time_bands'])
    report['full_hestia_is_separate_from_paired_duration']=True
    report['paired_model_input_checks']=len(paired_inputs)
    report['pending_non_api_stage']='Aruba state preparation required' if report['non_api_commands'] else None
    write_json(audit/'regeneration_preflight.json',report)
    print(json.dumps(dict(aruba_conditions=len(report['aruba_selection']),hestia_prepared_runs=len(report['hestia_prepared']),unsent_contracts=len(report['unsent_contracts']),safety=counters)),flush=True)


if __name__=='__main__':main()

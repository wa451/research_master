#!/usr/bin/env python3
"""Offline C1/H7/H3 audit. Writes only a fresh dedicated audit directory."""
from __future__ import annotations

import argparse
from collections import defaultdict, Counter
from datetime import datetime, timezone, timedelta
import csv
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode=True

from scripts.audit_support.reviewer_c1 import run_c1
from scripts.audit_support.reviewer_scoring import run_scoring
from src.behavior_pattern_mining.evaluation.adl import parse_labeled_casas_intervals, parse_timestamp
from src.behavior_pattern_mining.evaluation.wakeup import infer_wakeup_events, DEFINITION_VERSION


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for part in iter(lambda:stream.read(1024*1024),b''):h.update(part)
    return h.hexdigest()


def inventory(output):
    return {str(p.relative_to(ROOT)):{"bytes":p.stat().st_size,"sha256":sha(p)}
            for folder in ('results','output','picture','state','new_labeled_data','data')
            for p in sorted((ROOT/folder).rglob('*'))
            if p.is_file() and output not in p.parents and '__pycache__' not in p.parts}


def guard(output):
    counts={"api_calls":0,"network_attempts":0,"process_attempts":0,"denied_writes":0}
    def hook(event,args):
        if event in ('socket.connect','socket.connect_ex','socket.getaddrinfo','http.client.connect'):
            counts['network_attempts']+=1
            raise RuntimeError('audit forbids network/API calls')
        if event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec'):
            counts['process_attempts']+=1
            raise RuntimeError('audit forbids child processes')
        targets=[]
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            mode,flags=args[1:]
            if (isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)):
                targets=[args[0]]
        elif event in ('os.remove','os.rmdir','os.mkdir','os.link','os.symlink','os.rename'):
            targets=list(args[:2] if event in ('os.rename','os.link','os.symlink') else args[:1])
        for target in targets:
            p=Path(os.fsdecode(target)).resolve()
            if p!=output and output not in p.parents:
                counts['denied_writes']+=1
                raise RuntimeError(f'audit cannot change protected path: {p}')
    sys.addaudithook(hook)
    return counts


def write_json(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf-8')


def write_csv(path,rows):
    fields=list(dict.fromkeys(key for row in rows for key in row))
    with path.open('w',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields or ['status'])
        writer.writeheader();writer.writerows(rows)


def aggregate_runs(rows):
    groups=defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in ('evaluation','model','method','condition','variant'))].append(row)
    result=[]
    for key,values in sorted(groups.items()):
        record=dict(zip(('evaluation','model','method','condition','variant'),key))
        record['runs']=len(values)
        for metric in ('precision','recall','f1','jaccard','exact_set_match','patterns','occurrences','na_patterns','non_evaluable_patterns'):
            scores=[r[metric] for r in values if r.get(metric) is not None]
            record[metric+'_mean']=statistics.fmean(scores) if scores else None
            record[metric+'_std']=statistics.stdev(scores) if len(scores)>1 else None
        result.append(record)
    return result


def markdown_table(rows,columns):
    return '\n'.join(['| '+' | '.join(columns)+' |','|'+'---|'*len(columns)]+[
        '| '+' | '.join(str(row.get(k,'')) for k in columns)+' |' for row in rows])


def baseline_comparison(rows):
    """Check the counterfactual against saved scores; discrepancies remain explicit."""
    result=[]
    for row in rows:
        if row['variant'] != 'legacy_h7_legacy10':
            continue
        base=ROOT/'results'/row['model']
        if row['evaluation']=='6 Full':
            path=base/'6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json'
            key='direct_log_baseline' if row['method']=='llm_only' else 'proposed'
            saved=json.loads(path.read_text())['methods'][key]
        elif row['evaluation']=='6 Strict':
            path=base/'6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_summary.json'
            saved=json.loads(path.read_text())['methods'][row['method']+'_strict']
        else:
            path=base/'7_param_search_14d_5runs_individual_holdout/evaluation7_summary.json'
            saved=next(x for x in json.loads(path.read_text())['conditions'] if x['condition_id']==row['condition'])
        old=saved['mean_multilabel_f1']
        difference=row['f1_mean']-old
        result.append({k:row[k] for k in ('evaluation','model','method','condition')} |
                      dict(saved_f1=old,reconstructed_legacy_f1=row['f1_mean'],difference=difference,
                           reproduces_within_1e_12=abs(difference)<1e-12,source=str(path.relative_to(ROOT))))
    return result


def reports(output,c1,run_rows,pattern_rows,event_rows,frequency,unavailable,gt_audit,manifest):
    # No-occurrence patterns are scored as zero, not N/A. Reconcile diagnostic
    # counters from the native per-pattern statuses (also for phased reloads).
    key=lambda row:tuple(row[k] for k in ('evaluation','model','method','condition'))+(int(row['run']),row['variant'])
    na=Counter(key(row) for row in pattern_rows if int(row['occurrences'])>0 and row['truth_status']=='no_adl_overlap')
    for row in run_rows:
        row['na_patterns']=na[key(row)]
    write_csv(output/'scores_by_run.csv',run_rows)
    aggregated=aggregate_runs(run_rows)
    write_csv(output/'score_summary.csv',aggregated)
    baseline=baseline_comparison(aggregated)
    write_csv(output/'saved_baseline_reproduction.csv',baseline)
    manifest['legacy_baseline_reproduction']=dict(records=len(baseline),discrepancies=sum(not r['reproduces_within_1e_12'] for r in baseline),note='discrepancies are counterfactual limitations, never silently accepted')
    rank_rows=[]
    for variant in sorted({r['variant'] for r in aggregated}):
        eligible=[r for r in aggregated if r['evaluation']=='7' and r['model']=='gpt-5.6-sol' and r['variant']==variant]
        ordered=sorted(eligible,key=lambda r:(-r['f1_mean'],-r['jaccard_mean'],-r['exact_set_match_mean'],int(r['condition'].split('_')[0]),int(r['condition'].split('_')[1])))
        rank_rows.extend(dict(rank=i+1,**r) for i,r in enumerate(ordered))
    write_csv(output/'eval7_rank_comparison.csv',rank_rows)
    request_inventory=[]
    evidence_scopes=[]
    for model in ('gpt-5.6-sol','claude-fable-5'):
        base=ROOT/'results'/model
        directories=[base/condition for condition in sorted({r['condition'] for r in c1 if r['model']==model})]
        directories += [base/'llm_direct_aruba_individual_10_2_14days_time_split',
                        base/'6_strict_ablation/aruba_individual_10_2_14days_holdout_test']
        for directory in directories:
            evidence_scopes.append(str(directory.relative_to(ROOT)))
            request_inventory.extend(str(p.relative_to(ROOT)) for p in directory.rglob('*.json') if 'requests' in p.relative_to(directory).parts)
    manifest['historical_request_evidence_scopes']=evidence_scopes
    manifest['historical_application_request_files_found']=request_inventory
    c1_groups=Counter((r['model'],r['json_comparison']) for r in c1)
    c1_text='# C1: saved STN versus current production kernel\n\n'
    c1_text+='Fixed saved representative tables; K/h, 34-sensor representation and smoothing=5 unchanged. Counts before are reconstructed only when the legacy graph reproduces the saved graph. Production probabilities/dwell/JSON agree with an independent interval oracle.\n\n'
    c1_text+=markdown_table([dict(model=m,comparison=c,count=n) for (m,c),n in sorted(c1_groups.items())],['model','comparison','count'])
    unique_c1={(r['condition'],r['time_band']):r for r in c1}
    artificial=sum(int(r['artificial_occurrences_before'] or 0) for r in unique_c1.values())
    c1_text+=f"\n\nUnique saved STNs: {len(unique_c1)}; artificial legacy occurrences: {artificial}; corrected artificial occurrences: 0. Representative-state/sensor definitions are fixed and asserted unchanged.\n\nFormal K=10/h=2,14-day condition (one shared STN per band):\n\n"
    c1_text+=markdown_table([r for r in c1 if r['model']=='gpt-5.6-sol' and r['condition']=='aruba_individual_10_2_14days'],
        ['time_band','nodes_before','nodes_after','edges_before','edges_after','transition_count_before','transition_count_after','artificial_occurrences_before','dwell_seconds_after'])
    c1_text+=('\n\nNo historical application request records were found in the audited namespaces. ' if not request_inventory else '\n\nCandidate request records were found, but complete historical prompt reconstruction is not verified. ')
    c1_text+='Actual-request verdict INDETERMINATE, reusable-with-proof=0. Saved STN difference is not itself a historical request hash. Changed saved graphs require generation with the corrected input for corrected-input performance; unchanged graphs still need historical request evidence before reuse. See c1_stn_diff.csv and c1_stn_diff_details.json.\n'
    (output/'c1_stn_diff.md').write_text(c1_text)
    selected=[r for r in aggregated if r['evaluation'] in ('6 Full','6 Strict')]
    h7=[r for r in pattern_rows if r['variant']=='fixed_h7_legacy10']
    changed=sum(bool(r['removed_legacy_occurrences'] or r['added_carry_in_occurrences']) for r in h7)
    changed_units=len({tuple(r[k] for k in ('evaluation','model','method','condition','sequence','time_band')) for r in h7 if r['removed_legacy_occurrences'] or r['added_carry_in_occurrences']})
    manifest['scoring_configuration']=dict(match_mode='exact',min_overlap_ratio_for_true_label=0.10,runs_requested=5,aggregation='mean of run means; sample SD',frequency_modes=['fixed','tertile'],frequency_period='full saved state-series period; ADL scoring remains held-out',wakeup_event_support='half-open containment; one-to-one matching',missing_artifacts='reported explicitly, never generated')
    manifest['evaluation_periods']=sorted({(r['evaluation'],r['period_start'],r['period_end']) for r in run_rows})
    manifest['c1_generation_periods']=sorted({(r['generation_start'],r['generation_end']) for r in c1})
    if (output/'preservation_check.json').exists():
        manifest['preservation']=json.loads((output/'preservation_check.json').read_text())
        manifest['preservation_check_sha256']=sha(output/'preservation_check.json')
    manifest.update(h7_changed_pattern_records=changed,h7_changed_sequence_band_units=changed_units,h7_removed_occurrences=sum(r['removed_legacy_occurrences'] for r in h7),
                    h7_added_carry_in_occurrences=sum(r['added_carry_in_occurrences'] for r in h7),gt_audit=gt_audit,
                    evaluation7_best={variant:next((r['condition'] for r in rank_rows if r['variant']==variant and r['rank']==1),None)
                                      for variant in sorted({r['variant'] for r in rank_rows})},unavailable=unavailable)
    dependencies=[
        dict(evaluation='6 Full/Strict',classification='再生成が必要（提案）・再採点のみ必要（LLM-only、過去入力条件は別途確認）',dependency='C1 input; H7 matcher; H3 GT',action='regenerate affected STN-input patterns; diagnostic rescore completed; legacy LLM-only input must be checked separately'),
        dict(evaluation='7 Sol',classification='再生成が必要',dependency='C1 input; H7 matcher; H3 GT',action='regenerate affected inputs and reselect; diagnostic ranks only, no downstream propagation'),
        dict(evaluation='7 Fable',classification='判定不能',dependency='no saved full search',action='indeterminate: model-specific ranking unavailable'),
        dict(evaluation='8',classification='再集計のみ必要（新Eval6後）',dependency='inherits Eval6 details and shared own-ID matcher',action='diagnostic fixed/tertile reaggregation completed on saved Full patterns; redo after final upstream inputs'),
        dict(evaluation='9',classification='判定不能（C1入力差分未監査）・H7/H3は変更不要',dependency='own Hestia metrics.occurrences; shared STN producer',action='H7/H3 no direct dependency; no forced rescore; changed STN/default conditions require separately versioned generation'),
        dict(evaluation='10',classification='変更不要（K/h固定中）',dependency='own date/band segments; no ADL GT',action='H7/H3 no direct dependency; no forced rescore; revisit only if final selected K/h changes'),
    ]
    (output/'evaluation_impact_summary.md').write_text('# Evaluation dependency and rerun plan\n\n'+markdown_table(dependencies,['evaluation','classification','dependency','action'])+'\n')
    final='''# A. 修正状況

| 項目 | 既存修正 | 今回 | 残課題 |
|---|---|---|---|
| C1 | 日/帯/gap・dwellの区間化済み | Aruba固定状態表で本番kernelと独立oracleを照合 | 過去requestは判定不能、再生成未実施 |
| H7 | 不正区間・gap・日/帯越し一致を拒否済み | 帯開始前から続く状態を境界で分割して正当なcarry-in一致を保持、保存パターンを再採点 | 修正入力での最終性能ではない |
| H3 | raw ADLの無条件Wake-upは既修正、旧30分ルールが残存 | 主睡眠終了イベントと9カテゴリ感度を追加、旧30分は明示legacyだけ | イベントと秒割合を統合する新10カテゴリ定義は未確定、独立イベント評価で代替 |

## B. C1の影響

'''+c1_text.split('\n\n',1)[1]+f'''
## C. H7の影響

出現区間が変わったpattern/run/time-bandレコード: {changed}。除外した旧出現: {manifest['h7_removed_occurrences']}、追加したcarry-in出現: {manifest['h7_added_carry_in_occurrences']}。同じ系列の異なるrunを独立recordとして数える。runをまとめた条件・手法・期間別sequence×band単位では{changed_units}件。`h7_matching_diff.csv`を参照。

## D. H3の影響

旧30分の区間proxyと新しい時点イベントは単位が異なる。`ground_truth_audit.json` と `wakeup_events_by_period.json` に主睡眠規則、確認不能、再入眠、昼寝を分けて保存。新10カテゴリF1はN/A（統合未確定）とし、旧10カテゴリF1・新9カテゴリF1・独立event containment P/R/F1を混ぜない。`h3_wakeup_diff.csv`、`eval7_rank_comparison.csv`、`score_summary.csv`を参照。

'''+f"旧30分proxy {gt_audit['legacy_wakeup_interval_proxies']}区間、新confirmed {gt_audit['event_statuses'].get('confirmed',0)}イベント、unknown {gt_audit['event_statuses'].get('unknown',0)}件。棄却理由: {gt_audit['event_reasons']}。\n\nEvaluation 7の診断best: {manifest['evaluation7_best']}。\n\n"+markdown_table(selected,['evaluation','model','method','variant','f1_mean','precision_mean','recall_mean'])+'''

## E. 最終的な再実行計画

`evaluation_impact_summary.md`に評価別の依存と再生成/再採点/再集計/変更不要/判定不能を記録。順位が変わっても今回best manifestや下流条件を書き換えない。

## F. 検証結果

API calls = 0。network・子process・監査先以外への書込みを実行時拒否。入力hash、コードcommitとファイルhashをmanifestへ保存。既存ファイル保護はpreservation_check.jsonを参照。テスト結果は追跡対象の研究報告に記録し、成功を実データ正しさの証明とはしない。
'''
    if (output/'verification_results.json').exists():
        verified=json.loads((output/'verification_results.json').read_text())
        manifest['verification_results']=verified
        manifest['verification_results_sha256']=sha(output/'verification_results.json')
        final+=f"\n検証記録: 親unittest {verified['parent_unittest']['passed']}成功、Hestia pytest {verified['hestia_pytest']['passed']}成功、失敗0。検査時点・commandはverification_results.jsonを参照。旧ファイル{manifest.get('preservation',{}).get('files_before','N/A')}件、変更{len(manifest.get('preservation',{}).get('changed_files',[]))}件。\n"
    (output/'final_report.md').write_text(final)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,default=ROOT/'results/reviewer_c1_h7_h3_audit')
    parser.add_argument('--source-commit',required=True)
    parser.add_argument('--stage',choices=('c1','score','report','verify','all'),default='all')
    args=parser.parse_args()
    output=args.output_dir.resolve()
    if output.parent != ROOT/'results' or not output.name.startswith('reviewer_c1_h7_h3_audit'):
        raise ValueError('a new dedicated reviewer audit directory is required')
    baseline=output/'protected_inventory_before.json'
    if not baseline.exists():
        output.mkdir(parents=True,exist_ok=True)
        write_json(baseline,inventory(output))
    counters=guard(output)
    sources={}
    def source(path):
        if path.is_file(): sources[str(path.relative_to(ROOT))]=sha(path)
    raw_source=ROOT/'new_labeled_data/aruba.txt'
    source(raw_source)
    for folder in ('src/behavior_pattern_mining','scripts/audit_support'):
        for path in (ROOT/folder).rglob('*.py'):source(path)
    source(Path(__file__))
    source(ROOT/'Hestia/src/smart_home_sim/experiments/metrics.py')
    for path in (ROOT/'scripts').glob('evaluate_*.py'):source(path)
    stage=args.stage
    if stage in ('c1','all'):
        c1=run_c1(ROOT,output,source)
        write_csv(output/'c1_stn_diff.csv',c1)
    else:
        c1=list(csv.DictReader((output/'c1_stn_diff.csv').open())) if (output/'c1_stn_diff.csv').exists() else []
    if stage in ('score','all'):
        legacy=parse_labeled_casas_intervals(raw_source,wake_definition='legacy-30m')
        raw=parse_labeled_casas_intervals(raw_source)
        first=last=None
        with raw_source.open() as handle:
            for line in handle:
                parts=line.split()
                if len(parts)>=4:
                    timestamp=parse_timestamp(parts[0],parts[1])
                    first=timestamp if first is None else min(first,timestamp)
                    last=timestamp if last is None else max(last,timestamp)
        observed_end=last+timedelta(microseconds=1)
        all_decisions=infer_wakeup_events(raw,coverage_start=first,coverage_end=observed_end)
        gt=dict(definition_version=DEFINITION_VERSION,observed_start=first,observed_end=observed_end,
                sleep_intervals=sum(a.raw_label=='Sleeping' for a in raw),
                legacy_wakeup_interval_proxies=sum(a.adl_category=='Wake-up' for a in legacy),
                event_statuses=dict(Counter(d.status for d in all_decisions)),
                event_reasons=dict(Counter(d.reason for d in all_decisions)),
                event10_integration='pending: independent event metric plus nine interval categories',
                sleep_day='12:00 to next 12:00; complete coverage required',
                main_sleep='max cumulative sleep of nocturnal episodes intersecting 00:00-06:00; tie earlier start',
                reentry='merge gap <=60m; final <=60m check is redundant by construction except truncation; horizon must be observed',
                threshold_selection='fixed operational clock anchor and requested 60 minutes; no test scores used',
                raw_annotation_warning='one non-positive Sleeping interval is reported/excluded by existing parser; raw file unchanged')
        write_json(output/'ground_truth_audit.json',gt)
        write_csv(output/'wakeup_events.csv',[d.to_dict() for d in all_decisions])
        runs,patterns,events,frequency,missing=run_scoring(ROOT,output,legacy,raw,first,observed_end,source)
        write_csv(output/'h7_matching_diff.csv',patterns)
        write_csv(output/'h3_wakeup_diff.csv',events)
        write_csv(output/'scores_by_run.csv',runs)
        write_csv(output/'evaluation8_frequency_sensitivity.csv',frequency)
        write_json(output/'unavailable.json',missing)
    if stage in ('report','all'):
        runs=list(csv.DictReader((output/'scores_by_run.csv').open())) if stage=='report' else runs
        patterns=list(csv.DictReader((output/'h7_matching_diff.csv').open())) if stage=='report' else patterns
        events=list(csv.DictReader((output/'h3_wakeup_diff.csv').open())) if stage=='report' else events
        if stage=='report':
            for row in runs:
                for key in ('run','precision','recall','f1','jaccard','exact_set_match','patterns','occurrences','na_patterns','non_evaluable_patterns'):
                    row[key]=float(row[key]) if row[key] else None
            for row in patterns:
                for key in ('removed_legacy_occurrences','added_carry_in_occurrences'):row[key]=int(row[key])
            gt=json.loads((output/'ground_truth_audit.json').read_text())
            missing=json.loads((output/'unavailable.json').read_text())
            frequency=[]
        current_sources=dict(sources)
        for previous in output.glob('source_sha256_*.json'):
            sources.update(json.loads(previous.read_text()))
        sources.update(current_sources)
        manifest=dict(audit_version='c1-h7-h3-v1',created_at=datetime.now(timezone.utc).isoformat(),
                      source_commit=args.source_commit,source_sha256=sources,safety=counters,
                      c1_corrected_input_performance=False,diagnostic_saved_patterns_only=True,
                      new_conditions_propagated=False,label_versions=['legacy-30m','main-sleep-event-v1','nine'],
                      new_event10_status='integration_pending_independent_event_fallback')
        manifest['stage_metadata']={p.stem:json.loads(p.read_text()) for p in output.glob('stage_metadata_*.json')}
        reports(output,c1,runs,patterns,events,frequency,missing,gt,manifest)
        write_json(output/'audit_manifest.json',manifest)
    write_json(output/f'stage_metadata_{stage}.json',dict(source_commit=args.source_commit,source_sha256=sources,safety=counters,completed_at=datetime.now(timezone.utc).isoformat()))
    write_json(output/f'source_sha256_{stage}.json',sources)
    write_json(output/f'safety_{stage}.json',counters)
    if stage in ('verify','all'):
        before=json.loads(baseline.read_text());after=inventory(output)
        changed=[k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)]
        write_json(output/'preservation_check.json',dict(files_before=len(before),files_after=len(after),
                   changed_files=sorted(changed),api_calls=0,unchanged=not changed))
        if changed:raise RuntimeError(f'protected files changed: {changed[:5]}')
    print(json.dumps({'stage':stage,'safety':counters}),flush=True)


if __name__=='__main__':main()

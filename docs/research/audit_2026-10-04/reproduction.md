# 監査時点の最小再現

対象commitと観測値は [evidence.json](evidence.json) を参照。リポジトリルートで次のブロックを実行する。実験結果やデータセットを読まず、APIはmockし、書込みは一時ディレクトリだけで行う。環境の依存パッケージが必要。

これは現行挙動を出力する監査probeであり、望ましい挙動をassertする回帰テストではない。将来の修正で値が変わった場合、監査時点のコードでのみ元の観測値を再現できる。confidenceの0.5は「prefix-only windowもprefixの試行数に数える」定義での期待値である。

```bash
.venv/bin/python - <<'PY'
import sys
sys.path.insert(0, str(__import__("pathlib").Path.cwd()))
import contextlib,io,json,tempfile
from pathlib import Path
from datetime import datetime as D,timedelta
from unittest.mock import patch
import pandas as pd
from src.behavior_pattern_mining.visualization.state_transition_visualizer import StateTransitionVisualizer
from src.behavior_pattern_mining.evaluation.adl import StateInterval,PatternRecord,find_exact_occurrences,adl_category_set_for_label
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import occurrence_is_within_time_band
from src.behavior_pattern_mining.evaluation.period_splits import resolve_split
from src.behavior_pattern_mining.evaluation.condition_metrics import compute_all_sequence_stats_by_time_window
from src.behavior_pattern_mining.evaluation.metrics import compute_metrics
from src.behavior_pattern_mining.llm.client import parse_pattern_records
from src.behavior_pattern_mining.evaluation.strict_ablation import normalize_strict_record
from src.behavior_pattern_mining.llm.pattern_extractor import merge_unique_patterns
from src.behavior_pattern_mining.llm.direct_log_extractor import attach_time_period_to_records
from scripts import run_evaluation6_strict_ablation as strict
result={}
v=StateTransitionVisualizer(time_modes={'Morning':('06:00','10:00')})
v.representative_states=[(0,),(1,)];v.sensor_list=['x']
v.state_vectors_df=pd.DataFrame({'x':[0,1,0,1]},index=pd.to_datetime(['2026-01-01 07:00','2026-01-01 09:00','2026-01-02 07:00','2026-01-02 09:00']))
with contextlib.redirect_stdout(io.StringIO()):v.compute_transition_matrix_by_modes()
result['network_cross_day']={'duration_seconds':sum(v.mode_state_durations['Morning'].values()),'two_full_mornings_seconds':28800,'artificial_reverse_edge_probability':v.mode_transition_matrices['Morning'][(1,)][(0,)]}
start=D(2026,1,1,7)
gapped=[StateInterval(start,start+timedelta(minutes=1),'A'),StateInterval(start+timedelta(hours=2),start+timedelta(hours=2,minutes=1),'B')]
result['gap_exact_match_count']=len(find_exact_occurrences(PatternRecord('p','p',('A','B')),gapped))
result['25_hour_morning_accepted']=occurrence_is_within_time_band(start,start+timedelta(hours=25),'Morning')
sp=resolve_split(gapped,split_mode='holdout',generation_days=14,validation_start_day=15,validation_end_day=154,test_start_day=155,test_end_day=220)
result['short_input_reversed_test_period']=[str(x) for x in sp.scoring_period('test')]
result['bed_to_toilet_without_sleep_context']=adl_category_set_for_label('Bed_to_Toilet','Wake-up')
valid={'sequence':['A','B'],'adl_sequence':['Meal'],'pattern_name':'meal','rationale':'sensors'}
invalid={'sequence':['B','C'],'adl_sequence':['not-a-label'],'pattern_name':'bad','rationale':'sensors'}
parsed=parse_pattern_records(json.dumps([valid,invalid,{'bad':True}]))
canonical=[r for item in parsed if (r:=normalize_strict_record(item,'Morning')) is not None]
result['invalid_filtering']={'raw_records':3,'parsed_records':len(parsed),'strict_records':len(canonical),'empty_array_parses_as':parse_pattern_records('[]')}
record=parsed[0]
result['duplicate_policy']={'proposed':len(merge_unique_patterns([('Morning',[record,record])])),'direct':len(attach_time_period_to_records([record,record],'Morning',1))}
with tempfile.TemporaryDirectory() as tmp:
 p=Path(tmp);p.mkdir(exist_ok=True)
 common=dict(method='proposed',inputs={'Morning':'old-network'},prompt_template='{REPRESENTATION_DATA}',state_table_text='table',method_dir=p,llm_config=None,run_id=1)
 with patch.object(strict,'call_llm',return_value=(json.dumps([valid]),'mock',{},0.1)) as call:
  strict._generate_method(**common,provenance={'prompt_sha256':'old'})
  common.update(inputs={'Morning':'new-network'},prompt_template='NEW {REPRESENTATION_DATA}')
  strict._generate_method(**common,provenance={'prompt_sha256':'new'})
  result['strict_cache_after_changed_input']={'api_calls_after_two_generations':call.call_count,'recorded_provenance':json.loads((p/'run_1_metadata.json').read_text())['prompt_sha256']}
 with patch.object(strict,'call_llm',return_value=('[]','mock',{},0.1)):
  common['run_id']=2
  strict._generate_method(**common,provenance={})
  result['strict_valid_empty_output_status']=json.loads((p/'run_2_metadata.json').read_text())['status']
stats=compute_all_sequence_stats_by_time_window(['A','B','A'],list(pd.to_datetime(['2026-01-01 00:00','2026-01-01 00:10','2026-01-01 01:10'])))
result['terminal_prefix_confidence']={'actual':stats['A','B'].confidence,'expected':.5}
base=[['A','B'],['A','B','C']]
pred=[['A','B'],['A','B','X']]
result['containment_order_F1']=[compute_metrics(b,pred,True,True).f1 for b in (base,list(reversed(base)))]
print(json.dumps(result,ensure_ascii=False,indent=2))
PY
```

# main_ja.tex の実験結果更新（2026-10-05）

対象: [日本語稿](../../iot2026_submission_ja/main_ja.tex)。本文の数値は保存済みの元集計CSV/JSONから取得し、表示時だけ小数第3位へ丸めた。実験コード・prompt・閾値・分割・既存結果・データは変更していない。表を更新しても、[信頼性監査](reliability_audit_2026-10-04.md)の問題が解決するわけではないため、概要・評価方針・考察・結論に暫定結果であることを記載した。

## 採用結果と集計

| 評価 | 採用した元結果 | 集計・扱い |
|---|---|---|
| 5 | 両モデルの `5_pattern_quality_individual_fixed/evaluation5_summary_by_method.csv` と `_by_run.csv` | 提案手法5 run、決定的baseline各1回。Useful、fragmentation、contextlessの平均・標本SDを再照合。両モデルのbaseline数値は同値。比較可能対0のfragmentation=0は抑制の証拠としない。査読対応版のN/A集計は混在させない。 |
| 6 Full | 両モデルの `6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison.csv` と `_by_run.csv` | 両手法各5 run、test Day 155–220。P/R/F1のrun平均・標本SD。表に抽出数と指標分母の平均を併記。 |
| 6 Strict | 両モデルの `6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_{summary,by_run,paired_f1}.csv` | 共通完了run 1–5。paired差はrun別の提案手法F1−LLM-only F1。run番号は乱数seedではない。 |
| 7 | Solの `7_param_search_14d_5runs_individual_holdout/evaluation7_condition_summary.csv` と `_by_run.csv`、best manifest | 全28条件×5 run＝140行。validation Day 15–154。上位10条件を本文に掲載。fable5固有の正式探索は未確認。 |
| 8 | 両モデルの `8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_method.csv` と `_by_run.csv` | 固定6帯。帯ごとに定義可能なrunのF1平均・標本SDを照合。空帯は欠損のまま。全220日の頻度とtestのF1の組合せである点を明示。 |
| 9 | Solの `9_hestia/duration/evaluation9_duration_summary.{csv,json}`、fable5の `9_hestia/duration_54f94fee_6ae9208d/evaluation9_duration_summary.{csv,json}` | 同一35日ログ、test Day 29–35。期間別状態表・gold。seed内3 LLM run平均→3 seedの平均・標本SD。overallではseed内6条件も等重み。採用全条件がcomplete。 |
| 10 | 両モデルの `10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary.csv` と `_by_run.csv`、manifest | train21日/test10日。抽出数は5 run、FRR・日単位再現率はSol4 run、fable5 5 run。Sol run1は空出力で率が未定義。 |
| 旧モデル参考 | Geminiの `6_adl_match/15_0_14days/evaluation6_method_comparison.csv` | 旧条件のF1だけを明示的な参考値として残した。個別センサ・holdoutのSol/fable5とモデル単独の効果として比較しない。 |

以下の一覧と[SHA-256一覧](main_ja_update_2026-10-05_sources.json)は実際に数値転記・集計照合・条件確認に使った40ファイルを記録する。これはsnapshot全ファイルのhash検証ではない。結果が配置されないcheckoutではリンク先が存在しない場合がある。

## 旧稿との差分

| 項目 | 旧稿 | 改訂稿 |
|---|---|---|
| Aruba表現 | 10部屋・場所へ集約 | 34物理センサを個別保持 |
| 条件選定 | 30日生成、全220日採点、上位10条件だけ5 run、K=15/h=0 | 14日生成、Day 15–154 validation、全28条件5 run、Sol選定K=10/h=2 |
| ADL比較 | 旧Gemini、F1 0.537/0.691 | Full: Sol 0.645/0.784、fable5 0.602/0.770（LLM-only/提案） |
| 構造化入力の比較 | Fullのみ | Strict: Sol 0.662/0.864、fable5 0.586/0.759。paired差0.201±0.089、0.173±0.073 |
| 頻度層別 | 相対三分位 | 両モデル・両手法の固定頻度帯。全期間の頻度を用いた事後分析と明記 |
| Useful | 旧Gemini 0.776 | Sol 0.731±0.079、fable5 0.725±0.052。Rule-M/S 0.800未満 |
| トークン | 旧Geminiの削減率・上限 | 現行Fullのproposal使用量欠損、Sol直接側の会計不整合から、最新モデルの削減率は掲載しない |
| 追加評価 | なし | 評価9の条件別系列回収・期間感度、評価10のFRRと空run分母を追加 |

概要、貢献、評価設定・方法、既存表4点（感度・ADL・頻度・品質）、考察、結論を更新した。新しい表は評価9の条件別・期間別を統合した表と評価10の2点。トークン表のラベルは参照ごと削除した。関連研究と図は変更していない。提案手法の説明は個別センサ、train-only状態表、現行K/h、根拠文の評価範囲に関係する最小限の修正に留めた。比較手法のRule-L/M/Sの旧説明は現行実装と矛盾していたため修正した。

## 調査範囲と未採用結果

- 評価1–4: 対応する4評価文書、`pipelines/run_all.py`、`pipelines/llm_eval_batch.py`、`evaluation/metrics.py`、`evaluation/direct_log.py`、`scripts/run_direct_log_baseline.py`、`scripts/evaluate_adl_labels.py`を確認。旧系列一致とADL区間検出は集合F1へ混在させない。旧batchのcheckpoint独立性や固定Kパスの未解決事項を性能仕様として承認していない。Sol/fable5の旧評価2・3専用Excelの再実行結果は対象namespaceで確認できなかった。
- 評価5–8: 対応文書、CLIの引数定義、集計関数、`adl_correspondence.py`のruleとbaseline生成、Strict metadata、holdout・Strict・頻度層別テストを確認。現行の指標・集計を変更していない。
- 評価9: 親CLI/文書とHestiaの `experiments/evaluation.py::aggregate`、`duration.py::_seed_metric_values/aggregate_duration`、実行planを確認。旧モデル比較表のrunを独立標本とするSDは使わず、native階層集計を使用した。fable5の `full_4d35fa98_e4a41f40` は確認したが、対応するSol full集計が現在のresults namespaceにないため、両モデル比較はdurationに揃えた。Geminiのpilot/smokeも正式モデル比較へ混ぜていない。
- 評価10: CLI、`_evaluate_method`、`_aggregate_run_summaries`、manifest、run明細、関連テストを確認。正解ADLを使わない。overviewのFRR誤ラベルを避け、`test_supported_pattern_fraction`を使用した。
- `results_summary/`、モデル比較、査読対応rerun3、凍結snapshotは元集計の位置を特定するための補助資料とし、異なる集計規則を混合しなかった。

## 主要な解釈と残る問題

1. 同じモデルでもStrictの提案手法F1が高く、モデル置換だけでは説明できない差が残る。ただし候補集合は異なり、固定系列へのラベル付与だけの改善ではない。STN生成不具合もあるため確定した因果効果とはしない。
2. モデル間の提案法F1差はFull約0.014、Strict約0.105だが、Useful差は約0.006。実宅ではfable5が高く、モデルの優劣は指標と環境に依存する。
3. 評価9の14日条件ではcorridor/base以外の5条件で頻度法の系列F1が両モデルを上回る。canonical完全一致と活動区間被覆は異なる。期間延長も単調には改善しない。
4. 評価10のFRRはSol 0.125±0.250（4 run）、fable5 0.389±0.089（5 run）。これはADL精度ではない。抽出数は1.0対9.4で、同じ母集団の候補比較でもない。
5. 監査C1の時間帯外の滞在時間・人工的遷移、H3のWake-up正解とpromptの不整合を本文で開示した。これらは今回未修正。Strictの空出力/不適合除外・再開時provenanceも未解決。再生成・再採点・再選定前の暫定稿である。
6. 今回追加でコードと実ファイルを照合したところ、評価8の `attach_reconstructed_occurrences` は評価6の `evaluation_start/end` を使わず、全220日の状態系列を照合する。F1はtestのまま。既存の結果案内にある「同じtest」という説明だけでは頻度期間を正しく表せないため、論文は実際の全期間頻度の事後分析として記述した。研究上の意図を確定して修正・再集計する必要がある。
7. fable5専用K/h探索、人手での根拠評価、複数実住宅への一般化は未確認。合成seed・LLM runを被験者数に置換しない。

## 検証

- 元run/seed明細から平均・標本SD等を読み取り専用で948項目照合し、全て一致。主対象は評価5の3率、評価6 P/R/F1と件数・paired差、評価7 F1、評価8帯別F1、評価9系列F1/被覆率/ADL macro-F1/Other率、評価10抽出数/FRR/日単位再現率。表はこれらのCSVから機械的に転記した。
- 論文の表現修正だけであり、研究コードの動作が変わったことを確認するテストは追加しない。新しい実API呼出し・実験再実行は行っていない。
- LuaLaTeX＋BibTeX（`latexmk -lualatex -interaction=nonstopmode -halt-on-error`、TeX Live 2026、acmart v2.16）で8ページを生成。既存AUTHOR_TODOの参考文献込み8ページ条件に合わせ、評価9の表を統合し重複説明を簡潔化した。数値表の全セルは保持した。
- 既存の未定義環境 `acknowledgment` をacmart標準の `acks` へ修正（匿名モードでは非表示）。短縮ランニングタイトルと本文の改行調整によりはみ出しを解消。最終ログにLaTeXエラー、未解決の参照・引用、Overfull hbox/vboxはない。図1、表1–7、本文参照10箇所、引用11件を照合した。評価9の2ラベルは統合した表6を参照する。
- 内蔵LaTeXコンパイラは依存ファイルの取得中にタイムアウト。ソースエディタを開く要求は実施し、検証済みPDFはローカルTeXで生成した。
- 既存設定に由来する日本語フォント・microtype、PDFタイトルの改行、図の代替説明未設定、keywords/ACM参照形式未表示の警告は残る。投稿版の体裁確認が必要であり、研究性能の検証済みを意味しない。
- 表・数式を含む8ページを画像で確認し、欠け・重なりがないことを確認。参照先40ファイルのSHA-256は調査開始時の記録と一致。関連研究の本文は変更前と一致。
- `iot2026_submission_ja/` は既存のignore対象だったため、今回編集した `main_ja.tex` だけを明示的にGitへ追加する。PDF・既存参考文献/画像・未追跡state生成物をstageしない。

## 実際に使用したファイル

- [results/claude-fable-5/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_manifest.json](../../results/claude-fable-5/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_manifest.json)
- [results/claude-fable-5/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary.csv](../../results/claude-fable-5/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary.csv)
- [results/claude-fable-5/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary_by_run.csv](../../results/claude-fable-5/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary_by_run.csv)
- [results/claude-fable-5/5_pattern_quality_individual_fixed/evaluation5_summary.json](../../results/claude-fable-5/5_pattern_quality_individual_fixed/evaluation5_summary.json)
- [results/claude-fable-5/5_pattern_quality_individual_fixed/evaluation5_summary_by_method.csv](../../results/claude-fable-5/5_pattern_quality_individual_fixed/evaluation5_summary_by_method.csv)
- [results/claude-fable-5/5_pattern_quality_individual_fixed/evaluation5_summary_by_method_by_run.csv](../../results/claude-fable-5/5_pattern_quality_individual_fixed/evaluation5_summary_by_method_by_run.csv)
- [results/claude-fable-5/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json](../../results/claude-fable-5/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json)
- [results/claude-fable-5/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison.csv](../../results/claude-fable-5/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison.csv)
- [results/claude-fable-5/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison_by_run.csv](../../results/claude-fable-5/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison_by_run.csv)
- [results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_by_run.csv](../../results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_by_run.csv)
- [results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_paired_f1.csv](../../results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_paired_f1.csv)
- [results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_summary.csv](../../results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_summary.csv)
- [results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/manifest.json](../../results/claude-fable-5/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/manifest.json)
- [results/claude-fable-5/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_method.csv](../../results/claude-fable-5/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_method.csv)
- [results/claude-fable-5/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_run.csv](../../results/claude-fable-5/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_run.csv)
- [results/claude-fable-5/8_vs_llm_own_id_fixed/fixed/evaluation8_summary.json](../../results/claude-fable-5/8_vs_llm_own_id_fixed/fixed/evaluation8_summary.json)
- [results/claude-fable-5/9_hestia/duration_54f94fee_6ae9208d/evaluation9_duration_summary.csv](../../results/claude-fable-5/9_hestia/duration_54f94fee_6ae9208d/evaluation9_duration_summary.csv)
- [results/claude-fable-5/9_hestia/duration_54f94fee_6ae9208d/evaluation9_duration_summary.json](../../results/claude-fable-5/9_hestia/duration_54f94fee_6ae9208d/evaluation9_duration_summary.json)
- [results/gemini-2.5-pro/6_adl_match/15_0_14days/evaluation6_method_comparison.csv](../../results/gemini-2.5-pro/6_adl_match/15_0_14days/evaluation6_method_comparison.csv)
- [results/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_manifest.json](../../results/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_manifest.json)
- [results/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary.csv](../../results/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary.csv)
- [results/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary_by_run.csv](../../results/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary_by_run.csv)
- [results/gpt-5.6-sol/5_pattern_quality_individual_fixed/evaluation5_summary.json](../../results/gpt-5.6-sol/5_pattern_quality_individual_fixed/evaluation5_summary.json)
- [results/gpt-5.6-sol/5_pattern_quality_individual_fixed/evaluation5_summary_by_method.csv](../../results/gpt-5.6-sol/5_pattern_quality_individual_fixed/evaluation5_summary_by_method.csv)
- [results/gpt-5.6-sol/5_pattern_quality_individual_fixed/evaluation5_summary_by_method_by_run.csv](../../results/gpt-5.6-sol/5_pattern_quality_individual_fixed/evaluation5_summary_by_method_by_run.csv)
- [results/gpt-5.6-sol/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json](../../results/gpt-5.6-sol/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json)
- [results/gpt-5.6-sol/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison.csv](../../results/gpt-5.6-sol/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison.csv)
- [results/gpt-5.6-sol/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison_by_run.csv](../../results/gpt-5.6-sol/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison_by_run.csv)
- [results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_by_run.csv](../../results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_by_run.csv)
- [results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_paired_f1.csv](../../results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_paired_f1.csv)
- [results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_summary.csv](../../results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/evaluation/evaluation6_strict_ablation_summary.csv)
- [results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/manifest.json](../../results/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/manifest.json)
- [results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json](../../results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json)
- [results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_condition_summary.csv](../../results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_condition_summary.csv)
- [results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_condition_summary_by_run.csv](../../results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_condition_summary_by_run.csv)
- [results/gpt-5.6-sol/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_method.csv](../../results/gpt-5.6-sol/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_method.csv)
- [results/gpt-5.6-sol/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_run.csv](../../results/gpt-5.6-sol/8_vs_llm_own_id_fixed/fixed/evaluation8_by_frequency_band_by_run.csv)
- [results/gpt-5.6-sol/8_vs_llm_own_id_fixed/fixed/evaluation8_summary.json](../../results/gpt-5.6-sol/8_vs_llm_own_id_fixed/fixed/evaluation8_summary.json)
- [results/gpt-5.6-sol/9_hestia/duration/evaluation9_duration_summary.csv](../../results/gpt-5.6-sol/9_hestia/duration/evaluation9_duration_summary.csv)
- [results/gpt-5.6-sol/9_hestia/duration/evaluation9_duration_summary.json](../../results/gpt-5.6-sol/9_hestia/duration/evaluation9_duration_summary.json)

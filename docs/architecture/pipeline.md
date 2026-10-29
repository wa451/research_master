# Pipeline

この文書は、[研究の概要](../overview.md)で説明した処理を、入出力と実装の対応まで掘り下げるための技術的な説明です。初めて読む場合は、先に概要の用語表と流れを確認してください。

## 1. Raw sensor log loading

- 入力: `data/{DATASET_NAME}.csv`
- 出力: `timestamp`, `sensor_id`, `value`, `binary_value` を持つイベントDataFrame
- 対応ファイル: `src/behavior_pattern_mining/visualization/state_transition_visualizer.py`, `src/behavior_pattern_mining/baselines/frequency.py`, `src/behavior_pattern_mining/llm/direct_log_extractor.py`
- 役割: 4列イベントログまたはセンサー列CSVを読み、時刻順のセンサーイベントへ正規化する。

評価4でラベル付きArubaだけを使う場合は、`scripts/run_build_network_from_labeled_casas.py` が `new_labeled_data/aruba.txt` からセンサーイベントを抽出し、`configs/aruba_sensor_map.json` でセンサーIDを代表状態テーブルの列名へ変換して同じ後続処理へ渡す。

## 2. Preprocessing

- 入力: イベントDataFrame
- 出力: 1秒粒度の状態ベクトルDataFrame、連続同一状態を圧縮した状態ベクトル
- 対応ファイル: `src/behavior_pattern_mining/data/state_vectors.py`, `src/behavior_pattern_mining/visualization/state_transition_visualizer.py`, `scripts/run_build_network_from_labeled_casas.py`
- 役割: Sample-and-Holdで各センサーのON/OFF状態を生成し、遅延OFF窓幅（既定5秒、`--smoothing-window-sec` で変更可能）でスムージングし、連続する同一状態を圧縮する。

## 3. Representative state extraction / mapping

- 入力: 圧縮済み状態ベクトル
- 出力: 代表状態リスト、`state/*.txt`、代表状態ラベル列
- 対応ファイル: `src/behavior_pattern_mining/visualization/state_transition_visualizer.py`, `src/behavior_pattern_mining/states/state_mapping.py`, `src/behavior_pattern_mining/baselines/frequency.py`, `src/behavior_pattern_mining/llm/direct_log_extractor.py`
- 役割: 出現頻度上位K個を代表状態にし、通常パイプラインでは未知状態をハミング距離閾値以下なら最近傍代表状態へ、超過なら「その他」へ写像する。

direct-log/LLM-onlyも同じ `map_vector_to_state` を再利用し、完全一致後に閾値内の最近傍代表状態へ写像し、範囲外を「その他」とする。過去の完全一致のみのLLM-only成果物は、現行条件の比較に混ぜない（[KI-04](../research/known_issues.md)）。

## 4. Transition network construction

- 入力: 代表状態ラベル列
- 出力: 遷移確率行列、`picture/*/state_transition_all.json`, `picture/*/state_transition_{mode}.json`
- 対応ファイル: `src/behavior_pattern_mining/network/transitions.py`, `src/behavior_pattern_mining/visualization/state_transition_visualizer.py`
- 役割: 自己連続遷移を圧縮し、状態ごとの遷移回数を確率化する。必要に応じてMorning/Daytime/Night/Midnightに分割する。

### STNの日・時間帯境界（2026-10-29修正）

共通visualizerは圧縮前のサンプル範囲を保持し、写像済み状態を半開区間 `[start, end)` として集計する。最後の状態も最後のサンプル終了まで数える。圧縮後の最終変化点へ一律1秒だけを足す方式は本番STNでは使わない。

- 時間帯別STNは各暦日・各時間帯との共通部分だけを集計する。開始前から継続する状態を含め、日・帯・観測gapをまたぐedgeは作らない。境界ちょうどの状態変化も境界を越えるedgeにはしない。
- 同じ日・帯の中で区間が接し、写像後の状態が異なる場合だけ遷移を数える。同一状態の隣接区間は出現1回として扱う。遷移元ごとの出辺回数で確率化する。
- `all` は時間帯を制限せず、日・観測gapで区切る。時間帯境界を越える同日内の実遷移は含む。
- 日数は、その集計範囲に正の観測時間がある暦日数。変化点のない日も含み、部分観測日も1日と数える。平均滞在分/日は状態別総秒数÷この日数÷60。時間帯内に1状態しかなくてもnodesを出力し、edgesは空配列とする。観測のない帯は出力対象にしない。
- gapは圧縮前サンプル列の欠落を指す。既存Sample-and-Holdで埋めたイベント間隔は観測区間として扱い、無イベント時間から新たな欠測閾値を推測しない。状態抽出頻度・K/h・平滑化・期間指定は変更しない。

JSONのキー、状態ID、代表状態順、遷移の初出順、3桁丸め、CLIと保存先は維持するが、滞在時間・遷移確率・出力対象の帯は変わり得る。生成済みSTN・LLM出力・評価値は自動移行しない。再実験では旧成果物を保全し、修正後入力に対応する再生成・評価7再選定と下流の再評価を別途確認する（[検証待ち記録](../research/stn_boundary_pending_validation.md)）。評価10の独自STN構築と系列照合はこの修正の対象外。

検証: [test_stn_boundaries.py](../../tests/test_stn_boundaries.py)。複数日、境界ちょうどの変化、carry-in、gap、変化のない日、最終状態、単一状態のJSON、独立したサンプル列集計との一致と時間保存を確認する。実データでの再生成・再評価、およびDSTをまたぐ時刻系は未検証。

## 5. LLM-based pattern extraction

- 入力: モード別状態遷移JSON、または代表状態時系列、`.env` の `GEMINI_API_KEY`
- 出力: `results/<model>/*/llm_sequences_modes_*.json`, `results/<model>/llm_direct_*/*.json`, token metrics CSV
- 対応ファイル: `src/behavior_pattern_mining/llm/pattern_extractor.py`, `src/behavior_pattern_mining/llm/direct_log_extractor.py`, `src/behavior_pattern_mining/llm/client.py`
- 役割: Geminiへ状態遷移ネットワークまたは状態時系列を入力し、生活行動パターンのJSON配列を生成する。

## 6. Baseline methods

- 入力: モード別状態遷移JSON、状態定義TSV、元ログ
- 出力: `prob_threshold_sequences_*.json`, `state_sequence_counts_*.json`
- 対応ファイル: `src/behavior_pattern_mining/baselines/transition_probability.py`, `src/behavior_pattern_mining/baselines/frequency.py`
- 役割: 遷移確率0.2以上のパス列挙と、代表状態列の連続部分列（n-gram）の頻度カウントを提供する。FP-Growth系baselineは通常baselineではなく評価5の比較処理内で生成する。独立したApriori baselineは現在のリポジトリにない。

## 7. Evaluation

- 入力: LLM出力JSON、ベースラインJSON、状態遷移JSON
- 出力: evaluation report TXT、Excel、groundedness CSV、condition summary JSON、ADL評価CSV/JSON
- 対応ファイル: `src/behavior_pattern_mining/evaluation/compare_patterns.py`, `src/behavior_pattern_mining/evaluation/direct_log.py`, `src/behavior_pattern_mining/evaluation/groundedness_check.py`, `src/behavior_pattern_mining/evaluation/condition_metrics.py`, `scripts/evaluate_adl_labels.py`, `scripts/evaluate_adl_correspondence.py`, `src/behavior_pattern_mining/evaluation/metrics.py`
- 役割: Precision/Recall/F1、Groundedness、support/confidence/interval条件、ラベル付きCASAS ADL区間に基づく評価を行う。

## 7.1 評価4: ADL label evaluation

- 入力: `new_labeled_data/aruba.txt`, `configs/aruba_sensor_map.json`, `--state-series` または `state/*.txt`, LLMパターンJSON
- 出力: `results/<model>/4_adl_detect/pattern_occurrences.csv`, `pattern_adl_mapping.csv`, `merged_predictions.csv`, `filtered_predictions.csv`, `adl_metrics_iou_*.csv`, `boundary_metrics_iou_*.csv`, `adl_interval_hit_metrics.csv`, `adl_interval_hit_details.csv`, `evaluation_summary.json`
- 対応ファイル: `scripts/evaluate_adl_labels.py`, `src/behavior_pattern_mining/evaluation/adl.py`
- 役割: LLM抽出系列を代表状態系列上で検索し、ADLラベル区間との重なりからpattern->ADL対応を行う。さらに同一ADLの近接予測マージ、短時間予測除外を適用し、カテゴリ別Precision/Recall/F1、開始/終了境界誤差、ADL区間内hitを評価する。

## 7.2 評価5: Useful non-redundant pattern / fragmentation evaluation

- 入力: `new_labeled_data/aruba.txt`, 抽出と同じ前処理で生成した `--state-series`, `--state-definition` または `--state-network-json`, frequency/rule/proposed のパターンCSVまたはJSON
- 出力: `results/<model>/5_pattern_quality_without_low_information_judgment/evaluation5_pattern_details.csv`, `evaluation5_summary_by_method.csv`, `evaluation5_summary_by_method_by_run.csv`, `evaluation5_summary.json`
- 対応ファイル: `scripts/evaluate_adl_correspondence.py`, `src/behavior_pattern_mining/evaluation/adl.py`, `src/behavior_pattern_mining/evaluation/adl_correspondence.py`
- 役割: train期間でpattern->ADL集合を決め、test期間で各出力パターンがADL-groundedか、構造的に無意味か、同じrun・時間帯にある長い系列の断片かを評価する。low-information ratioは診断値としてのみ保存し、UsefulとContextlessには使用しない。Fragmentationは断片数/評価可能パターン数で、比較可能な短系列―長系列対が0件でも0として保存する。比較対象はfrequency、rule-filtered frequency、FP-Growth系baseline、transition_probability baseline、提案手法。

## 7.3 評価6: LLM ADL interpretation set match

- 入力: `results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json`, `results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/1.json`, `output/<model>/6_adl_evaluation_aruba_individual_15_0_14days/state_series.csv`, `new_labeled_data/aruba.txt`
- 出力: `results/<model>/6_adl_match/15_0_14days/evaluation6_method_comparison.csv`, `evaluation6_method_comparison_by_run.csv`, `evaluation6_llm_usage_comparison.csv`, `evaluation6_pattern_set_details_by_method.csv`, `evaluation6_by_time_band_by_method.csv`, `evaluation6_comparison_summary.json`
- 対応ファイル: `scripts/evaluate_6_compare_adl_interpretation_set.py`, `src/behavior_pattern_mining/evaluation/adl_interpretation_set.py`, `src/behavior_pattern_mining/evaluation/llm_usage.py`
- 役割: LLMが一体的に生成したパターン名・ADL集合・根拠のうち、ADL集合とCASAS重複集合を順序なしで比較し、解釈の意味的正当性を定量的に代理評価する。提案手法は `sequence × time_band` 単位へ展開する。状態遷移ネットワーク入力と、同じ14日分の前処理済み代表状態系列を直接LLMへ入力する構成を比較し、記録が揃うrunではトークン数も比較する。

## 7.4 評価7: K / hamming parameter sensitivity

- 入力: 条件ごとの提案手法JSON、状態系列、ラベル付きCASASデータ
- 出力: `results/<model>/7_param_search/` と `results/<model>/7_param_search/top10_5runs/` の条件別・run別CSV/JSON
- 対応ファイル: `scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py`, `scripts/run_evaluation7_top_condition_repeats.py`, `src/behavior_pattern_mining/evaluation/evaluation7_staged.py`
- 役割: Kとハミング距離の全条件をrun 1で評価し、上位条件だけを合計5 runまで追加実行して平均・標準偏差を集計する。

## 7.5 評価8: Frequency-stratified ADL consistency

- 入力: 14日手法比較では評価6の `evaluation6_pattern_set_details_by_method.csv` とstate series、154日提案手法単独では提案手法JSON・抽出時と同じ前処理で生成したstate series・ADL正解データ。
- 出力: 修正版は `results/<model>/8_vs_llm_own_id_fixed/{tertile,fixed}/` と `results/<model>/8_proposed_own_id_fixed/{tertile,fixed}/` に保存する。run別帯集計と出現数監査を含む。
- 対応ファイル: `scripts/evaluate_8_frequency_stratified_adl_consistency.py`。
- 役割: pattern ID固有の出現を物理区間キーで一意化し、修正後の `num_occurrences` からmethod・runごとにLow / Middle / Highを再割当てして評価6のset指標を後段集計する。頻度加重の重み総和と一意出現数が一致することも検証する。

## 8. Visualization

- 入力: 遷移確率行列、状態滞在時間、代表状態列
- 出力: `picture/*/state_transition_*.png`, `state_transition_*.eps`, `timeline_*.png`
- 対応ファイル: `src/behavior_pattern_mining/visualization/state_transition_visualizer.py`
- 役割: NetworkXで状態遷移グラフを描画し、代表状態タイムラインをヒートマップとして保存する。

## 2026-10-29: イベントの競合と状態表の整合性

同時刻は元の行順を安定sortで維持し、同一センサーは最後の行を採用する。日時不正・欠落を黙って除外しない。固定状態表へ写像するときはセンサー列名で並べ直し、列集合とベクトル次元の不一致を拒否する。[検証と影響](../research/implementation_readiness_2026-10-29.md)。

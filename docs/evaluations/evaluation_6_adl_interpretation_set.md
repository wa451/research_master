# 評価6: LLM解釈ラベルとADL重なりラベルのSet一致評価

2026-10-30以降の正式再生成は[固定protocol](../research/regeneration_protocol_2026-10-30.md)を使う。`BPM_GENERATION_RELEASE`を指定したFull/Strictは、同じrelease・新validation manifest・両手法の全5 run×4時間帯の完了を検査し、欠損の手法別除外を許可しない。正常な空配列は完了。旧CLIの互換集計は変数未指定時に保持する。

> **モデル別保存:** state series・ADL intervalは `output/<model>/`、proposed/direct-log JSON、checkpoint、usage、比較結果は `results/<model>/` に保存する。holdout既定の比較結果は条件名末尾を `_holdout_test` として旧全220日成果物と分ける。`.env` のモデルから自動決定されるため、通常は出力先指定不要である。ルート直下の旧 `output/*` と `results/*` はGemini移行元である。

LLM-onlyの既定は `--llm-only-time-mode split` であり、各runで4時間帯へ分割して最大4回のLLM呼出しを行う。`--llm-only-time-mode legacy` を明示すると、IoT2026時点の「14日全体を1回で入力する」方式を再現できる。この選択肢は、評価期間を決める `--split-mode` とは独立している。

2026-11-28以降のsplit入力は日・時間帯・観測gapごとに連続区間を明示し、境界の既知の継続状態をcarry-inとして示す。Full・StrictのLLM-onlyは可逆な日時・状態IDの短縮表記を共通使用する。Full提案法・Strictでは、互換用の統合出力に加え、異なる解釈や完全重複も保存する `all_interpretations_run<N>.json` を作る。[入力と保存の詳細](../research/generation_input_revision_2026-11-28.md)。

下流生成releaseのFull LLM-onlyは、親releaseの評価7選定を検証したうえで、選定条件の14日状態表とその生成元ログを直接参照する。入力元とセンサーマップのハッシュ、14日・平滑化条件を照合し、既存の時間帯分割と生成方法を使用する。

FullのOpus提案手法は、評価7の同モデル・Sol選定K=15、h=0の14日契約と成果物を共用する。評価7の当該条件で5 runが揃えば、評価6 Fullはそのreleaseと検証済みLLM-onlyを参照して、既定の実観測終端で採点できる。[ダッシュボード手順](../operations/dashboard.md#opusのk15h0を優先生成する)

正式生成で完了済みのFull LLM-only runを再利用するときは、run出力と各時間帯の保存済み応答・要求・metadataを照合する。不一致や未解決のpendingがあれば停止する。

下流生成releaseのStrictでは、親releaseで検証された14日状態表・STN・元ログを使用し、両手法それぞれの生成契約と20要求を準備する。保存済み時間帯は元応答・正規化済み出力・統合runを照合して再利用する。

Full LLM-onlyとStrictの下流生成は要求単位で1〜4並列を選べる。Strictは手法ごとに要求を処理し、台帳への応答保存後に既存形式のrun出力を組み立てる。

## 評価の要約

LLMが各パターンへ付与した `ADL系列ラベル` と、パターン出現区間がCASAS正解ADL区間と重なった結果から得られるADL集合を比較する。評価はset一致で行い、ラベル順序は使わない。パターン名、ADL集合、解釈根拠は同じ系列解釈に基づく一体的な出力であり、本評価をパターン名と根拠の意味的正当性を確認する主要な定量代理評価として位置付ける。ただし、自然言語根拠の文単位の忠実性を直接評価するものではない。評価6では提案手法単体の評価は行わず、先頭14日の入力条件を揃えた提案手法とLLM-onlyを比較する。両手法とも既存の Morning / Daytime / Night / Midnight ごとに独立して生成・評価し、評価単位は `sequence × time_period` である。提案手法の入力は時間帯別状態遷移ネットワーク、LLM-onlyの入力は同じ代表状態表で写像した時間帯別代表状態系列であり、主な差はこの入力表現だけである。split LLM-onlyは、各時間帯内でHamming写像後の連続同一代表状態も圧縮するため、提案手法のネットワークで自己遷移を除く処理と揃う。時間帯境界をまたいでは圧縮しない。

## 期間分割（既定: holdout）

状態表・状態遷移ネットワーク・LLMパターンは共通して先頭14日で作る。一方、評価6は評価7で選んだ `K,h` を固定し、独立した後半期間だけで提案手法とLLM-onlyを比較する。

| 期間 | 用途 |
|---|---|
| Day 1–14 | 代表状態表、ネットワーク、両手法のパターン生成 |
| Day 15–154 | 評価7のvalidation（`K,h` 選択）。評価6の採点には使わない。 |
| Day 155–220 | 評価6の独立test。出現検索とADL照合の採点対象。 |

内部では半開区間 `[start, end)` として state series とADL区間を切り出し、境界をまたぐADL区間も各期間へclipする。このため同じイベントやADL時間がvalidation/testに二重計上されない。state series 自体は14日条件の状態表を全220日へ適用した入力だが、評価6の照合に見える部分はDay 155–220だけである。

正式holdoutは `--best-condition-manifest results/<model>/7_param_search_14d_5runs_*_holdout/evaluation7_best_condition_manifest.json` を正本にする。manifestから `K,h`、sensor representation、generation日数、validation/test境界を読み、提案JSON、split LLM-only JSON、state series、metrics、出力先を同一条件へ自動解決する。これらを手動で指定した場合は一致時だけ許可し、不一致または判定不能なパスはエラーにする。manifestなしのholdoutは `--n-states` と `--hamming-threshold` を明示しなければ停止する。既存の全220日採点を再現する場合は `--split-mode legacy` を指定する。この場合も生成期間は先頭14日のままで、採点だけが全期間となる。

## 比較トラック

### 構造検査の名称とStrictへの適用

旧 `groundedness.py` の系列長・自己ループ・エッジ存在・設定確率閾値を組み合わせた指標は **Structural Groundedness**（構造制約の診断）と呼ぶ。semantic groundednessやrationale faithfulnessを測るものではない。旧 `grounded_count/rate` は互換列として保持する。

Strictには20%遷移確率の候補制約がないため、旧閾値付きスコアは適用不可とする。`run_groundedness.py --contract strict` は採点前にエラーで停止する。Strictで別途報告するなら **Structural Validity** とし、長さ2--4、Strictで禁止する自己遷移のみの系列など、各methodに実際に渡した入力での系列支持を検査する必要がある。STN側は入力エッジ、直接入力側は実際の時刻順列に基づき、外部グラフの20%を両者へ課さない。これは共通promptの機械検証可能な部分に限られ、根拠文の忠実性を保証しない。

2026-10-07の修正ではStrictの新規スコアは未計算（NOT RUN）。評価6--10の保存済みLLM成果物・スコアは変更しない。

既存の `6_adl_match_*` は **Full-pipeline comparison** として保存し、既存prompt、Proposedの確率20%候補規則、手法別の統合形式を変更しない。過去の成果物と比較可能な結果はこのトラックだけに保存する。

**Strict Ablation comparison** は `scripts/run_evaluation6_strict_ablation.py` と `scripts/evaluate_6_strict_ablation.py` を使う別トラックである。Evaluation 7 best-condition manifest を必須とし、Day 1--14の同じ状態表・状態写像・4時間帯を使う。両手法は共通prompt、共通の5キーJSON schema、共通の `(time_band, state_sequence)` 正規化・重複除去を使い、唯一の入力差をSTN JSONと時刻順代表状態列に限定する。STNのedge probabilityは入力情報として残すが、確率閾値による候補制約は課さない。評価7を実行済みの別モデルで条件選定した場合は、そのmanifestを条件ソースとして流用できる。LLM生成物・state series・Strict結果は実行中モデルの名前空間に保存し、選定manifestのパス・SHA-256・出所モデル情報をStrict metadataへ保存する。

Strict成果物は `results/<model>/6_strict_ablation/<dataset>_<K>_<h>_<days>days_holdout_test/` に保存する。各method配下の `raw_api/` は時間帯・attemptごとの生API応答、`parsed/` は共通parser後の出力、`normalized/` は共通のStrict schemaに正規化した時間帯出力、`run_<N>.json` はrun統合後の正規化出力である。`manifest.json` と各method/run metadataは prompt・state table・source log のSHA-256、モデル、前処理、期間、schema version、時間帯別API状態・token使用量を保持する。再実行時は、非空かつ5キーschemaを満たす成功済み時間帯だけを再利用し、失敗または不完全な時間帯だけを新しいattemptとして生成する。採点時は各methodが全時間帯で完走したrunの積集合だけを使い、`evaluation6_strict_ablation_paired_f1.csv` にrunごとの Proposed minus LLM-only F1を出力する。

## RQ

| RQ | 内容 |
|---|---|
| RQ6-1 | 一体的に生成した解釈のADL集合は、実際のADL重なり集合とどの程度整合するか。 |
| RQ6-2 | LLMは余計なADLラベルを付けすぎていないか。 |
| RQ6-3 | LLMは正解ADLラベルを拾えているか。 |
| RQ6-4 | 提案手法はLLM単独ベースラインよりADL解釈ラベルのset一致が高いか。 |

## 評価指標

| 指標 | 定義 |
|---|---|
| Exact Set Match | `pred_adl_set == true_adl_set` の割合。 |
| Jaccard Similarity | `|pred ∩ true| / |pred ∪ true|`。 |
| Multi-label Precision | `|pred ∩ true| / |pred|`。 |
| Multi-label Recall | `|pred ∩ true| / |true|`。 |
| Multi-label F1 | PrecisionとRecallの調和平均。 |

`["Meal", "Relax"]` と `["Relax", "Meal"]` は同じ集合として扱う。

同じ5つのset指標を、次の2つの分母で出力する。

| 指標スコープ | 分母と0点の扱い |
|---|---|
| conditional ADL consistency | `occurrence_status=matched` かつ `truth_status=defined` のレコード。`prediction_status=missing` と `unknown` は除外せず0点にする。 |
| end-to-end ADL consistency | 全レコードから、正解集合を定義できない `occurrence_status=matched, truth_status=no_adl_overlap` だけを除く。`no_occurrence`、`missing`、`unknown` は0点にする。 |

`no_adl_overlap` はモデルの正誤を決める正解集合そのものがないため、conditionalだけでなくend-to-endからも除外する。この方針は、モデル失敗を隠さないための除外ではなく、未定義の正解を恣意的に誤りへ変えないためのものである。従来列 `mean_accuracy`, `mean_jaccard`, `mean_multilabel_*` は後方互換性のため残し、明示的な `end_to_end_mean_*` の別名とする。

併せて、`occurrence_coverage`, `truth_coverage`, `no_occurrence_rate`, `no_adl_overlap_rate`, `missing_prediction_rate`, `unknown_label_rate`、各状態の件数、時間帯境界横断出現の件数・割合を出力する。`truth_coverage` と `no_adl_overlap_rate` の分母は出現ありのレコード数、それ以外の状態率の分母は全評価レコード数である。

## 入力と出力

### 入力

| 入力 | 正式14日評価で明示するパス | 役割 |
|---|---|---|
| 提案手法LLM JSON | `results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json` | `time_band_interpretations` を持つ個別センサ既定の提案手法出力。 |
| LLM単独ベースラインJSON | `results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/1.json` | 同期間の前処理済み代表状態系列を時間帯ごとにLLMへ直接入力した出力。各patternに `time_period` を保存する。 |
| 14日条件の全220日照合系列 | `output/<model>/6_adl_evaluation_aruba_individual_15_0_14days/state_series.csv` | 先頭14日で作成した代表状態定義を固定し、抽出側と同じ1秒Sample-and-Hold・遅延OFF・Hamming最近傍写像・連続圧縮（`network-equivalent`）で全220日へ写像する入力。holdout既定ではDay 155–220だけを照合する。 |
| ADL正解データ | `new_labeled_data/aruba.txt` | CASAS activity `begin/end` からADL正解区間を内部生成する。 |

この表はargparse既定値ではない。省略時の現行CLIは、提案手法に `results/<model>/aruba_15_1_14days/llm_sequences_modes_15_1_14days_1.json`、LLM単独に `results/<model>/llm_direct_15_1_14days/1.json`、state seriesに互換パス `output/<model>/6_adl_evaluation_14/state_series.csv` を使う。`--labeled-casas` を省略した場合は `output/<model>/adl_label_intervals.csv` を使い、出力先は設定値から `results/<model>/6_adl_match/15_1_14days/` へ解決される。さらに `--n-states` と `--hamming-threshold` のargparse既定値は未指定（summaryではnull）である。正式14日評価ではStep 7--8のとおり `--days 14 --n-states 15 --hamming-threshold 0` と各パスを明示する。既定値と正式条件の不一致は [KI-01](../research/known_issues.md#ki-01) および [KI-08](../research/known_issues.md#ki-08) で追跡している。

### 出力

| 出力 | 内容 |
|---|---|
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison.csv` | 提案手法とLLM単独ベースラインの主比較表。`--runs` が2以上の場合はrun平均と標準偏差。 |
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_method_comparison_by_run.csv` | runごとの手法別summary。5回平均の元データ。 |
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_llm_usage_comparison.csv` | 手法ごとの記録済み1 run合計トークン数・API応答時間。`prompt_tokens`、`response_tokens`、`total_tokens` はそれぞれGemini APIの `promptTokenCount`、`candidatesTokenCount`、`totalTokenCount` に対応する。欠損runは0で補完せず、完全な記録があるrun数を併記する。 |
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_pattern_set_details_by_method.csv` | 手法別・パターン別詳細。4状態、raw/unknown予測ラベル、conditional/end-to-end指標、境界横断監査を含む。`num_occurrences` は評価8の監査前件数として保持する。 |
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_by_pred_label_by_method.csv` | 手法別・予測ラベル別集計。 |
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_by_true_label_by_method.csv` | 手法別・正解ラベル別集計。 |
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_by_time_band_by_method.csv` | 手法別・時間帯別集計。 |
| `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_comparison_summary.json` | 比較評価の再現条件。 |

## 結果の読み方

| 順序 | ファイル | 読み方 |
|---|---|---|
| 1 | `evaluation6_method_comparison.csv` | `conditional_mean_*` と `end_to_end_mean_*` を区別して見る。`--runs 5` の場合は5回平均と標準偏差、およびcoverage/rateの平均も確認する。 |
| 2 | `evaluation6_llm_usage_comparison.csv` | `num_runs_with_complete_metrics` を手法ごとに確認して入力・応答・合計トークン数を比較する。現保存結果では両手法とも第1--5試行の完全な使用量記録を用いるが、実装は共通run集合へ自動制限しない。期間による入力規模の比較では、提案手法の各時間帯の入力を期間ごとに合計し、LLM単独の上限超過は実行ログに記録されたAPIエラーに基づいて判定する。 |
| 3 | `evaluation6_method_comparison_by_run.csv` | runごとのばらつきを確認する。平均値だけでなく、特定runだけ大きく外れていないかを見る。 |
| 4 | `evaluation6_pattern_set_details_by_method.csv` | `occurrence_status`, `truth_status`, `prediction_status`, `is_metric_evaluable`, `is_end_to_end_evaluable`, `raw_pred_adl_labels`, `unknown_pred_adl_labels` と2種類の指標列を見てズレの原因を確認する。 |
| 5 | `evaluation6_comparison_summary.json` | 再現条件として、入力パス、run数、14日版で揃っているか、`min_overlap_ratio_for_true_label`, 許可ラベル、使用量集計元を確認する。 |

時間帯別の傾向を見る場合は、`evaluation6_by_time_band*.csv` でMorning, Daytime, Night, Midnightごとの平均指標を見る。ラベル別の傾向を見る場合は、`evaluation6_by_pred_label*.csv` で付けすぎているラベル、`evaluation6_by_true_label*.csv` で拾えていない正解ラベルを見る。

## 保存済み結果だけから論文表を作る（2026-10-07）

`scripts/reaggregate_paper_statistics.py` は保存済みEval6/8 CSV/JSONだけを再集計する別入口である。生成・採点・K/h選択は実行しない。Fullの5指標をrun平均・標本SD（ddof=1）で再計算し、既存CSVとJSON summaryへ数値assertする。Strictは保存済みrun metadataの完了・4時間帯成功を確認した共通runだけを用い、run別F1差、平均・SD・min/max・全run正値かを保存する。

Strictの95% CIは `mean(delta) ± t(0.975,n−1) × SD(delta)/sqrt(n)` の探索的区間であり、bootstrapは行わない。5 runで分布仮定を検証できず、同じrun番号は共通乱数seedや共通被験者を意味しない。CIは固定データに対する生成run間変動の参考値であり、世帯・居住者母集団への一般化の信頼区間ではない。FullとStrictは別表にする。欠損は補完せず、summary・完了記録との不一致は停止する。N/Aは0として平均せず、有効run数をCSVへ保存する。

```bash
.venv/bin/python scripts/reaggregate_paper_statistics.py \
  --output-dir results/final_candidate/statistics_new_run
```

出力先は未作成ディレクトリに限る。通信・子プロセス・出力先外へのファイル書込みを拒否し、入力hashを検証する。既存結果・pattern JSONは変更しない。採用した入力、数値、4種類の論文表、制約は[再集計レポート](../research/saved_statistics_2026-10-07.md)を参照。

## 実行手順

### 1. 🟨 **条件付き** 14日版の状態遷移ネットワークを構築する

`state/aruba_individual_15_0_14days.txt` がなければ実行する。評価6では提案手法とLLM単独ベースラインの入力日数を14日に揃える。

```bash
uv run python scripts/run_build_network_from_labeled_casas.py \
  --labeled-casas new_labeled_data/aruba.txt \
  --sensor-map configs/aruba_sensor_map_individual.json \
  --sensor-representation individual \
  --days 14 \
  --hamming-threshold 0 \
  --smoothing-window-sec 5
```

### 2. 🟨 **条件付き** 提案手法の14日版LLM出力を生成する

`results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json` がなければ実行する。既に同じ条件のLLM出力がある場合はスキップしてよい。1回分だけ比較する場合はこのコマンドでよい。

```bash
uv run python scripts/run_llm_extraction.py --sensor-representation individual --days 14 --hamming-threshold 0
```

### 3. 🟩 **スキップ可** 提案手法の14日版LLM出力を5回分生成する

5回平均を出す場合に実行する。`results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json` から `_5.json` までを作成する。既に存在する時間帯別チェックポイントや統合JSONはスキップされる。

```bash
uv run python scripts/run_llm_extraction.py \
  --days 14 \
  --sensor-representation individual \
  --hamming-threshold 0 \
  --runs 5
```

### 4. 🟨 **条件付き** 評価6用の全220日状態系列を作る

`output/<model>/6_adl_evaluation_aruba_individual_15_0_14days/pattern_occurrences.csv` または `output/<model>/6_adl_evaluation_aruba_individual_15_0_14days/state_series.csv` がなければ実行する。この系列は、先頭14日で作成した代表状態表を全220日のセンサログへ適用した中間ファイルであり、`output/<model>/` に保存する。評価6のholdout採点時にはこのうちDay 155–220だけを使用する。ディレクトリ名の `14days` は抽出・LLM入力条件を表し、状態系列の長さを表さない。

正式な評価6では、抽出側と同じ `network-equivalent` 前処理と同じ遅延OFF平滑化を明示する。`--state-series-days` は指定しないため、固定した14日版state tableをCASAS Arubaの全期間へ適用する。これは生成期間を14日に制限する指定ではない。

```bash
uv run python scripts/evaluate_adl_labels.py \
  --labeled-casas new_labeled_data/aruba.txt \
  --state-table state/aruba_individual_15_0_14days.txt \
  --sensor-map configs/aruba_sensor_map_individual.json \
  --sensor-representation individual \
  --patterns results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json \
  --output-dir output/6_adl_evaluation_aruba_individual_15_0_14days \
  --write-state-series output/6_adl_evaluation_aruba_individual_15_0_14days/state_series.csv \
  --hamming-threshold 0 \
  --state-series-preprocessing network-equivalent \
  --smoothing-window-sec 5
```

### 5. 🟨 **条件付き** LLM単独ベースラインを生成する

既定のindividual状態表では、`results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/1.json` を作る。Morning / Daytime / Night / Midnight は独立した入力であり、空の時間帯はAPIを呼ばず `status=no_input` と記録する。API成功だがpatternがない時間帯は `status=empty_prediction` と記録する。

```bash
uv run python scripts/run_direct_log_baseline.py \
  --log-days 14 \
  --sensor-representation individual \
  --hamming-threshold 0 \
  --smoothing-window-sec 5 \
  --llm-only-time-mode split \
  --extract-only
```

### 6. 🟩 **スキップ可** LLM単独ベースラインを5回分生成する

5回平均を出す場合に実行する。split方式では各runの4時間帯分のprompt/completion/total tokenとstatusを1つのmetrics CSVへ保存し、run metadataには4時間帯合計の `prompt_tokens`、`completion_tokens`、`api_total_tokens` も保存する。比較時にはその4時間帯の合計をLLM-onlyのrun合計として使う。

```bash
uv run python scripts/run_direct_log_baseline.py \
  --log-days 14 \
  --sensor-representation individual \
  --hamming-threshold 0 \
  --smoothing-window-sec 5 \
  --llm-only-time-mode split \
  --extract-only \
  --runs 5
```

#### IoT2026のLLM-onlyを再現する場合

時間帯分割を使わない旧方式は削除していない。評価期間の `--split-mode` とは別に、生成・比較の両方へ `--llm-only-time-mode legacy` を指定する。

```bash
uv run python scripts/run_direct_log_baseline.py \
  --log-days 14 --hamming-threshold 0 --llm-only-time-mode legacy --extract-only

uv run python scripts/evaluate_6_compare_adl_interpretation_set.py \
  --llm-only-time-mode legacy --split-mode legacy
```

### 7. 🟥 **必須** 手法間比較を実行する

提案手法とLLM単独ベースラインを比較する。既定は1回分の出力を比較する。

```bash
uv run python scripts/evaluate_6_compare_adl_interpretation_set.py \
  --patterns-proposed results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json \
  --patterns-direct results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/1.json \
  --state-series output/6_adl_evaluation_aruba_individual_15_0_14days/state_series.csv \
  --labeled-casas new_labeled_data/aruba.txt \
  --output-dir results/<model>/6_adl_match_individual_holdout_test_direct_time_split \
  --min-overlap-ratio-for-true-label 0.10 \
  --days 14 \
  --n-states 15 \
  --hamming-threshold 0 \
  --split-mode holdout --generation-days 14 \
  --validation-start-day 15 --validation-end-day 154 \
  --test-start-day 155 --test-end-day 220 \
  --llm-only-time-mode split
```

### 8. 🟩 **スキップ可** 5回分の平均を出す

Step 3とStep 6で5回分のパターン出力を作成したあとに実行する。`results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json` から `_5.json` まで、かつsplit LLM-onlyの `results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/1.json` から `5.json` までを使って平均を出す。

```bash
uv run python scripts/evaluate_6_compare_adl_interpretation_set.py \
  --patterns-proposed results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json \
  --patterns-direct results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/1.json \
  --proposed-metrics-template 'results/<model>/aruba_individual_15_0_14days/llm_modes_metrics_15_0_14days_run{run}.csv' \
  --direct-metrics results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/llm_direct_metrics_14days.csv \
  --state-series output/6_adl_evaluation_aruba_individual_15_0_14days/state_series.csv \
  --labeled-casas new_labeled_data/aruba.txt \
  --output-dir results/<model>/6_adl_match_individual_holdout_test_direct_time_split \
  --min-overlap-ratio-for-true-label 0.10 \
  --days 14 \
  --n-states 15 \
  --hamming-threshold 0 \
  --runs 5 \
  --split-mode holdout --generation-days 14 \
  --validation-start-day 15 --validation-end-day 154 \
  --test-start-day 155 --test-end-day 220 \
  --llm-only-time-mode split
```

一部のrunだけ存在する状態で平均を確認する場合は、次を追加する。

```bash
  --skip-missing-runs
```

### 9. 旧非標準条件の参照

以下の `K=20`, `hamming=1` の部屋統合・旧出力パスの例は、既存成果物の参照用に残す。現行の個別センサ・holdout評価を新しいモデルで実行する手順ではない。非標準条件を新規実行する場合も、Step 1–8と同じ個別センサ、`network-equivalent`、time split、holdout、およびモデル別出力を明示する。

```bash
uv run python scripts/run_build_network_from_labeled_casas.py \
  --labeled-casas new_labeled_data/aruba.txt \
  --sensor-map configs/aruba_sensor_map.json \
  --days 14 \
  --n-states 20 \
  --hamming-threshold 1

uv run python scripts/run_llm_extraction.py \
  --days 14 \
  --n-states 20 \
  --hamming-threshold 1

uv run python scripts/evaluate_adl_labels.py \
  --labeled-casas new_labeled_data/aruba.txt \
  --state-table state/aruba_20_1_14days.txt \
  --sensor-map configs/aruba_sensor_map.json \
  --patterns output/aruba_20_1_14days/llm_sequences_modes_20_1_14days_1.json \
  --output-dir output/6_adl_evaluation_20_1_14days \
  --write-state-series output/6_adl_evaluation_20_1_14days/state_series.csv \
  --hamming-threshold 1

uv run python scripts/run_direct_log_baseline.py \
  --log-days 14 \
  --state-days 14 \
  --extract-only \
  --n-states 20 \
  --hamming-threshold 1

uv run python scripts/evaluate_6_compare_adl_interpretation_set.py \
  --patterns-proposed output/aruba_20_1_14days/llm_sequences_modes_20_1_14days_1.json \
  --patterns-direct output/llm_direct_20_1_14days/1.json \
  --state-series output/6_adl_evaluation_20_1_14days/state_series.csv \
  --labeled-casas new_labeled_data/aruba.txt \
  --output-dir results/6_adl_match/20_1_14days \
  --min-overlap-ratio-for-true-label 0.10 \
  --days 14 \
  --n-states 20 \
  --hamming-threshold 1
```

### 10. 🟩 **スキップ可** 代表状態数・ハミング距離を変えて5回平均を出す

同じ条件で5回平均を出す場合は、提案手法とLLM単独ベースラインの両方で `--runs 5` を付けてパターン出力を作成し、比較評価にも `--runs 5` を付ける。以下は `K=20`, `hamming=1`, `14days` の例。

```bash
uv run python scripts/run_build_network_from_labeled_casas.py \
  --labeled-casas new_labeled_data/aruba.txt \
  --sensor-map configs/aruba_sensor_map.json \
  --days 14 \
  --n-states 20 \
  --hamming-threshold 1

uv run python scripts/run_llm_extraction.py \
  --days 14 \
  --n-states 20 \
  --hamming-threshold 1 \
  --runs 5

uv run python scripts/evaluate_adl_labels.py \
  --labeled-casas new_labeled_data/aruba.txt \
  --state-table state/aruba_20_1_14days.txt \
  --sensor-map configs/aruba_sensor_map.json \
  --patterns output/aruba_20_1_14days/llm_sequences_modes_20_1_14days_1.json \
  --output-dir output/6_adl_evaluation_20_1_14days \
  --write-state-series output/6_adl_evaluation_20_1_14days/state_series.csv \
  --hamming-threshold 1

uv run python scripts/run_direct_log_baseline.py \
  --log-days 14 \
  --state-days 14 \
  --extract-only \
  --n-states 20 \
  --hamming-threshold 1 \
  --runs 5

uv run python scripts/evaluate_6_compare_adl_interpretation_set.py \
  --patterns-proposed output/aruba_20_1_14days/llm_sequences_modes_20_1_14days_1.json \
  --patterns-direct output/llm_direct_20_1_14days/1.json \
  --state-series output/6_adl_evaluation_20_1_14days/state_series.csv \
  --labeled-casas new_labeled_data/aruba.txt \
  --output-dir results/6_adl_match/20_1_14days \
  --min-overlap-ratio-for-true-label 0.10 \
  --days 14 \
  --n-states 20 \
  --hamming-threshold 1 \
  --runs 5
```

## 比較対象

| 手法 | 入力 | 評価方法 |
|---|---|---|
| `proposed` | 14日版の時間帯別状態遷移ネットワークから抽出したLLM JSON。 | `time_band_interpretations` を `sequence × time_period` に展開し、対象時間帯内の出現だけでset比較する。 |
| `direct_log_baseline` | 14日分の前処理済み代表状態系列を同じ4時間帯ごとにLLMへ入力して抽出したJSON。 | 各JSON recordの `time_period` を使い、同じ `state_series.csv` の当該時間帯内だけで系列出現を検索する。 |

正式releaseを指定したFull・Strictでは、評価7の選定manifestだけでなく正式完了記録と上流成果物を検証する。両手法の予定runが揃い、生成契約・選定条件・入力が一致した場合に `evaluation6_completion.json` を保存する。完了記録にはrelease、上流記録、選定条件、モデル、手法、runと入力・出力ファイルのハッシュが含まれる。記録と成果物の同時改変に対する真正性は保証しない。評価8での検証は後続フェーズで対応する。 14日状態表・STN・系列の準備記録と、同じ元ログの正解・生成契約も照合する。 FullのLLM-only生成にも `--best-condition-manifest` を渡し、選定済みK/h・元ログ・状態表・センサーマップを送信前に検証する。Strictは加えて時間帯別STNの一致を検証する。

保存済みの正式採点は、設定上のDay 155–220を維持し、実際の採点区間を `[テスト開始, min(設定上の終了, 元CASASの最終センサー記録))` とする。Arubaでは最終センサー記録と最後のADL終了はいずれも2011-06-11 23:58:10.004834。その終端で正解ADLと状態系列を同じようにクリップし、109.995166秒の状態保持だけの末尾を除く。終端と一致するADL区間は終端直前まで有効。追加の時間幅やイベントを付与しない。両モデル・両手法・Full/Strictで共通。 `--end-policy calendar-reference` は従来の日付境界までの感度分析に使い、正式完了記録は発行しない。 [配布元と状態系列の照合](../research/offline_scoring_readiness_2026-12-01.md#casas配布版と前処理の末尾の再照合)

正式生成はGPT-6.2 SolまたはClaude Opus 5.5で行える。Opus用releaseはGPT-6.2 Sol評価7の正式選定K/h・manifestを親条件として検証する。Full LLM単独とStrictの契約・台帳・出力はモデル別release配下に保存し、Opus版評価7の結果は条件選定に使わない。

## 処理手順の内部仕様

1. LLM出力JSONから `ADL系列ラベル` と `遷移のパターン` を読む。
2. 提案手法の `time_band_interpretations` とsplit LLM-onlyの `time_period` は、ともに `sequence × time_period` 単位の評価recordにする。
3. パターン出現区間を用意する。比較スクリプトでは、両手法を同じ `state_series.csv` 上で検索し直す。詳細CSVには、この検索結果に基づく `num_occurrences` も保存する。
4. `time_band` が `All` でない評価レコードは、半開区間 `[start,end)` の開始と終了直前が同じ日・指定時間帯へ属するoccurrenceだけを使う。`All`には特定の時間帯指定がないが、CLIで系列を検索する段階の同日・同帯・端点連続の制約は共通。境界で状態区間を分割しcarry-inを保持する。過去CSVを直接読む補助関数の互換動作とは区別する。
5. `new_labeled_data/aruba.txt` からADL正解区間を内部生成する。
6. 対象occurrenceについて、ADLカテゴリ別の重なり時間を合計する。
7. `category_overlap / total_overlap >= --min-overlap-ratio-for-true-label` のカテゴリを正解ADL集合に入れる。
8. LLMの `ADL系列ラベル` を10カテゴリ語彙に対して検証し、`label-mode=nine`ならWake-upを予測・正解の両集合から除く。欠落は `prediction_status=missing`、語彙外を1つでも含む場合は `prediction_status=unknown` とし、rawラベルを保持して警告する。
9. 出現なし、正解ADL重なりなし、予測欠落、語彙外を別々の評価状態として記録し、定義済みの分母規則でset指標を計算する。
10. 両手法とも各runの時間帯別メトリクスを合計し、run合計の平均と標準偏差を算出する。split LLM-onlyは各時間帯のprompt tokens、completion tokens、total tokensを保存する。

欠損パターンrunは手法ごとに独立してskipされ、LLM使用量も手法ごとの完全runだけで平均される。また、ラベル別・時間帯別CSVは全runのdetail行をpoolして集計する。pairedな共通run、run等重み、detail poolのどれを正式集計とするかは未解決であり、[KI-09](../research/known_issues.md#ki-09) で追跡している。

既定の `match_mode=exact` は、状態系列の全開始位置を1つずつずらして連続部分系列を照合する。開始位置の異なる重なり一致は別出現として数える。パターン途中への別状態の挿入、状態の置換・削除・飛び越しは認めない。保存済み主評価も `exact` を使用する。`skip-other` は感度確認用の互換オプションであり、主評価には用いない。

### LLM使用量・応答時間の比較

`evaluation6_llm_usage_comparison.csv` は、入力形式の異なる2手法を「1 runの抽出全体」で比較する。

- 提案手法: Morning / Daytime / Night / Midnight の記録済み成功API呼び出しをrun内で合計する。
- LLM単独ベースライン（split）: Morning / Daytime / Night / Midnight の記録済みAPI呼び出しをrun内で合計する。`no_input` はAPI呼び出し・tokenとも0であり、`empty_prediction` は通常のAPI使用量として保存する。
- LLM単独ベースライン（legacy）: 14日全体を1回で入力した従来の記録済み成功API呼び出しをrun値とする。
- `--runs 5` の場合: 上記のrun合計を、各手法で完全な記録があるrunについて平均し、標準偏差も保存する。
- `duration_sec` はGemini APIの応答待ち時間であり、前処理・プロンプト構築・ファイル保存を含む全工程時間ではない。
- パース失敗などの失敗API呼び出しは既存メトリクスに含まれない。
- 4時間帯のいずれか、または必要なメトリクス値が欠けたrunは0として補わず平均から除外し、`num_runs_with_complete_metrics` と `evaluation6_comparison_summary.json` の `missing_metrics` に記録する。
- Gemini APIでは `totalTokenCount = promptTokenCount + thoughtsTokenCount + candidatesTokenCount` である。`cachedContentTokenCount` はキャッシュ部分の内数であり `promptTokenCount` に含まれる。本実験はツール呼出し、コンテキストキャッシュ、および `systemInstruction` を設定していない。プロンプト文面は `contents` として入力側に渡す。既存CSVは思考トークン列を保存していないため、既存結果については `total_tokens - prompt_tokens - response_tokens` を思考トークン数として復元する。したがって、`total_tokens` を入力と可視出力の単純和として扱わない。

### 提案手法LLM JSONの統合形式

同じ `sequence` は1つのグループにまとめる。ただし、時間帯別の解釈は削除せず `time_band_interpretations` に保持する。

```json
{
  "pattern_id": "P001",
  "sequence": ["状態8", "状態13", "状態8"],
  "time_band_interpretations": {
    "Morning": {
      "パターン名": "朝の家中の巡回行動",
      "ADL系列ラベル": ["Wake-up", "Housework"],
      "解釈の根拠": "..."
    },
    "Midnight": {
      "パターン名": "深夜のトイレ利用と再就寝",
      "ADL系列ラベル": ["Hygiene", "Sleep"],
      "解釈の根拠": "..."
    }
  }
}
```

評価時には以下のようなレコードへ展開する。

| eval_pattern_id | group_pattern_id | time_band | sequence |
|---|---|---|---|
| `P001_Morning` | `P001` | `Morning` | `状態8->状態13->状態8` |
| `P001_Midnight` | `P001` | `Midnight` | `状態8->状態13->状態8` |

### 正解ADL集合

| 条件 | 動作 |
|---|---|
| ADL重なりあり | 重なり割合が閾値以上のADLを `true_adl_set` に入れる。 |
| パターン出現なし | `occurrence_status=no_occurrence`。正解集合は定義せず、conditionalから除外、end-to-endでは0点。 |
| 出現あり・ADL重なりなし | `truth_status=no_adl_overlap`。正解集合は定義せず、両指標から除外。 |
| 予測集合欠落 | `prediction_status=missing`。空集合予測として、両指標で0点かつ分母に含める。 |
| 語彙外予測あり | `prediction_status=unknown`。`Other` へ変換せずrawラベルを保存し、両指標で0点かつ分母に含める。 |
| 複数ADLに対応するraw label | 1つの区間を複数ADLへ展開する。 |

例:

| raw label | ADL集合 |
|---|---|
| `Bed_to_Toilet` | `Toileting`（現行9カテゴリ） |
| `Bathroom`, `Personal_Hygiene`, `Bathing` | `Hygiene`（現行9カテゴリ） |
| `Wash_Dishes` | `Meal`, `Housework` |
| `Meal_Preparation` | `Meal`（現行9カテゴリ） |

2026-10-29: 既定は`--label-mode nine`。Wake-upを両集合から除き、通常ADLの秒数割合は維持する。旧30分補正は`--label-mode legacy10`の感度分析にだけ残す。新しい主睡眠終了の時点イベントは独立評価し、新10カテゴリ統合F1は未確定のためN/A。[操作的定義・分母・期間境界](../research/wakeup_event_definition.md)を参照。元CASASを明示して正解を再構築し、旧出力を上書きしない。Full/Strictのrun集合・既存の集計分母は維持し、評価7の順位変化を下流へ自動反映しない。

## パラメータ

| パラメータ | 既定値・例 |
|---|---|
| 正式評価の使用日数 | `--days 14` を明示 |
| 正式評価の代表状態数 | `--n-states 15` を明示 |
| 正式評価のハミング距離閾値 | `--hamming-threshold 0` を明示 |
| `--min-overlap-ratio-for-true-label` | `0.10` |
| time_band-aware | `true` |
| 時間帯境界 | `[start,end)` 全体が同じ時間帯に含まれる出現だけを採用 |
| `--no-overlap-label`, `--missing-pred-label`, `--unknown-pred-label` | CLI互換性のため受理するが無視する非推奨引数 |
| 提案手法JSON | `results/<model>/aruba_individual_15_0_14days/llm_sequences_modes_15_0_14days_1.json` |
| LLM単独JSON | `results/<model>/llm_direct_aruba_individual_15_0_14days_time_split/1.json` |
| 状態系列 | `output/<model>/6_adl_evaluation_aruba_individual_15_0_14days/state_series.csv` |
| ADL正解データ | `new_labeled_data/aruba.txt` |

評価で許可するLLM出力ADLラベル:

```text
Sleep
Wake-up
Meal
Relax
Outing
Hygiene
Toileting
Housework
Work
Other
```

大文字小文字と `Wake-up` のハイフン等の軽微な表記差だけを正規化する。CASASのraw activity名を予測語彙の別名としては受理しない。`Noise`, `Ambiguous` を含む語彙外ラベルは `unknown` として記録し、`Other` へ自動変換しない。

## 注意点

- 評価6ではラベル順序を評価しない。`ADL系列ラベル` という名前でもsetとして扱う。
- 154日版の提案手法出力と14日版の前処理済み代表状態系列ベースラインを混ぜて比較しない。
- 既存のLLM出力に `ADL系列ラベル` がない場合は `prediction_status=missing` として0点にし、分母から除外しない。
- 予測ラベル集合を \(C\) と書く場合、\(C\) は10カテゴリへの軽微な表記正規化後の集合である。語彙外ラベルを含むレコードでは \(C\) を有効な予測集合として採点せず、`unknown` として0点にする。
- `output/<model>/6_adl_evaluation_aruba_individual_15_0_14days/` は個別センサ既定の評価6用中間出力であり、最終結果は `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/` に保存する。部屋統合を選ぶ場合だけ既存互換の `aruba_` 名を使う。

## 2026-10-29: 照合と生成再開の修正

exact/skip-otherとも日・時間帯・gapを越える一致を数えず、状態区間の不正・重複・逆順は停止する。holdoutの空・逆転期間とstate/GTそれぞれの期間不足を拒否する。Full/Strict再開は完成prompt・設定・コードの生成契約を検証する。Strictの正常な空出力はcomplete、不正recordの部分採用・成功までの再試行・paired採点からの黙示除外は認めない。CSV/JSONの既存指標と列は維持し、保存結果は未更新。[詳細・未決事項](../research/implementation_readiness_2026-10-29.md)。

2026-10-29 H7補修: 照合前に状態区間を日・時間帯境界で分割する。例: A=[05:59,06:01), B=[06:01,06:02) はMorning内のA→B=[06:00,06:02)を保持する。境界をまたぐA→B自体、gap、逆転、重複、長さ0は受理しない。exactとskip-otherで共通。`All`も連続性・同日同帯の制約を免れない。

2026-10-30: 通常CLIは独立Wake-upイベントの時刻CSV・run別指標CSV・定義/観測範囲JSONも出力する。CASAS未指定で古いADL CSVを使う場合はイベント採点unavailable。新しい評価7 manifestにラベル方式・overlap閾値・match-modeがあれば採点条件との不一致を拒否する。`artifact_namespace`付きmanifestではモデル内の新namespaceへFull/Strictのパターン・採点・state seriesのパスを分離する。旧manifestは従来パスの互換読込を維持する。

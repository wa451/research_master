# 評価7: 14日・全28条件・各5 runのADL解釈ラベル精度パラメータ感度分析

2026-10-30以降の正式再選定は[固定protocol](../research/regeneration_protocol_2026-10-30.md)を使う。`BPM_GENERATION_RELEASE`指定時はSol・全28条件・全5 run・全4時間帯・9カテゴリ・exact照合を検査し、欠損skipと旧release出力を拒否する。新best manifestへrelease SHA-256を保存し、Full/Strictは同じ選定契約を検証する。

Claude Opus 5.5の評価7は、GPT-6.2 Sol版と同じ28条件・5 run・4時間帯（560要求）を生成専用workerで実行できる。Opus用protocol/release/要求契約と保存先はSol版から分離され、通常のAPI許可は既定OFF。Opus版の評価7本体・採点・条件選定は提供せず、下流K/hにも使用しない。評価5・6・8・9・10の選定元はGPT-6.2 Solの正式manifestである。

Opusは同じ凍結済み560要求計画からK=15、h=0（学習14日、5 run×4時間帯）の20要求だけを先に実行できる。結果は計画上の同じ条件ディレクトリに保存する。全条件を同じreleaseで再開すると、正常応答と統合済み出力の一致を検証できた条件を完了済みとして扱う。優先条件だけの完了記録では、全28条件の評価7を完了扱いにしない。[ダッシュボード手順](../operations/dashboard.md#opusのk15h0を優先生成する)

> **モデル別保存:** 個別センサ条件のLLM JSON/checkpointは `results/<model>/aruba_individual_{K}_{h}_{days}days/`、holdout既定の正式な複数run集計は `results/<model>/7_param_search_14d_5runs_individual_holdout/` に保存する。部屋統合条件は互換の `aruba_{K}_{h}_{days}days/` と `7_param_search_14d_5runs_holdout/` を使う。`_holdout` がない旧出力先はlegacy全220日成果物として保持する。state seriesとnetworkは `output/<model>/` / `picture/` に残すが、表現名を含むパスで分離する。

## 目的

提案手法単独について、代表状態数 `K` とハミング距離閾値を変化させたときのADL解釈ラベル精度を比較し、最適なパラメータ条件を選ぶ。

評価6と同じset評価を使うが、評価7ではLLM単独ベースラインとは比較しない。比較対象は提案手法のみである。

## 期間分割（既定: holdout）

評価7は最終性能を報告する評価ではなく、実験条件選択のvalidationである。状態表・状態遷移ネットワーク・LLMパターンは先頭14日で作り、各 `K,h` のF1はDay 15–154だけで計算する。Day 155–220のstate series、pattern occurrence、ADL正解は選択に使用しない。評価7終了時には、選択指標・期間・表現名を含む `evaluation7_best_condition_manifest.json` を保存し、評価6へ渡せる。

| 期間 | 用途 |
|---|---|
| Day 1–14 | 代表状態表、ネットワーク、LLMパターン生成 |
| Day 15–154 | 評価7 validation / `K,h` 選択 |
| Day 155–220 | 評価6の独立test。評価7は使用しない。 |

すべての採点入力は半開区間 `[start, end)` で制限する。期間境界をまたぐADL区間はclipするため、Day 154/155の境界で二重計上しない。従来の全220日採点を再現するには `--split-mode legacy` を指定する。legacyでもパターン生成は先頭14日であり、採点だけが全期間になる。

## 評価方法

正式releaseでは、採点前に正解入力、状態系列、生成契約、run出力と時間帯checkpointのSHA-256を取得し、採点後と完了記録の作成前に再照合する。全条件とrunの完了を再検査してから `evaluation7_completion.json` を作成し、選定manifest、集計表、run別表、明細と入力のハッシュを記録する。評価10はこれらのファイルを再読込し、run別表から既存の選定規則で順位を再計算する。完了記録と全ファイルを同時に書き換える行為を、この記録単体では検出できない。採点中に変更されて照合前に元へ戻された入力も検出できない。

各パターンについて以下を比較する。

| 種類 | 内容 |
|---|---|
| 予測ラベル | LLMが各パターンに付与した `ADL系列ラベル`。 |
| 正解ラベル | パターン出現区間がCASAS正解ADL区間と重なった結果から得られるADL集合。 |

ラベル順序は使わず、ADL集合として評価する。

| 指標 | 定義 |
|---|---|
| Accuracy / Exact Set Match | `pred_adl_set == true_adl_set` の割合。 |
| Jaccard Similarity | `|pred ∩ true| / |pred ∪ true|`。 |
| Multi-label Precision | `|pred ∩ true| / |pred|`。 |
| Multi-label Recall | `|pred ∩ true| / |true|`。 |
| Multi-label F1 | PrecisionとRecallの調和平均。 |

評価状態と分母は評価6と共通である。conditionalは出現あり・正解定義可能なレコードを分母とし、end-to-endは `no_adl_overlap` だけを正解未定義として除外して、`no_occurrence` を0点で含める。両方とも `prediction_status=missing|unknown` を0点で分母に含める。coverage、各状態の件数・割合、時間帯境界横断件数も条件別に保存する。

既定では後方互換列 `mean_multilabel_f1`、すなわち `end_to_end_mean_multilabel_f1` が最適条件の選択指標である。`--selection-metric` で `mean_jaccard` や `mean_accuracy` などに変更できる。

Ground Truthは[評価6の集合定義](evaluation_6_adl_interpretation_set.md#正解adl集合)を共用する。2026-10-29以降は`--label-mode nine`が既定。旧10カテゴリは`legacy10`、新Wake-upは[独立イベント評価](../research/wakeup_event_definition.md)として保存する。保存済み28条件×5 runを別出力へ再採点し、F1・Jaccard・exact set matchの既存tie-breakで順位を比較する。新bestを下流へ自動反映しない。欠損条件・runを黙って除外しない。

## 入力

| 入力 | 既定・例 | 役割 |
|---|---|---|
| センサ表現 | `individual`（既定） | 物理センサ34個を `Bedroom_M001` のように個別特徴量として保持する。`room` は従来の10部屋・場所ラベルへの統合条件であり、比較用に明示指定する。 |
| 提案手法LLM JSON | `results/<model>/aruba_individual_{K}_{hamming}_{days}days/llm_sequences_modes_{K}_{hamming}_{days}days_1.json` | `ADL系列ラベル` を持つ個別センサ既定の提案手法出力。 |
| 状態系列CSV | `output/<model>/6_adl_evaluation_aruba_individual_{K}_{hamming}_{days}days/state_series.csv` | 当該入力条件の代表状態定義を固定し、抽出側と同じ `network-equivalent`（1秒Sample-and-Hold、遅延OFF、Hamming最近傍写像、連続圧縮）で全220日を写像する系列。holdout既定ではDay 15–154だけを照合する。 |
| ADL正解データ | `new_labeled_data/aruba.txt` | CASAS activity `begin/end` からADL正解区間を内部生成する。 |

条件ごとの入力パスが既定命名と異なる場合は、`--patterns-template` と `--state-series-template` を使う。

| 実行区分 | 条件 | run | state series | 出力先 |
|---|---|---:|---|---|
| 正式評価 | `K=10,15,20,25,30,35,40` と `hamming=0,1,2,3` の全28条件、`days=14` | 各条件 `1--5` | 条件別パス | `results/<model>/7_param_search_14d_5runs_*_holdout/` |

`output/<model>/6_adl_evaluation_aruba_individual_{K}_{hamming}_{days}days/state_series.csv` を個別センサ既定の各条件入力に使う。全条件を同じ5 runで評価し、条件ごとの平均と標準偏差から最適条件を選ぶ。評価5・6の正式条件 `hamming=0` との不一致は [KI-01](../research/known_issues.md#ki-01) で追跡する。state seriesは正式workflowで抽出側と同じ `network-equivalent` 前処理へ統一済みであり、旧event-driven系列は再利用しない（[KI-06](../research/known_issues.md#ki-06)）。

## 実行コマンド

`--days 14` は状態遷移ネットワークの構築およびLLM入力に使う先頭14日を表す。各条件の `evaluate_adl_labels.py --write-state-series` は、その14日条件で作成した代表状態定義を固定して全220日を写像した状態系列を生成する。holdout既定の評価7はこの系列のDay 15–154だけでADL集合整合性を算出する。

個別センサ条件の state table・network・LLM成果物は `aruba_individual_{K}_{h}_{days}days` を含むパスへ保存され、従来の部屋統合条件は既存互換の `aruba_{K}_{h}_{days}days` を使う。両条件の成果物を同一パスに混在させない。

正式workflowのstate series生成は `--state-series-preprocessing network-equivalent` と、network構築時と同じ `--smoothing-window-sec` を明示する。`--state-series-days 14` は指定しない。したがって先頭14日はstate table・network・LLM patternの生成だけに使い、固定state tableは全220日へ適用される。評価7が読むのはそのうちDay 15–154だけである。

小さい設定で既存出力だけを使って確認する例（正式条件外）:

```bash
uv run python scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py \
  --n-states-list 15 30 \
  --hamming-thresholds 1 \
  --days 30 \
  --runs 1 \
  --labeled-casas new_labeled_data/aruba.txt \
  --output-dir results/7_param_search \
  --min-overlap-ratio-for-true-label 0.10 \
  --selection-metric mean_multilabel_f1 \
  --skip-missing-conditions
```

正式な全条件・5 runの実行:

```bash
uv run python scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py \
  --n-states-list 10,15,20,25,30,35,40 \
  --hamming-thresholds 0,1,2,3 \
  --days 14 \
  --runs 5 \
  --sensor-representation individual \
  --labeled-casas new_labeled_data/aruba.txt \
  --output-dir results/<model>/7_param_search_14d_5runs_individual_holdout \
  --split-mode holdout --generation-days 14 \
  --validation-start-day 15 --validation-end-day 154 \
  --test-start-day 155 --test-end-day 220
```

前段の構築・LLM抽出・state series作成も、個別センサを明示する場合は同じ指定を使う。

```bash
uv run python scripts/run_build_network_from_labeled_casas.py \
  --sensor-representation individual \
  --days 14 --n-states 15 --hamming-threshold 0

uv run python scripts/run_llm_extraction.py \
  --sensor-representation individual \
  --days 14 --n-states 15 --hamming-threshold 0 --runs 5
```

従来の部屋統合条件を再現・比較する時だけ、両コマンドと `evaluate_adl_labels.py` に `--sensor-representation room` を指定する。表現間で特徴量数が異なるため、ハミング距離の絶対値を同じ意味として扱わず、各表現内でK・hの感度分析を完結させる。

既存の30日・二段階探索の成果物を上書きしないよう、個別センサ既定の正式出力先は `results/<model>/7_param_search_14d_5runs_individual_holdout/` とする。CLI引数を省略した既定値は正式条件ではない。

## 旧二段階探索との互換性

`--conditions-file` と `run_evaluation7_top_condition_repeats.py` は、過去の30日・上位10条件二段階探索を再評価するために残す。正式な評価7の入力・出力・見積もりには使わない。

## 出力

出力先: `results/<model>/7_param_search_14d_5runs_individual_holdout/`

| 出力 | 内容 |
|---|---|
| `evaluation7_condition_summary.csv` | 条件ごとの主比較表。順位、conditional/end-to-end指標、coverage、各状態の件数・割合を含む。従来の `mean_*` はend-to-endの別名。 |
| `evaluation7_condition_summary_by_run.csv` | runごとの条件別summary。 |
| `evaluation7_pattern_set_details.csv` | 条件別・run別・パターン別詳細。 |
| `evaluation7_by_pred_label.csv` | 条件別・予測ラベル別集計。 |
| `evaluation7_by_true_label.csv` | 条件別・正解ラベル別集計。 |
| `evaluation7_by_time_band.csv` | 条件別・時間帯別集計。 |
| `evaluation7_summary.json` | 入力条件、閾値、skipped条件、最適条件、出力ファイル一覧。 |

正式結果は `results/<model>/7_param_search_14d_5runs_individual_holdout/` に保存する。各条件のsummaryには `num_runs=5`、run別summaryにはrun 1--5が記録される。旧二段階探索の結果は比較用に既存ディレクトリへ残す。

## 最適条件の判断

`evaluation7_condition_summary.csv` の `rank=1` が、`--selection-metric` に基づく最適条件である。既定ではend-to-endの `mean_multilabel_f1` が最大の条件を選ぶ。同点の場合は、end-to-endのJaccard、Accuracy、代表状態数、ハミング距離の順に安定的に順位付けする。conditional指標は併記するが、現CLIの条件選択には使用しない。

`evaluation7_summary.json` の `best_condition` にも同じ情報を保存する。

## Streamlitアプリからの実行

GPT-6.2 Solの正式生成は、既存ダッシュボードの「評価7の正式パターン生成」から行う。
検証済みの14日入力を引き継ぎ、生成専用バッチで全560要求を処理する。
生成と保存までの操作、前処理の照合、並列数、オフライン検証、中断・再開は[ダッシュボード手順](../operations/dashboard.md#評価7のステップ)を参照。
正式生成後は同じ画面の「評価7本体とK・h選定」から凍結済み評価CLIを実行できる。採点・K/h選定は生成とは別の操作であり、正式完了記録と選定manifestを生成releaseに結び付けて保存する。


```bash
uv run streamlit run app/streamlit_app.py
```

左サイドバーで「評価7」を選ぶ。正式条件の `days=14`、全28の `K/hamming` 条件、各5 runは画面で固定される。`チャタリング除去時間（秒）` は全条件の代表状態・状態遷移ネットワーク作成コマンドへ共通で渡される。

画面では、以下の正式手順を表示する。

1. 代表状態・状態遷移ネットワークを作成
2. 全条件の提案手法LLM run 1--5を生成
3. 評価7用 `state_series.csv` を作成
4. 全28条件をrun 1--5で評価し、条件ごとの平均と標準偏差を集計

「不足ファイル生成 + 評価本体」を使うと、不足しているステップだけを上から実行し、最後に全条件の5回平均を計算する。各ステップには入力/出力ファイルの存在チェックも出るため、一部だけ再実行したい場合は個別ボタンで実行できる。Streamlitは内部処理を重複実装せず、既存CLIと評価7スクリプトを呼び出す。

結果タブでは `evaluation7_condition_summary.csv` と `evaluation7_summary.json` を確認でき、最適な代表状態数・ハミング距離も表示される。

サイドバーの `APIテスト` は、評価実験と切り離した事前確認用である。`K=10, hamming=2, Morning` を既定として、選んだ1条件・1 run・1時間帯のプロンプトを実APIへ1回だけ送り、初回応答がJSON配列のみで返り、各要素が `パターン名`、`ADL系列ラベル`、`解釈の根拠`、`遷移のパターン` の4キーとプロンプトの値制約を満たすかを検証する。API許可は既定OFFで、失敗時もraw responseと検証JSONを `results/<model>/api_smoke_tests/` に保存する。これは正式な評価7の5 runやcheckpointを更新しない。

## 注意点

- 評価7スクリプト自体は後段評価であり、状態遷移ネットワーク構築やLLM抽出は実行しない。Streamlitの前段ステップは既存CLIを呼び出して不足入力を作るための補助である。
- 必要な `state_series.csv` と提案手法JSONがない条件は、既定ではエラーになる。
- 許可語彙は `Sleep, Wake-up, Meal, Relax, Outing, Hygiene, Toileting, Housework, Work, Other` の10カテゴリである。`Noise`, `Ambiguous` およびその他の語彙外予測は `unknown` として警告・記録し、`Other` へ変換しない。
- time-band awareレコードは、半開区間 `[start,end)` 全体が同じ時間帯に含まれるexact出現だけを使う。境界横断は除外し、件数・割合を保存する。
- 感度分析で未生成条件を含めたい場合は、先に `run_build_network_from_labeled_casas.py`, `run_llm_extraction.py`, `evaluate_adl_labels.py --write-state-series` で条件別入力を作成する。
- `--skip-missing-conditions` を付けると、入力がない条件をsummary JSONへ記録してスキップする。
- `--conditions-file` は過去の選抜条件を再評価する互換用であり、正式な全28条件評価には使用しない。

## 2026-10-29: 再選定前の入力検証

共通の状態系列loader・照合は不正区間と日/帯/gap越しの一致を拒否する。validationはstate/GTそれぞれの期間が不足すると停止する。既存の順位・best K/hは再計算していない。[修正と再実行順序](../research/implementation_readiness_2026-10-29.md)。

2026-10-30: 新best manifestは`scoring_label_mode`、`wakeup_definition`、overlap閾値、match-mode、任意の`artifact_namespace`を保存し、評価6が整合を確認する。独立イベントの出力は評価6と同じ3ファイルで、run/condition別に保存する。`--artifact-namespace regeneration_20261030`は新しいモデル内保存先を束縛する。patterns/state-series templateとoutput-dirを同じnamespaceのcanonical pathへ明示し、不一致や旧パスへの参照を拒否する。条件の自動伝播は実行しない。

正式releaseでは14日STN、状態表、state seriesの準備記録を生成契約と結び付け、採点・完了検証時に照合する。

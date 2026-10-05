# 研究コードの信頼性・再現性監査（2026-10-04）

## 結論と監査の範囲

**現在の結果を、未修正・未注記のまま最終的な論文の性能表として採用することは推奨しない。** 時間帯別ネットワークの時間・遷移計算に、保存済み成果物でも確認できる問題がある（C1）。さらに、同じ結果集合から作った表でも、run/seedの集計単位が異なるため数値が一致しない（H4、H5）。これは全結果の無価値を意味しない。再生成が必要な問題、既存predictionの再採点で対応できる問題、表の再集計だけで対応できる問題を分けて扱う。

対象コードは監査開始時の commit `dd3444ce6098eb41dd39ada484ef144c17acdc26`。調査は2026-10-03〜04に実施。研究処理・指標・閾値・分割・seed・既存成果物は変更していない。実API呼び出しも行っていない。今回追加するのは本報告、再現用資料、文書の参照と引継ぎだけである。

評価6〜9を中心に、共有前処理、状態生成・写像、遷移、評価1〜5の旧経路、評価10、LLMクライアント、checkpoint、モデル比較、汎用集計、ダッシュボードのCLI配線、Hestiaの生成・評価・集計と既存テストを追跡した。171個の追跡対象Pythonファイルは全て構文解析した。ただし全ファイルの全行を手動で証明したものではなく、Studioの描画等の周辺UIや外部APIサービス自体の動作は完全監査の対象外である。

判定は次を区別する。

- **実成果物で確認**: 保存済み結果またはmetadataに現れている。
- **最小再現で確認**: 現行コードと小さな入力で発生する。保存済み全実験への影響は別途判定する。
- **仕様不一致／条件付きリスク**: コード、文書、研究上の解釈が一致しない。研究意図を推測して正当化しない。

Criticalは主パイプラインの研究結果を変え得る確定問題、Highは数値・比較・再現性に大きく影響する問題、Mediumは限定経路・条件での正しさや記録の問題、Lowは構造・保守・効率の改善候補とした。F1が上がる方向に働く可能性がある場合も、観測なしに実際の上昇を断定しない。

## 1. 実際の処理フロー

| 段階 | 主な実装 | 確認した動作・注意 |
|---|---|---|
| 入力 | `visualization/state_transition_visualizer.py`、`evaluation/adl.py`、`llm/direct_log_extractor.py` | CASASのラベル付き原文と、date/time/sensor/valueのイベントCSVを別経路で読む。CASAS→LLM用イベント変換では活動ラベルを取り除く。 |
| 前処理 | `states/`、visualizer、`adl.py::build_network_equivalent_state_series_from_labeled_casas` | 固定時刻の状態保持、通常1秒刻み、ONの遅延OFF平滑化。trailing windowであり、確認した正式経路に未来のセンサ値を使う処理はない。旧event-driven経路とは同一ではない。 |
| 代表状態 | visualizer、`states/state_mapping.py` | 連続重複を圧縮した状態の出現回数で上位Kを選ぶ。滞在時間上位Kではない。Hamming距離がh以内の代表状態へ写像し、それ以外は「その他」。同距離は代表状態の順序に依存する。 |
| 状態系列 | `adl.py`、`direct_log_extractor.py` | 状態定義TSVを用いたinterval CSV、LLM用の状態系列を作る。正式評価6・7は生成時と照合時をnetwork-equivalentに合わせる。 |
| ネットワーク | `visualization/state_transition_visualizer.py` → `network/transitions.py` | 時間帯別の状態頻度、遷移確率、平均滞在時間をJSON化。ここにC1がある。 |
| LLM入力 | `llm/pattern_extractor.py`、`direct_log_extractor.py`、`prompts/` | 提案手法は状態遷移JSON、directは状態表と系列等。Fullは別prompt・処理、Strictは共通prompt/schemaで表現だけを切り替える。 |
| API | `llm/client.py` | Gemini / Bedrockのbackend分岐。model IDを解決して渡す。run番号をLLMの乱数seedには渡していない。 |
| 応答 | 同client、各extractor、`evaluation/strict_ablation.py` | JSON候補抽出、キーの別名正規化、系列・ADLラベル解析、重複除去。FullとStrict、proposalとdirectで一部方針が異なる。 |
| 正解・照合 | `evaluation/adl.py`、`adl_interpretation_set.py`、`adl_correspondence.py` | ラベル区間をADLへ変換し、状態系列の出現区間との重なりを計算する。評価ごとに「正例」の単位が異なる。 |
| 集計 | `scripts/evaluate_*.py`、Hestia `experiments/evaluation.py` / `duration.py` | run平均、seed平均、時間帯別集計を行う。全てが同じ階層ではない（H4、H5）。 |
| 保存・閲覧 | `llm/result_paths.py`、各writer、`scripts/freeze_and_audit_model_comparison.py`、`summarize_results.py`、`support/research_browser.py` | モデル別results、checkpoint、CSV/JSON/Markdown、比較表、snapshot。閲覧・汎用集計が元の生成や統計の誤りを自動修復するわけではない。 |

この表の `evaluation/` 等は [src/behavior_pattern_mining/](../../src/behavior_pattern_mining/) 以下。設定の正本の一つは [configs/default.yaml](../../configs/default.yaml) だが、正式評価のCLI・manifestが上書きする。YAMLの既定K=15/h=1/days=154を、全成果物の条件と解釈してはいけない。

時間帯の実装上の既定は **Morning [06:00,10:00)、Daytime [10:00,18:00)、Night [18:00,24:00)、Midnight [00:00,06:00)**。Midnightは当日の0時〜6時であり、前日Nightと自動で一つの活動日にまとめる定義ではない。

## 2. 評価6〜9と依存関係

| 評価 | 目的・入力 | 実行入口・主要モジュール | 正式条件・反復 | 出力・集計・依存 |
|---|---|---|---|---|
| 6 Full | 抽出したパターンのADLラベル集合が、出現区間から得た正解集合と整合するか。提案手法とdirectを比較 | [evaluate_6_compare_adl_interpretation_set.py](../../scripts/evaluate_6_compare_adl_interpretation_set.py)、`adl_interpretation_set.py` | Aruba個別センサ、生成Day 1–14、test Day 155–220。評価7の選定manifestからK/hを解決。保存済み選定はK=10/h=2。5 LLM run | `evaluation6_method_comparison_by_run.csv`、method summary、pattern details、時間帯・ADL別CSV、usage、summary JSON。overallはrunごとのmetricを平均。時間帯・ラベル表はH5。 |
| 6 Strict | 状態ネットワークと直接状態系列の表現差を、共通prompt/schemaで比較 | [run_evaluation6_strict_ablation.py](../../scripts/run_evaluation6_strict_ablation.py)、[evaluate_6_strict_ablation.py](../../scripts/evaluate_6_strict_ablation.py)、`strict_ablation.py` | 同じ選定manifest、入力期間・状態表・時間帯、通常5 run。両手法でcompleteなrunの共通集合を採点 | `raw_api/`、`parsed/`、`normalized/`、`run_N_metadata.json`とevaluation配下。空出力・再開時の扱いにH1/H2。 |
| 7 | K×hの感度・条件選定 | [evaluate_7_parameter_sensitivity_adl_interpretation.py](../../scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py)、`evaluation7_staged.py`、評価6の集合指標 | 正式workflowは生成14日、validation Day 15–154、K=10,15,…,40 × h=0,1,2,3 =28条件、各5 run（140行） | 条件×run明細・summary・best condition manifest。評価6/8/10へ条件を渡す。旧30日・段階探索は互換経路であり現在の正式実験とは別。 |
| 8 | 頻出度ごとの解釈整合性、proposal対directの層別比較 | [evaluate_8_frequency_stratified_adl_consistency.py](../../scripts/evaluate_8_frequency_stratified_adl_consistency.py) | 評価6の同じtestとrun。fixed / tertile等で層別。新規LLM生成なし | 評価6detailsと出現明細を利用。own-IDで出現を結び付け、物理区間一意化と所有権検査を行う。異なるIDへの系列fallbackを復活させてはいけない。評価6修正の影響を継承する。 |
| 9 本実験 | 合成ログにおけるcanonical系列回収とADL意味対応 | [evaluate_9_hestia.py](../../scripts/evaluate_9_hestia.py) → `evaluation9_hestia.py` → Hestia experiment CLI / worker | 3住宅×2揺らぎ条件、seed=11,22,33、各3 LLM run。train14日/test7日、K=15/h=0/smoothing=0の計画 | plan/run/prepared/complete metadata、系列prediction、採点JSON、`evaluation9_summary*`。seed内run平均→seed間平均・標本SD。欠落/invalid runを持つseedは主集計から除外し件数を報告する。 |
| 9 期間感度 | 同じログの履歴日数による変化 | [evaluate_9_duration.py](../../scripts/evaluate_9_duration.py)、Hestia `experiments/duration.py` | 同じ35日rawログからtrain=3/7/14/28日、共通test Day 29–35。6条件×3seed×3 LLM run×4期間 | `evaluation9_duration_summary*`。seed内平均、seed間SD、14日基準のpaired delta。期間ごとに独立な住宅を生成した実験ではない。 |

評価5はtrain側でパターンとADLの対応を学習し、testで有用性・断片化等を評価する。正式経路のtrain154/test66と、評価6・7の生成14日/validation140日/test66日を混同しない。評価4の区間検出指標、評価6のパターン解釈指標、評価9の系列回収F1は、同じ名前でも測っている対象が違う。

```mermaid
flowchart LR
    A[Aruba Day 1–14] --> N[代表状態・時間帯ネットワーク]
    N --> P[28条件 × 5 runの抽出]
    V[Day 15–154 正解] --> E7[評価7 validation]
    P --> E7
    E7 --> M[選定manifest]
    M --> E6[評価6 Full / Strict]
    T[Day 155–220 正解] --> E6
    E6 --> E8[評価8 頻度層別]
    M --> E10[評価10 別の実宅ログ]
    H[Hestia seed別ログ] --> HN[trainのみの状態表・ネットワーク]
    HN --> E9[評価9 系列回収・ADL意味対応]
```

確認した正式6/7経路では、testのGTをLLM promptへ渡したり、testのmetricでK/hを選んだりする処理は見つからなかった。Hestiaもtrainだけから代表状態・canonical goldを作り、testは固定写像と採点に使う。これは「全ての旧CLIや手動指定でもリーク不可能」という保証ではない。H6、H9の経路を別に扱う必要がある。

## 3. 保存形式と実結果の棚卸し

`results/` は22,794ファイル。モデル別の主なファイル数はSol 6,561、Fable 5,301、Gemini 1,851、snapshot 9,045、モデル比較36。snapshotの9,045にはmanifest等も含み、独立実験数を意味しない。

| 層 | 実際に存在する形式 | 読み取れるもの・欠けるもの |
|---|---|---|
| 元入力・状態 | CASASテキスト、イベントCSV、状態定義TSV、start/end/stateのinterval CSV | センサ表現・状態写像・時刻。全成果物で一律のinput hashがあるわけではない。 |
| ネットワーク | `picture/<dataset>_<K>_<h>_<days>days/state_transition_*.json` | 時間帯、状態・遷移・滞在時間。既存pathにはsmoothing等が含まれず、同じpathが同一実験を保証しない。 |
| LLM prediction | grouped time-band JSON、flat record list、`run_N`のファイル、mode checkpoint | 系列、ADL、自然言語根拠等。共通parserは複数のキー表現を受理する。 |
| 設定 | YAML、model metadata JSON、selection manifest、Hestia experiment/run/prepared JSON | K/h/days・model・seed等。ただし旧結果には完全な設定snapshotやprompt hashがない。 |
| metrics | run別CSV、summary CSV/JSON、pattern details、time-band CSV | metric値と集計単位を合わせて読む必要がある。summaryだけからrun分散を復元してはいけない。 |
| usage | run/mode別CSV、checkpoint metrics、Strict attempt metadata | input/output/total tokens、API呼出時間等。失敗attempt、課金区分、実費が完全には残らない。 |
| model/run/seed | `results/<model>/`、metadataのprovider/model ID、run番号、Hestia plan内seed | ArubaのLLM run番号は乱数seedではない。未保存seedはnullのままにする。model directory名だけでは実行時設定の証明にならない。 |
| timestamp | checkpointの実行時刻、metadataの作成・更新時刻 | `recorded_at`等を全て実験開始時刻と解釈してはいけない。ファイルmtimeも代用しない。 |

主な現行保存先には `7_param_search_14d_5runs_individual_holdout/`、`6_adl_match_individual_holdout_test_direct_time_split/`、`6_strict_ablation/`、`8_vs_llm_own_id_fixed/{fixed,tertile}/`、`9_hestia/` がある。評価6は旧配置と現在の条件別配置が共存する。Geminiには旧実験やpilot/smokeもあり、同名metricという理由だけでBedrockの正式結果と同列に平均してはいけない。

既存の汎用集計を読み取り専用で実行した結果は **3,694 record、789 group、1,105 warning**。warningの内訳は、`cost_unavailable`383、`producer_missing_usage`4、`missing_metric`54、`empty_band`66、`token_accounting`481、`incomplete_usage`4、`missing_file`5、`missing_linked_usage`108だった。これは1,105個の独立した科学的バグではない。元データが持たない指標、空の時間帯、同じ原因から派生する警告を含む。欠損を0として補完せず出力できていることは確認した。

## 4. 指標・比較の読み方

### 評価6・7・8

正解ADL集合は、パターン出現区間とGTの重なり時間からADLごとの比率を計算し、通常0.10の閾値で集合化する。これは各ラベルの秒数の和で正規化した比率であり、常に一意な実時間に対する占有率とは限らない。

一つの予測集合Pと正解集合Gについて、共通部分からPrecision、Recall、F1、Jaccardを計算する。各pattern×time-bandのmetricを平均し、overallではさらにrunごとの平均を取る。**micro-F1でもラベルmacro-F1でもなく、パターン単位のsamples型の平均**である。F1は平均Predictionや平均Precision/Recallから再計算していない。

| 状態 | 確認した主な扱い |
|---|---|
| patternの出現がない | end-to-end側は0、出現条件付きmetricはnull。 |
| 出現はあるが対応GTがない | 正解集合が定義できず、対象metricはnullとして分母から外す。件数併記が必要。 |
| 正解があり予測ADLが欠落・不明 | Fullでは0として扱う経路がある。Strictの事前除外はH2。 |
| 複数ADL | 集合として重複を落とし、部分一致を計算。順序の正しさを測るmetricではない。 |
| Other | 明示的なADLラベル、未写像状態「その他」、GTの未注釈を区別する。いずれも同じ0クラスに変換しない。 |
| 両集合が空／metricが未定義 | 正解未定義と正解あり予測なしを区別する。全ての空を一致=1にする実装ではない。 |

**このRecallは、生活全体のADLを漏れなく検出した割合ではない。** 抽出されなかったパターンや活動が、そのまま全てFNとして分母へ入る設計ではない。「ADL検出Recall」とだけ書くと、実装が測る解釈整合性より強い主張になる。自然言語の根拠文の正しさも、この数値だけでは保証しない。

### 評価9とその他

評価9のprimary P/R/F1は、train target episodeから決めたcanonical goldと、一意な `(time_band, state sequence)` の**系列集合exact match**。`adl_macro_f1`は別途、testの活動ラベル付き時間領域で測るADL指標である。canonical goldはHestia内部のtemplateそのものではなく、センサ観測と代表状態写像を通した候補から決める。観測不能な活動の扱いを併記する必要がある。

Hestiaのprimary指標では、抽出集合が空ならPrecision=null、goldが空ならRecall=null、両方空ならF1=null、片方だけ空ならF1=0。評価6の空集合の扱いと混在させない。native集計のSDはseed内run平均に対する**seed間標本SD**であり、1 seedならnull。

評価4は活動区間のIoU等による検出評価、評価5にはGTとの対応・有用性・断片化等がある。評価10はGTがない再出現診断であり、ADLのPrecision/Recall/F1とは呼べない。

Fullのproposal/directは入力表現だけでなくpromptや後処理等も異なるため、pipeline比較として解釈する。表現だけの因果的な効果を主張するにはStrictを使い、その前提もH1/H2/C1の解消後に検証する。Fableの正式な評価7は現在の保存集合で確認できず、Solで選んだK=10/h=2を共通利用している。これは固定共通条件の比較であり、両モデルを個別最適化した比較ではない。

評価5側のbaselineは、主に `adl_correspondence.py` の以下の定義を使う。名前から別の一般的なアルゴリズムを推測しない。

| 手法 | 現行の候補・制約 | 公平性の確認点 |
|---|---|---|
| Frequency | 圧縮状態系列の連続n-gramを数え、出現回数順に上位を取る | train-only系列、長さ、top-k、gap/日境界を共通条件として記録する。 |
| Rule-L | Frequencyから「その他」等のnoise stateを含む系列を除外 | 候補母集団はFrequency由来。 |
| Rule-M | Rule-Lに加えA→B→A型、2状態の交互反復を除外 | この判定自体は経過秒を見ない。「短時間往復」の時間閾値があると説明しない。 |
| Rule-S | Rule-Mに加え、系列内で状態が再出現するものを全て除外 | 正当な循環行動も候補から外れる手法として解釈する。 |
| FP-Growth-style | 連続n-gramをitem、開始日×時間帯をtransactionとした1-item supportで選択 | 一般的FP-tree/itemset探索との違いと境界条件はM3。 |
| FP-Growth + filter | 上記候補から自己遷移・Other往復・交互反復・長いmedian/p90 durationを除外 | 長さ/時間の規則をGT性能を見て後から変更しない。 |
| Transition | train系列の遷移確率を用い、指定長のpathを列挙し確率積等で順位付け | 辺が存在しても全系列が実際に出現したとは限らず、出現0の候補もあり得る。旧standalone実装の再訪禁止等の設定と混同しない。 |

正式評価5でこれらをtrain側から新規生成する経路は確認した。ただしcache検証はH9の通り不統一で、時間帯付きproposalと時間帯なし候補、出力件数、長さ分布も同じとは限らない。静的baselineを同じまま5回載せても、5回の独立抽出にはならない。

## Critical

### C1. 時間帯フィルタ後の隣接行を結び、時間帯外・翌日までの時間と人工的遷移を計上する

- **対象ファイル・関数:** [state_transition_visualizer.py](../../src/behavior_pattern_mining/visualization/state_transition_visualizer.py) の `_filter_by_time_mode`（428行〜）、`compute_transition_matrix_by_modes`（626行〜）、`_build_transition_export_payload`（753行〜）。[network/transitions.py](../../src/behavior_pattern_mining/network/transitions.py) の `compute_state_durations`。
- **問題・根拠:** 全日程を圧縮した変化点列を時刻だけで絞り、残った隣接行のtimestamp差を状態滞在時間とする。Morningの最終行から翌日のMorning先頭までを同じMorningの時間として足し、遷移もつなぐ。時間帯開始前から持続する状態は変化点がないと落ちる。日数も残った変化点から数える。終端状態には1秒を与える。
- **発生条件:** 複数日の時間帯別ネットワーク、時間帯境界をまたいで持続する状態、変化点のない日等。2日分の07:00 A→09:00 Bを与えると、Morning滞在合計は**93,601秒**。2日間のMorning全体ですら最大**28,800秒**であり、B→Aの人工遷移確率も**1.0**となる。
- **実成果物:** `picture/aruba_individual_10_2_14days/state_transition_*.json` の状態別平均滞在分/日を合計すると、Morning **1351.363分（上限240）**、Daytime **1366.144分（480）**、Night **1362.850分（360）**、Midnight **1358.047分（360）**。allは約1439.999分。この過大な時間情報がLLM入力JSONに入る。
- **研究結果への影響:** proposalの入力情報が誤り、解釈・系列抽出・K/h選定が変わり得る。C1はF1を必ず上げるという主張ではない。正式6/7、これを使う8、共有visualizerを使う5やHestia9等に波及する。Strictもネットワーク側を共有する。評価10は独自の日単位segment/duration実装なので、この欠陥を同一理由で適用しない。
- **推奨修正:** 半開区間を各日・各時間帯の境界で切断し、開始時の持続状態を含める。実際に連続する区間間だけで遷移を作る。観測日数・欠損時間を明示し、各日のduration保存則をテストする。
- **再実行:** **必要。** 修正後のネットワークとLLM抽出を新しい出力先で生成し直す。評価7の再選定を先に行い、その条件を使う6/8を再評価。共有実装を使った5/9の対象成果物も再生成・再採点する。直接入力側の再利用可否は、選定条件・prompt・状態系列の同一性をhashで判断する。

## High

### H1. 再開時のcheckpointが入力変更を検知せず、Strictでは古い応答に新しいprovenanceを付ける

- **対象:** [pattern_extractor.py](../../src/behavior_pattern_mining/llm/pattern_extractor.py) `main` / `reusable_mode_checkpoint_records`、[direct_log_extractor.py](../../src/behavior_pattern_mining/llm/direct_log_extractor.py) のreuse判定、[result_paths.py](../../src/behavior_pattern_mining/llm/result_paths.py) `ensure_model_artifact_directory`、[run_evaluation6_strict_ablation.py](../../scripts/run_evaluation6_strict_ablation.py) `_generate_method`。
- **問題・根拠:** 通常抽出はmodelやADLラベル存在の確認が中心で、入力ネットワーク・prompt・smoothing・temperature等の完全な一致を確認しない。Strictは保存bandのsuccess/schemaだけでreuseし、終了時に新しいprovenanceでmetadataを書き直す。
- **条件・再現:** 同じ出力先でpromptとnetworkを変更して2回呼ぶmock再現では、API呼出数は**1回**のまま、保存`prompt_sha256`は**new**になった。現在のpathがK/h/daysだけでは入力同一性を表現しない点も関連する。
- **影響:** 条件Aのpredictionを条件Bとして採点でき、設定比較・再現性の根拠が崩れる。metadataが詳しくても正しい実行履歴を保証しない。現在の保存結果全てがこの状態であるとは証明できない。
- **修正:** 入力・状態表・prompt・model ID・有効runtime設定・前処理・code versionのfingerprintを作り、再利用前に一致確認する。生成時provenanceを保存し、再開時刻と区別する。不一致は新出力先に分離する。
- **再実行:** 履歴hashで一致を証明できれば不要。変更前後の対応を証明できない成果物は再生成が必要。metadataの書換えだけで過去の実行条件を復元してはいけない。

### H2. Strictが正当な空予測を失敗にし、不正な予測recordを採点前に除外する

- **対象:** [evaluation6_strict_ablation_prompt.md](../../prompts/evaluation6_strict_ablation_prompt.md)、[client.py](../../src/behavior_pattern_mining/llm/client.py) `_normalize_pattern_records` / `parse_pattern_records`、[strict_ablation.py](../../src/behavior_pattern_mining/evaluation/strict_ablation.py) `normalize_strict_record` / `postprocess_strict_records`、Strict runner `_generate_method` / `_valid_completed_band`、Strict scorer `main`。
- **問題・根拠:** promptでは`[]`を許容するが、runnerはcanonical recordが0件ならfailure。系列なしrecordは共通parserで、不明ADL・根拠欠落・長さ不適合等はStrict正規化で落とす。片方でもfailedならpaired complete集合からrunを外す。
- **条件・再現:** 3 raw recordsがparserで2、Strictで1になる。`[]`はJSONとして正常でもrun metadataは**failed**。再開を繰り返すと、非空出力が出るまで同じrunを再試行できる。
- **影響:** 正当な「何も出せない」とAPI障害を混同し、低品質予測を除外する方向の選択バイアスが起き得る。unknownラベルを0点扱いするFullとの比較にも差が出る。調査したSol/Fable Strictの最終metadataでは、parsed→normalized件数減少bandとfailed attemptはいずれも0であり、この選択が既存の当該数値を上げたとは断定しない。共通parserより前の除外はその件数だけでは判定できない。
- **修正:** 正常な空予測はcompleteとして保存する。不正record数と理由を保存し、採点・分母への扱いを事前定義する。transport障害、JSON失敗、schema違反、正当な空を分離する。retry回数を事前固定する。
- **再実行:** raw応答と全attemptが揃うなら再正規化・再採点で対応できる場合がある。成功まで選別した履歴や失われた応答がある場合は独立runを取り直す。

### H3. 深夜のBed_to_ToiletにもWake-up正解を与え、LLM promptの指示と矛盾する

- **2026-10-05追記:** [限定修正・再評価](wake_up_gt_reassessment_2026-10-05.md)でraw labelからの無条件付与を解消した。既存30分ルールは変更せず、実データのBed_to_Toilet157区間は全て文脈Wake-upとなるため数値・条件順位は不変。夜間覚醒と朝の起床の区別、promptとの意味差は残る。以下は修正前監査の記録。
- **対象:** [adl.py](../../src/behavior_pattern_mining/evaluation/adl.py) `ADL_CATEGORY_MAP` / `ADL_CATEGORY_SET_MAP` / `adl_category_set_for_label` / `apply_wake_up_rule`、[pattern_extraction_prompt.md](../../prompts/pattern_extraction_prompt.md) とdirect側prompt。
- **問題・根拠:** Bed_to_ToiletをWake-upとToiletingに無条件対応させる一方、promptは深夜の一時的なトイレをWake-up扱いしないよう指示する。Bathroom/Personal_HygieneやBathingにも関連する対応がある。後段のWake-up ruleは無条件付与を取り除かない。
- **条件・実例:** sleep contextなしの変換でも`['Wake-up','Toileting']`。Aruba GT中のBed_to_ToiletはMidnight132件、Night4件、Morning21件だった。これは影響候補区間数であり、全てが採点対象patternに重なるという意味ではない。
- **影響:** promptに従った予測が不一致となり、時間帯別やモデル別のF1が研究意図と異なる。既知の評価4問題にとどまらず、同じGT変換を使う集合評価にも関係する。
- **修正:** Wake-upの研究上の定義を確定し、時間・先行睡眠との関係をGT/prompt/説明で統一する。便宜的にモデルの出力へ正解を合わせない。
- **再実行:** GT定義だけを修正するなら保存predictionの再採点。評価7の選定が変われば下流条件も見直す。promptを変更する場合はLLM再生成が必要。

### H4. 評価9のモデル比較表がseed内平均を省き、LLM runを独立サンプルとしてSDを計算する

- **対象:** [freeze_and_audit_model_comparison.py](../../scripts/freeze_and_audit_model_comparison.py) `aggregate_eval9`（277行〜）、対照としてHestia [evaluation.py](../../Hestia/src/smart_home_sim/experiments/evaluation.py) `aggregate` と [duration.py](../../Hestia/src/smart_home_sim/experiments/duration.py) `aggregate_duration`。
- **問題・根拠:** nativeはseed内run平均→seed間平均/SD。比較scriptはcomplete行をseed×runのまま`mean_sd`へ渡し、incomplete seedのcomplete runも残せる。
- **実成果物:** Fable `full_4d35fa98_e4a41f40`、`branched_base` のF1 SDは、[モデル比較表](../../results/model_comparison/gpt-5.6-sol_vs_claude-fable-5/tables/table_model_comparison_eval9.csv) では**0.02859866565619857（9行）**、[native summary](../../results/claude-fable-5/9_hestia/full_4d35fa98_e4a41f40/evaluation9_summary.csv) では**0.019063182945135607（3 seed）**。
- **条件・影響:** 複数seed・複数runで発生。全seedが同じrun数ならmeanは一致し得るがSDは異なる。欠損が偏るとmeanの重みも変わる。「住宅/seed間のばらつき」と「LLM再試行のばらつき」を混同し、不確実性の説明を誤る。
- **修正:** nativeのcomplete seed規則と階層を再利用し、`n_seeds`と`n_llm_runs`を別列にする。汎用summarizerは既にnative階層を扱うので、旧比較表をそのまま正本にしない。
- **再実行:** **表の再集計のみでよい。** この問題自体のためにLLMを呼び直す必要はない。

### H5. 評価6・7の時間帯／ADL別表とoverallでrunの重みが違う

- **対象:** 評価6script `summarize_runs` と `main` の863行付近、評価7script `condition_label_rows` / `condition_time_band_rows`。共有`aggregate_by_time_band` / `aggregate_by_label`。
- **問題・根拠:** overallは各runのmetricを等重みで平均するが、時間帯・ラベル表はrunをまたぐpattern detailsを一つにまとめて平均する。patternを多く出したrunほど重い。
- **実成果物:** Sol Fullのdirect/Midnightは保存F1 **0.700**、runごとのF1を等重みで平均すると**0.750**。run別の評価可能pattern数は**1,2,2,2,3**。Sol proposal/Morningも保存約0.377778に対してrun平均0.400。Fable proposal/Morningは約0.581159と0.567667。
- **条件・影響:** runごとのpattern数またはGTがある件数が違う場合に発生する。pooling自体は定義できるが、同じ「5 run平均」の表として扱うのは不正確。ラベル別のpattern集合も重複し得るため、ラベル表の平均はoverallを復元しない。
- **修正:** 掲載する推定対象を決める。run平均表ならrun→time-band/label→平均・標本SD・nの順に計算する。pooled値を残す場合は明示的に別指標として表示する。汎用summarizerの`pooled_patterns`区分をrun SDに読み替えない。
- **再実行:** **保存detailsからの再集計のみ。** 新規APIは不要。

### H6. 評価4の既定経路は同じ期間のGTから対応を学び、その期間で評価する

- **対象:** [evaluate_adl_labels.py](../../scripts/evaluate_adl_labels.py) `main`（281行付近）、[adl.py](../../src/behavior_pattern_mining/evaluation/adl.py) `assign_patterns_to_adl`。
- **問題・根拠:** `--split-date` / `--train-ratio`を与えない場合、mapping用GTとevaluation用GTが同じ全期間になる。pattern→ADLの割当てはこのmapping GTから作る。
- **条件:** 分割なしの旧評価4を「未知期間でのADL検出性能」として解釈した場合。現行正式6/7にこの経路をそのまま適用しているわけではない。
- **影響:** 教師情報から作った対応を同じデータで採点するため、汎化性能としては楽観的になる。全期間の事後的対応分析なら、その目的を明示する必要がある。
- **修正:** 状態表・抽出・mapping・閾値選択をtrain側で固定し、時系列holdoutだけで評価する。CLIは評価目的とsplitを明示させる。
- **再実行:** train-only抽出が既にあるならmappingと採点のやり直し。抽出自体にtestが含まれる場合は前処理・抽出からやり直す。

### H7. intervalの欠損・長い日跨ぎ・不足期間を検証せず、連続系列や有効なtestとして扱える

- **対象:** [adl.py](../../src/behavior_pattern_mining/evaluation/adl.py) `load_state_series_csv` / `find_exact_occurrences` / `find_skip_other_occurrences`、[adl_interpretation_set.py](../../src/behavior_pattern_mining/evaluation/adl_interpretation_set.py) `occurrence_is_within_time_band`、[period_splits.py](../../src/behavior_pattern_mining/evaluation/period_splits.py) `resolve_split` / `scoring_period`。
- **問題・根拠:** loaderが不正行を飛ばしてもgap/overlapを検証しない。系列照合は隣接行のIDが合えば時刻gapをまたげる。時間帯内判定はstart/endの時刻帯だけを見て日付を検証しない。splitのcoverageは入力ごとに十分かを検査せず、test start>endも残る。
- **再現条件:** 2時間のgapを挟むA,Bが1出現として一致。07:00〜翌日08:00の**25時間**区間がMorning内と判定。1日だけの入力にDay155以降testを指定すると、`2026-06-04`開始、`2026-01-01 09:01`終了という逆転したtestを返す。
- **影響:** 本来存在しないパターン出現、誤ったGT集合、無効期間の0/nullが得られる。欠損したセンサ/GTだけを一方の広い期間で隠す危険がある。
- **実結果の限定:** 調査した選定条件のfull state CSVは514,875 intervalで、gap/overlapとも0。日付を含む厳密な確認でも、実際に不正な日跨ぎを同一帯として受理した件数は0だった。ちょうど翌日00:00終了のNight区間は半開区間として正常であり、問題件数に含めない。
- **修正:** 時系列順・正の長さ・gap/overlap・状態とGTの個別coverageを検証し、不足を明示する。日・帯境界で切り、gap越しのmatchingを禁止する。空または逆転splitはエラーにする。
- **再実行:** 影響する入力だけ再照合・再採点する。確認した完全連続のCSVを、この指摘だけで全て再実験する必要はない。

### H8. 旧「5 run」batchはrun1 checkpointを再利用し、独立反復にならない可能性がある

- **対象:** [pipelines/llm_eval_batch.py](../../src/behavior_pattern_mining/pipelines/llm_eval_batch.py) `main`、[pattern_extractor.py](../../src/behavior_pattern_mining/llm/pattern_extractor.py) `main` / `output_path_for_run`。
- **問題・根拠:** batchは出力ファイル名をrunごとに変えるが、extractorへrun IDを渡さず呼ぶ。extractor側は通常`effective_run_ids=[1]`で同じrun1 checkpointを利用する。出力名の違いはAPI実行の違いを保証しない。
- **条件・影響:** 旧評価2等で既存checkpointを残してbatchを走らせる場合。5ファイルあっても同一生成物の再保存なら、n=5の独立反復・SDとして扱えない。現在の正式6/7で明示run IDsを使う経路とは区別する。
- **修正:** 外側run IDをextractorに渡し、run別checkpointと実リクエストIDを対応付ける。mock呼出回数とcheckpointの独立性をテストする。
- **再実行:** 該当旧成果物は応答hash・checkpoint時刻・request履歴を調べ、独立性を証明できなければ反復を取り直す。同一応答という理由だけで、正しく別APIを呼んだdeterministic runを重複と断定しない。

### H9. 一部baselineは存在だけで再利用され、train期間や前処理の変更を検知しない

- **対象:** [adl_correspondence.py](../../src/behavior_pattern_mining/evaluation/adl_correspondence.py) `ensure_baseline_pattern_files`、[evaluate_adl_correspondence.py](../../scripts/evaluate_adl_correspondence.py) `evaluate_run` / baseline準備。
- **問題・根拠:** Frequency/Rule出力はファイル存在時に再生成を省く。FP-Growth/transition側にはstate fileやtrain期間等を含むcache keyがあるが、同じ保証が全baselineにない。
- **条件・影響:** 同じ出力先でstate series、train split、閾値、入力期間等を変える場合。以前の全期間由来baselineが残ると、train-only proposalとの比較にtest情報が混入し得る。逆に古い少量データbaselineを使うとproposalを有利にする可能性もある。正式評価5の初回生成経路はtrain側入力であり、保存済み比較全てにリークがあると断定はしない。
- **修正:** 全手法共通のinput/split/algorithm/config fingerprintでcacheを検証し、各手法の有効条件を同じmanifestへ保存する。
- **再実行:** fingerprintを検証できないbaselineは再生成・再採点。baselineだけの問題ならLLM再生成は不要。

### H10. 「凍結snapshot」が元結果と同じinodeを持ち、上書きで一緒に変わる

- **対象:** [freeze_and_audit_model_comparison.py](../../scripts/freeze_and_audit_model_comparison.py) `hardlink_snapshot`（164行〜）。
- **問題・根拠:** `os.link`でsnapshotを作り、既存targetを更新しないままmanifestを再作成できる。通常の`write_text`等で元ファイルを上書きするとsnapshotも変わる。
- **実成果物:** manifest対象Sol4,030、Fable5,011の計**9,041ファイル**は元と同じinodeだった。現時点のmanifest hashとの不一致は**0**であり、既に破損したという指摘ではない。
- **条件・影響:** 凍結後のsource上書き・再集計。論文表の根拠を後から再現できなくなる。sourceの置換方法によっては旧snapshotが残るため、再凍結時の関係も一貫しない。
- **修正:** 別inodeのcopy/reflink、版付きの出力先、読み取り専用archive、外部保存checksumで保護し、再凍結を上書きと分離する。
- **再実行:** 実験の再実行は不要。現在hashが一致するうちに独立archiveを作り、検証する。今回は既存snapshotを変更していない。

## Medium

### M1. API利用量・時間は全attempt・全課金区分の台帳ではない

- **対象:** `pattern_extractor.py::extract_sequences_for_mode_file` / `save_failed_response`、`direct_log_extractor.py::main`、`client.py::extract_usage_from_response` / `extract_usage_from_bedrock_response`、評価6script `proposed_metrics_path_for_run` / `main`、[llm_usage.py](../../src/behavior_pattern_mining/evaluation/llm_usage.py)。
- **問題・根拠:** parse失敗のrawは残っても、そのattemptのusage/timeを成功分へ加算しない経路がある。transport retry、cache/reasoning等の細区分、stop reason/request ID、実際の請求額も共通schemaには十分残らない。directは一部のmetrics CSVを全run後に書くため、中断時に出力とmetricsがずれる。
- **実結果:** 調べたSolの選定14日・20 mode呼出は20件ともinput+outputとtotalが不一致。例はinput **2**、response **2834**、total **7714**。Fableの対応20件は一致。不一致から特定のcache/reasoning内訳を推測して補完してはいけない。さらに評価6がholdout/directを含む出力suffixから提案手法usageのpathを組み立て、実際の通常suffixと一致しない。Sol/Fableとも5 run分の提案usageをmissing扱いする例がある。
- **条件・影響:** retry、中断、usage項目が異なるprovider、holdoutのusage探索。成功呼出だけの時間をend-to-end実行時間、概算をactual costとして報告できない。モデル間費用効率の順位を変え得る。
- **修正:** attempt単位でproviderのraw usage・status・request ID・時間・設定を保存する。欠けた区分はunknownとし、価格表の版・適用日とestimated/actualを分離。usageは生成manifestから参照する。
- **再実行:** 保存checkpointや請求ログから回収・再集計。失われた過去の費用は新規API実行では復元できない。現在の利用量だけで実費を断定しない。

### M2. Fullの重複処理がproposalとdirectで異なり、baselineの旧前処理も同じではない

- **対象:** `pattern_extractor.py::merge_unique_patterns`、`direct_log_extractor.py::attach_time_period_to_records`、[baselines/frequency.py](../../src/behavior_pattern_mining/baselines/frequency.py) `main`、`states/state_mapping.py::clip_period`、旧評価3。
- **問題・根拠:** proposalは同じsequence×bandを先勝ちで一意化し、directは同じrecordを残す。2件の同一recordを渡すとproposal1/direct2。旧frequencyはevent-driven系列で、固定1秒・平滑化を使うネットワーク側と違う。期間の始点も最初のevent時刻対暦日境界でずれ得る。旧評価3のK/h固定pathも共通条件を保証しない。
- **条件・影響:** 重複応答、旧baseline/CLI、手動の状態表指定。同じパターンの重みや候補の母集団が違う。調査した現行選定Sol/Fableのdirectには同一帯・同一系列の重複を確認しなかった。正式Strictには共通dedupがある。
- **修正:** Fullはpipeline差として明示し、同条件ablationの主張はStrictで検証する。baseline比較では同じstate series・期間を入力し、手法固有の差だけを残す。
- **再実行:** 重複は保存predictionから再集計可能。前処理・期間が違った比較はbaseline再生成、LLM入力まで変わる場合はLLM再生成も必要。

### M3. 「FP-Growth」は一般的なitemset探索と異なる候補生成で、時間帯境界の扱いにも差がある

- **対象:** [adl_correspondence.py](../../src/behavior_pattern_mining/evaluation/adl_correspondence.py) `build_fp_growth_baseline_patterns`。
- **問題・根拠:** 連続n-gramを候補itemとして数える処理であり、一般的なFP-treeによる任意itemset探索をそのまま実装したものではない。候補系列を開始時の時間帯へ割り当てるため、終端が別時間帯に入る候補も生成できる。
- **条件・影響:** 手法名だけで標準FP-Growthとの比較と説明した場合、または時間帯内に完全包含されるproposal候補と比較する場合。filtered版やRule-L/M/S等も候補・制約の異なる手法として明記する必要がある。
- **修正:** 候補、transaction、support、系列順序、時間帯条件を数式と例で明記する。標準アルゴリズムへ置換するか境界を統一するかは、研究変更として決める。
- **再実行:** 名称・説明の訂正だけなら不要。候補定義を変えるならbaseline再生成・再採点が必要。

### M4. 旧condition指標の実行不整合と、confidence・包含一致の計算に限定的な欠陥がある

- **対象:** [condition_metrics.py](../../src/behavior_pattern_mining/evaluation/condition_metrics.py) `build_labeled_state_sequence_from_csv` / `compute_all_sequence_stats_by_time_window`、[metrics.py](../../src/behavior_pattern_mining/evaluation/metrics.py) `compute_metrics`。
- **問題・根拠:** 前者は現在必須のHamming引数を渡さず`map_vectors_to_states`を呼び、該当経路でTypeErrorとなる。confidenceのprefix数は長い系列に延びる候補からしか数えず、window終端のprefix-onlyを分母から落とす。包含一致オプションはgreedy割当てが入力順依存。
- **再現条件:** window1がA,B、window2がAならP(B|A)を0.5とする定義に対して実装は**1.0**。baseline `[A,B], [A,B,C]`、prediction `[A,B], [A,B,X]`、包含方向を両方許可すると、baselineの順序でF1が**0.5と1.0**になる。
- **影響:** 旧閾値評価の採択や一致F1が変わる。包含フラグの現在既定は両方falseであり、正式6〜9にこのF1を適用しているわけではない。threshold gridもYAMLとの設定伝播を再点検する必要がある。
- **修正:** 呼出契約を揃える。confidenceの分母となる試行単位を定義し、prefix-onlyも数える。包含一致には定義に合う最大matching等を使い、順序不変性を保証する。
- **再実行:** 該当旧評価を使用する場合、保存系列から再計算。LLM再生成は通常不要。

### M5. ingestionの安定順序・時刻形式・状態vector形状の検証が不十分

- **対象:** visualizer `_load_event_log_format`、`states/state_mapping.py::load_event_log`、`adl.py::_load_mapped_binary_events`、directの状態写像。
- **問題・根拠:** timestampだけのpandas既定sortは同時刻行の安定性を保証せず、正式照合側のtimestamp+元行番号順と違い得る。mixedな小数秒形式を既定`to_datetime(errors='coerce')`で読む旧経路では、失敗行が黙って落ちる。vector長やsensor列の一致を十分に検査しないHamming写像もある。
- **確認:** 小さな同時刻fixtureではunstable/stable sortの最後の元行が異なる。実Arubaの1,602,821行では旧の既定日時変換で**2行がNaT**、mixed形式を明示した解析では0行だった。2行で研究数値がどれだけ変わるかは未算定。
- **条件・影響:** 同時刻・同センサの競合イベント、混在時刻形式、別期間/別センサ集合の状態表。状態系列や候補の順序が変わる。timezone-awareカスタム入力にはnaive境界との不整合もあり、現行Arubaのnaive時刻やHestiaの固定timezoneからDST対応を一般化できない。
- **修正:** 元行順を含む安定sort、時刻形式の明示、parse失敗件数のエラー/警告、sensor名での列整列と次元検査を共通化する。timezoneの契約を明記する。
- **再実行:** 入力差分が出る対象のみ前処理から再評価。rawデータ自体は書き換えず、変換規則の版を保存する。

### M6. 実効設定と文書上の設定を取り違えやすい

- **対象:** [experiment_config.py](../../experiment_config.py)、[configs/default.yaml](../../configs/default.yaml)、[docs/architecture/](../architecture/)、評価文書、Hestiaの旧memory。
- **問題・根拠:** YAMLにはdays=null時のratio fallbackがあるが、読み込みで`int(dataset.days)`とするためnullでは動かない。sampling intervalを変えても、smoothingをrow数として使う部分・固定1秒の終端やnetwork-equivalent処理が残る。現在の1秒既定では直ちに不一致を示さないが、「samplingだけ変更可能」とは言えない。
- **文書との不一致:** 旧Gemini中心の説明、旧30日・二段階の評価7、評価6の従来のdefault path/K/h説明を正式holdoutへ適用できない。現在の正式holdoutはmanifestまたはK/hの明示が必要な経路がある。Hestiaを独立Git repoとする旧memoryも古く、現在は親repoに追跡される。[paper_parameters.md](paper_parameters.md)の旧条件は歴史的条件として読む。
- **影響:** CLIを変えたつもりでも、異なる意味のwindowや古い条件で再実験し得る。run/seed、input_days/matching_days、候補長と採点長を別に記録すべき。
- **修正:** 有効設定を一か所で検証・保存し、未対応設定は明示的に拒否する。現在値と旧互換例を文書で分ける。
- **再実行:** 文書訂正だけなら不要。非既定sampling等を実行済みなら実効値を調べ、意図と違えば再実験する。

### M7. 評価10のモデル比較overviewが別の再出現指標をFRR列へ入れる

- **対象:** [freeze_and_audit_model_comparison.py](../../scripts/freeze_and_audit_model_comparison.py) `main` のoverview生成、[results_guide.md](results_guide.md)。
- **問題・根拠:** `FRR_mean`へ`mean_test_day_recurrence_mean`を入れている。primaryとして説明される`test_supported_pattern_fraction_mean`とは異なる。既存の結果ガイドもこの区別を注意している。
- **条件・影響:** overview列名だけを論文へ転記する場合、「testのどこかに出現したpattern比率」と「test各日の再出現」を取り違える。
- **修正:** 指標の正式名称と元の列名を一致させ、併記するなら別列にする。
- **再実行:** 表の再生成だけでよい。

## Low

### L1. 時間帯・interval・集計方針が複数箇所にあり、テストも研究上の不変条件を十分共有していない

- **対象:** visualizer、`adl.py`、`adl_correspondence.py`、`adl_interpretation_set.py`、Hestia metrics、評価10、各評価scriptの集計関数。
- **根拠・条件:** 同じ「時間帯内」「run平均」を異なる実装で扱い、C1/H5/H7のような差が発生している。既存の期待値が実装の終端1秒等に追従していても、時間保存則を保証しない。
- **影響:** 将来の修正が一経路にしか届かず、評価間で意味がずれる。これは大規模な共通化を先にすべきという提案ではない。
- **修正:** まず科学的な契約とoracle fixtureを定義し、同じ契約が必要な部分だけを小さく共有する。研究意図が違う指標まで統合しない。
- **再実行:** 純粋な構造変更で出力一致を確認できれば不要。数値が変わる場合は対応する上位指摘に従う。

### L2. 長期間を密な1秒DataFrameへ展開する経路は資源効率が悪い

- **対象:** visualizerのstate vector生成・平滑化、系列照合ループ。
- **根拠・条件:** 220日×86,400秒×34列は約6.46億要素で、int64値だけで約5.17GB、indexやコピーは別に必要。パターンごとに多数intervalを走査する照合も重い。正式14日生成と境界イベントベースのnetwork-equivalent helperには軽量化の利点がある。
- **影響:** 長期間や条件探索でメモリ不足・中断が起こり、欠落runを増やす。速度だけを理由に計算意味を変えない。
- **修正:** interval/boundary表現、データ型、再利用可能なindex等を検討し、同じoracleで結果一致を確認する。
- **再実行:** 数値同一の最適化だけなら不要。

## 5. LLM・再現性について確認できた点と限界

| 項目 | 確認結果 |
|---|---|
| model ID | `resolve_llm_runtime_config`からbackendへ渡す経路を確認。model名だけで暗黙に別モデルを選ぶ処理は確認しなかった。実サービス側のrevisionは保存済みmetadataだけでは完全固定できない。 |
| prompt role | 共通clientはGeminiへuser content、Bedrockへuser messagesを渡す。暗黙の独立system promptを揃えた比較ではない。Full proposal/directのprompt差は意図されたpipeline差だが、providerが違うだけで同じ内容になるかは保存したprompt hashで確認すべき。 |
| temperature | 指定値と有効値は別。GPT-5.6 Sol/Fableではサポート判定により有効temperatureがNoneとなり、API引数を省略する。Geminiのtemperature=0.2と同じ制御とは言えない。 |
| max tokens | Bedrock既定8192。Gemini側には同じmax output設定が明示されない。出力上限到達・stop reasonを含む記録が不足し、単純な「同条件生成」とは書けない。 |
| timeout / retry | Bedrockはread/connect 600/60秒、SDK標準retry設定に加えてFable routing error用の再試行がある。Geminiの明示timeoutは見つからなかった。proposalのparse retryはエラー情報を加えたprompt、directは異なるretry経路であり、Fullで全く同じ再試行条件ではない。 |
| failure | transport failureを常にOtherへ変換する設計ではなく、例外・failed statusで停止/除外する経路が多い。ただしStrictの空予測と失敗の混同、欠落runの分母、usage欠落は上記の通り。 |
| run / seed | ArubaのrunはLLM反復のindexでありseed指定ではない。Hestiaはplanのseedをlocal RandomManager等へ渡し、住宅/行動生成の乱数を管理する。データ生成のseedとLLM変動を分ける設計は妥当。 |
| 列挙・順序 | modeファイルやHestiaの一部entity列挙にはsortがある。全体が無作為なset順というわけではない。一方、同時刻イベントや代表状態tieは順序依存を点検する必要がある（M5）。 |
| HestiaのGT | observable eventを4フィールドで出し、活動境界等をLLM入力へ混ぜない経路を確認。部屋・機器の意味は入力情報だが、活動GTの直接混入とは区別する。 |
| 合成データの限界 | 正式noise-free計画は観測ノイズなしの診断実験。実住宅、住人、sensor欠落を含む一般化性能の証明にはならない。 |

同じseedでHestia生成を再現できることと、同じseedでLLM出力を再現できることは別である。LLMの保存済みraw response、入力、設定、コードhashを含む再採点可能性を、再呼出しの完全同一性より先に保証する。

## 6. テスト結果と不足するテスト

| 実施した確認 | 結果 |
|---|---|
| `.venv/bin/python -m unittest discover -s tests` | **321 tests成功**（12.437秒） |
| Hestia内で `.venv/bin/python -m pytest -q` | **127 tests成功**（6.57秒） |
| 追跡Python全171ファイルのAST parse | 全て成功 |
| `.venv/bin/python summarize_results.py --format json --output /tmp/research-audit-summary-20261004` | 3,694 records / 789 groups。warningを保持し、JSON生成成功 |
| 最小fixtureによる監査probe | C1/H1/H2/H7/M2/M4等の問題を再現。実APIはmock、書込みは一時ディレクトリのみ |
| `results/`全22,794ファイルの作業前後SHA256比較 | **変更0、欠損0** |
| snapshot manifest対象9,041ファイルのhash照合・inode確認 | hash不一致0。全9,041が元と同じinode |

環境はPython 3.12.2、pandas 3.0.0、numpy 2.4.2。321+127=**448 testsが成功しても、研究定義と一致することの証明ではない**。今回のprobeは既存テストが検出しなかった反例である。

既存テストには集合metric、holdout境界、network-equivalent前処理、CLI/manifest伝播、parser、usage、評価8のID対応、Hestia gold/seed集計、評価10等が含まれる。不足の優先順位は次の通り。

| 優先度 | 追加すべきfixture・不変条件 | 防ぐ問題 |
|---|---|---|
| 最優先 | 2日以上・帯境界直前から持続する状態・変化のない日・最終interval。全node duration合計が帯の観測時間に一致し、除外時間越しのedgeが0 | C1 |
| 最優先 | 同じ出力先でnetwork/prompt/smoothing/runtimeを1個ずつ変え、reuseを拒否し旧provenanceを保持 | H1 |
| 最優先 | 正常`[]`、一部不正record、全不正record、transport失敗、parse失敗を分け、planned run・paired run・分母を検証 | H2 |
| 高 | 3seed×不均一run、1seed欠落、1seedのみ、null metric。nativeと比較表のmean/SD/nが一致 | H4 |
| 高 | runごとのpattern数を1,2,…と変え、overallとband/labelのrun等重み集計を比較 | H5 |
| 高 | 深夜のBed_to_Toilet、朝の睡眠後覚醒、Bathing、複数ADL、GTなし・予測なし・未写像Otherを分離 | H3・metricの構成概念 |
| 高 | interval gap/overlap/逆順、24時間超、00:00で終わる正常Night、必要日数不足、GTだけ不足、sensorだけ不足 | H7 |
| 高 | 旧batchの5 runが別checkpointを使い、mock APIが必要回数呼ばれる | H8 |
| 高 | baselineの入力期間・state table・閾値変更でcacheが無効化される。heldout GT変更でtrain artifactが変わらない | H6/H9 |
| 中 | 同時刻・同センサ競合、mixed小数秒、sensor列並替え/追加/欠落、timezone-aware境界、sampling変更拒否/伝播 | M5/M6 |
| 中 | 全attempt usage/timeの保存、途中失敗後再開、token項目不一致、価格表版とactual/estimatedの分離 | M1 |
| 中 | prefix-only window、包含matchingの並替え不変性、FP候補の帯境界 | M3/M4 |
| 中 | snapshot作成後に一時sourceを上書きしてもsnapshot不変。再凍結の版管理 | H10 |

これらは修正時に期待する科学的契約を決めて追加する。現行の問題挙動を「仕様」として期待値に固定しない。

## 7. 再実験が必要になる可能性のある問題

| ID | 既存結果への確度 | 必要な作業 | LLM再呼出し |
|---|---|---|---|
| C1 | 選定Aruba networkで確定。共有生成器を使う他結果も対象確認が必要 | 日・帯境界を修正→network再生成→評価7再選定→6/8と該当5/9の再評価 | **対象proposal等は必要**。直接系列側は条件・入力同一性を確認して判断 |
| H1 | バグはmock再現済み。過去の入力変更履歴への影響は未確定 | 入力とcheckpointの対応を検証。証明不能分を新出力先で生成 | 証明不能分は必要 |
| H2 | 再現済み。調査したStrict最終metadataに件数減少/failed attemptなし | raw全attemptから除外と選別を検査し、事前規則で再採点 | 応答紛失・成功選別があれば必要 |
| H3 | 実GTとpromptの定義不一致 | 正解定義を確定→6/7等再採点→選定変化を確認 | promptまたは選定条件が変わる場合 |
| H4 | 現行比較表でSD差を確認 | seed階層で比較表再集計 | 不要 |
| H5 | 現行時間帯表で平均差を確認 | pattern→run→summaryの集計を統一 | 不要 |
| H6 | 旧CLIの既定経路で確定 | train-only抽出・mapping・test評価 | 全期間抽出を使っていた場合 |
| H7 | fixtureで再現、調査した選定state CSVは連続 | 影響入力のみ再照合・採点／不足データを補って再生成 | LLM入力も変わる場合のみ |
| H8 | 旧batchのrun伝播不備を確認 | 独立API実行を確認し、足りない反復を取り直す | 独立性を証明できなければ必要 |
| H9/M2/M3 | cache・旧経路・候補定義に依存 | baselineを同条件で再生成・採点 | 通常不要。LLM側入力も変える場合は必要 |
| M4 | 旧指標のfixtureで再現 | 該当する閾値・一致表を再計算 | 不要 |
| M5/M6 | 一部実parse差、その他条件付き | 前処理と実効設定の差分検証 | LLM入力が変わる場合 |
| M1/M7/H10 | 記録・表示・保存の問題 | usage回収、表修正、独立archive | 不要。過去の実費は再実験では復元不可 |

まずC1を直す計画を立て、H1/H2と必要なGT方針を同時に確定してから再生成するのが合理的である。集計だけの修正は別作業として実施できる。本監査では修正・再実験を実行していない。

## 8. 論文投稿前チェックリスト

- [ ] C1の時間保存則・帯境界・日跨ぎテストを通し、影響するネットワークと抽出結果を再生成した。
- [ ] 掲載する各表のevaluation ID、dataset、model/provider ID、code commit、prompt/input hash、K/h、smoothing、sequence length、input/matching days、分割の半開区間を一つのmanifestに固定した。
- [ ] 評価7はvalidationで選び、testの結果を見て条件やGTの閾値を選び直していない。探索後の追加変更がある場合はその経緯と新たな検証を説明する。
- [ ] Wake-upを含むGTのADL対応をpromptと整合させ、複数ADL・未注釈・Otherを区別した。
- [ ] 各F1の単位（区間検出、パターン解釈、系列集合、時間ラベル）とmicro/macro/samplesの関係を明記した。
- [ ] 評価6のRecallを生活全体のADL検出Recallと表現していない。抽出されない活動、GTなし、no-matchの件数・分母を併記した。
- [ ] meanとSDは同じ単位で計算した。LLM runとHestia seedを別の階層として示し、nと欠落/invalid件数、SDの定義を記した。
- [ ] 空予測・不正応答・API failure・retry・missing runの規則を事前固定し、成功だけの選別を行っていない。paired比較は共通の対象集合を用いた。
- [ ] FullとStrictの結論を分け、baselineの期間・state series・候補条件・後処理を比較条件表に明記した。
- [ ] Sol選定条件をFableへ使った事実を明記し、各モデル最適化済みとは書いていない。
- [ ] 各runの入力とraw応答が一致することをcheckpoint hashで確認し、旧run1複製の可能性を排除した。
- [ ] token合計の不一致・失敗attempt・課金区分の欠損を開示し、概算費用を実請求額と呼んでいない。API時間と全工程時間を分けた。
- [ ] Hestiaをnoise-freeの合成診断として位置付け、実住宅への一般化を単独で結論していない。評価10の再出現をADL精度と呼んでいない。
- [ ] 自然言語の根拠や有用性を主張する場合、準備済みの人手評価62サンプルの採点・評価者一致・選定規則を完了した。今回その採点はしていない。
- [ ] 比較overviewを元run/seed明細まで遡って照合し、H4/H5/M7を反映した。丸めは表示時だけにした。
- [ ] 独立した読取専用archiveとchecksumを作り、論文の表・図・元応答・設定の対応を保存した。
- [ ] 修正後のfocused test、全体regression、実resultsのread-only集計、差分の説明を記録した。

## 9. 再現資料と変更範囲

最小再現の観測値は [audit_2026-10-04/evidence.json](audit_2026-10-04/evidence.json)、実行したprobeのソースは [audit_2026-10-04/reproduction.md](audit_2026-10-04/reproduction.md) に保存した。APIはmockし、fixtureは一時ディレクトリを使う。probeは不具合修正済みを検査するテストではなく、監査時点の挙動を示す資料である。

追加: 本監査報告と上記2資料。変更: [研究結果の入口](README.md)、監査の再開用memory。実験実装、既存テスト、既存results、datasetは変更していない。

未確認として残るものは、全過去runの実API request履歴・課金明細、欠けたattemptのusage、外部サービスrevision、完全な旧prompt/input hash、修正後の実験結果である。推測で補完しない。上記の修正案は次の研究変更の候補であり、この監査で無断採用した新仕様ではない。

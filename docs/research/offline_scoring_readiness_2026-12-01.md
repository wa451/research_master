# 保存済み成果物の採点可否 2026-12-01

対象はGPT-6.2 SolとClaude Opus 5.5の凍結release。結果は `results/offline_scoring_20261201_audited/` の完了記録付き出力を照合した。既存の評価8・9 Sol・10は読み取りで確認した。

| 評価 | Sol | Opus | 判定・残件 |
|---|---|---|---|
| 5 | release `ecb939dd6354…` に154日版5 run | 専用releaseの154日入力準備あり、統合0/5 run、保存済みAPI応答なし | 両モデルとも対象releaseに比較baseline 6ファイルが不足。Opusは評価5専用の5 run×4帯も不足。 |
| 6 Full | 14日提案5 run、LLM単独5 run | LLM単独5 run、同じモデル・選定条件の14日提案0/5 run | Solは観測終端の確認で停止。Opusは評価7のK=15/h=0の同モデル出力が必要。 |
| 6 Strict | 両手法5 runずつ | 両手法5 runずつ | 観測終端の確認で両モデル停止。生成物の不足なし。 |
| 7 | 28条件×5 run再採点完了。K=15、h=0 | 入力・計画あり、完了記録なし、統合0/140 run | Opusの参考評価に28条件×5 run×4帯が不足。正式下流条件はSolの既存manifest。 |
| 8 | 154日版5 run採点済み | 154日版5 run採点済み | 三分位・固定帯の出力SHA-256を照合。 |
| 9 | 360/360 runのLLM単体採点済み | 143/360 run、失敗1、pending 4、未着手212 | 共通の保存済みfrequencyは0/72条件。Opusは全runが完了するまで保留。 |
| 10 | LLM 5 run、frequency 1 run採点済み | LLM 5 run、frequency 1 run採点済み | 両モデルのsnapshotハッシュと期間が一致。 |

評価5の現行参照先は `results/<model>/<protocol>/<release>/evaluation5_154days_baselines/`。必要なのは `frequency.json`、`rule-light.json`、`rule-medium.json`、`rule-strong.json`、`cache/evaluation5_fp_growth_<key>.csv`、`cache/evaluation5_fp_growth_filtered_<key>.csv`。キャッシュキーは状態系列の解決済みパス、サイズ・更新時刻、学習区間、FP-Growth設定に結び付く。旧Gemini・GPT-5.6 Sol・Fableのキャッシュは対象releaseと一致せず、Opus評価8の生成物も評価5専用契約と一致しない。調査範囲で、参照先を変えれば使用できる同一releaseの一式は見つからなかった。low-informationは診断専用。

## 評価6の観測と正解

| 項目 | 照合結果 |
|---|---|
| Aruba元ログの記録範囲 | 2010-11-04 00:03:50.209589 ～ 2011-06-11 23:58:10.004834 |
| 状態系列が表す日単位の範囲 | 2010-11-04 00:00 ～ 2011-06-12 00:00（終端を含まない） |
| 固定テスト期間（Day 155–220） | 2011-04-07 00:00 ～ 2011-06-12 00:00（終端を含まない） |
| 最終正解ADL終了 | 2011-06-11 23:58:10.004834 |
| 末尾の差 | 109.995166秒。状態系列は翌日0時までsample-and-holdで延長される。この範囲を観測した独立の終了記録は確認できない。 |

[CASAS提供元](https://casas.wsu.edu/datasets/)のArubaは活動注釈付きセンサーイベントログ。活動区間の境界はラベルの範囲を表し、記録内にラベルのない時間があり得る。末尾の無発報が観測中だったか、収録が終了したかは最終レコードから区別できない。保存済みCLIとWebの事前確認では元ログの記録境界を検証し、採点CLIは区間内の正解ラベルとの重なりを確認する。日付境界は維持する。

Fullは現行の正式経路では両手法の全5 runを要求する。run単位は平均と標準偏差、ラベル別・時間帯別は詳細行をpoolして集計する。旧互換経路の手法別欠損除外では異なるrun集合を比較するため、欠損を伴う正式比較の分母は [KI-09](known_issues.md#ki-09) のまま。今回の成立条件である全5 runでは欠損除外による差は生じない。列・指標・欠損処理は維持し、Fullの結果の位置付けは既存の参考扱いを維持する。

## 評価7・8・9・10の証跡

- 評価7は既存正式結果と再採点を比較。解決先が同じ入力パスを正規化すると、条件集計28行、run集計140行、詳細3,253行が一致した。再採点2回の当該CSVはバイト一致。選定指標は従来の `mean_multilabel_f1`、9カテゴリ・exact・Day 15–154。正式manifestは元のrelease内に保持。
- 評価8は手法×run内で出現回数を順序付けし、同数を安定ID順で割り当てる。三分位の閾値はモデル共通ではない。実際の境界は `evaluation8_by_frequency_band_by_run.csv` の帯別 `min_occurrences/max_occurrences` で確認する。run平均の対象数とP/R/F1、標本標準偏差は `evaluation8_by_frequency_band.csv` に保存。具体例としてrun 1の低・中・高の回数範囲はSolで0–89、90–199、306–3,859、Opusで5–245、306–1,457、1,666–22,023。観測されたmin/maxの間の値にパターンが存在するとは限らない。
- 評価9 Opusの凍結release `540a66ea7547…` は3日89完了・1失敗、7日54完了・4 pending・32未着手、14日・28日は各90未着手。要求単位では1,440件中581成功・1失敗・4 pending・854未着手。frequencyの比較には各`inputs/windows/train_*/runs/<condition>/<seed>/predictions/` に `frequency.json` と `frequency_completion.json` が必要。準備入力と出力のSHA-256を確認するため、72組（144ファイル）の保存済み一式が要る。
- 評価10の観測は2026-08-19～09-02、学習は08-19～08-28、テストは08-28～09-02。各日付範囲は終端を含まない。正本snapshotのevents/manifestのSHA-256が両モデルで一致。run別の分子は `supported_pattern_count`、分母は `pattern_count`。集計値はrunごとの率を等重みで平均する。内訳（分子/分母）はSolが1/4、2/6、1/4、1/5、1/4、Opusが1/6、1/7、0/6、2/6、2/7、frequencyが49/75。 `evaluation10_summary_by_run.csv` と `evaluation10_summary.json` に保存済み。

旧Hestia統合テストは、モックworkerが必須の `prepared.json` を入口へ渡していなかった。fixtureの引数を修正して通過を確認した。現在の正式な保存済み採点は生成workerを通らず、保存済み契約とrun完了記録を直接検証する。

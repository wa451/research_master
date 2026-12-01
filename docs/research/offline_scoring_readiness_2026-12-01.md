# 保存済み成果物の採点可否 2026-12-01

対象はGPT-6.2 SolとClaude Opus 5.5の凍結release。評価5・9の新しい比較結果は下記、評価6は `results/offline_scoring_20261201_eval6_observed/` に保存した。その他の照合済み出力は `results/offline_scoring_20261201_audited/` にあり、既存の評価8・10は読み取りで確認した。

| 評価 | Sol | Opus | 判定・残件 |
|---|---|---|---|
| 5 | 提案5 run、全baseline 7種を正式採点 | 評価8の生成済み提案5 runと共用baseline 7種を正式採点 | 評価5専用の応答は0件。凍結済み計画との同等性を検証した評価8の20件で充足。 |
| 6 Full | 両手法5 runずつ正式・参考採点済み | LLM単独5 run、同じモデル・選定条件の14日提案0/5 run | OpusはK=15、h=0に対応する同モデルの14日提案出力が必要。 |
| 6 Strict | 両手法5 runずつ正式・参考採点済み | 両手法5 runずつ正式・参考採点済み | 正式・参考の平均F1は各手法で一致。 |
| 7 | 28条件×5 run再採点完了。K=15、h=0 | 入力・計画あり、完了記録なし、統合0/140 run | Opusの参考評価に28条件×5 run×4帯が不足。正式下流条件はSolの既存manifest。 |
| 8 | 154日版5 run採点済み | 154日版5 run採点済み | 三分位・固定帯の出力SHA-256を照合。 |
| 9 | LLM 360 runとfrequency 72条件の正式比較済み | LLM 143/360 run、共用frequency 72/72 | 581正常応答、形式失敗1、pending 4、未着手854要求。Opusは全run完了まで保留。 |
| 10 | LLM 5 run、frequency 1 run採点済み | LLM 5 run、frequency 1 run採点済み | 両モデルのsnapshotハッシュと期間が一致。 |

## 評価5・9の共用baselineと正式比較

評価5は `results/offline_baselines/evaluation5/aruba_154_15_0/baseline_manifest.json` にFrequency、Rule Light/Medium/Strong、FP-Growth/Filteredと、従来の正式採点で有効なTransition Probabilityを各1種保存した。Solと確認できたOpus専用準備の元ログ、センサー写像、代表状態表、状態系列、選定manifestの実ファイルSHA-256と、K=15、h=0、平滑化5秒、154日条件が一致した。抽出は2010-11-04 00:00:00以上2011-04-07 00:00:00未満の学習部分を使用する。LLM生成物はモデル別のまま、baselineの共有可否は採点CLIが条件と出力ハッシュで判定する。low-informationは診断専用。

Solの結果は `results/gpt-6.2-sol/downstream_gpt62_sol_v1/ecb939dd6354e17a55866c8b4271e9f0dbcd6c1f9dc6de8032659a0934da128a/evaluation5_154days_offline/`。比較可能pairが0のrunは断片化率の集計対象外。

| 評価5 手法 | 有用非冗長率 | 断片化率 | 文脈なし無用率 |
|---|---:|---:|---:|
| 提案（5 run） | 0.908931 | 0（有効1/5 run） | 0.091069 |
| Frequency | 0.320000 | 0.320000 | 0.240000 |
| Rule Light | 0.322581 | 0.387097 | 0.225806 |
| Rule Medium | 0.789474 | N/A | 0.105263 |
| Rule Strong | 0.789474 | N/A | 0.105263 |
| FP-Growth | 0.260000 | 0.260000 | 0.320000 |
| FP-Growth Filtered | 0.333333 | 0.222222 | 0.244444 |
| Transition Probability | 0.625000 | 0.125000 | 0.083333 |

評価9は両モデルが同じ凍結releaseの `inputs/` を読む。3/7/14/28日×6条件×3 seedの72条件について学習窓ごとにFrequencyを1回作り、 `results/offline_baselines/evaluation9/<release ID>/` に保存した。各完了記録はrelease、準備記録、予測のSHA-256を持つ。

Solの正式比較は `results/gpt-6.2-sol/evaluation9_offline/540a66ea7547b445724261dd3e07f0cb21f13d99eb538ef5974aa743dd0d4fe7/both_verified/`。各学習窓でLLM 90 run、Frequency 18条件が完了した。

| 評価9 学習窓 | Sol exact-match F1 | Frequency exact-match F1 |
|---|---:|---:|
| 3日 | 0.227195 | 0.103624 |
| 7日 | 0.220719 | 0.098563 |
| 14日 | 0.211211 | 0.098563 |
| 28日 | 0.224182 | 0.102715 |

FrequencyはADLラベルを予測しない。上表は共通のtrain由来goldに対する時間帯・代表状態系列のexact matchで、ADL F1とは別の指標。保存したFrequencyは各条件20候補。既存のLLM単体結果は保持し、360 runすべてで予測SHA-256と採点値の一致を確認した。初回比較の `both/` には診断コードのハッシュが混在したため、正式な参照先は全432行のコードハッシュが一致する `both_verified/` とした。

親リポジトリの対象テスト64件とHestiaテスト157件が通過した。両モデルのStreamlit画面で共用baseline参照を確認した。評価5の7出力と評価9の72出力のSHA-256を再照合し、正式採点receiptの既存入力変更は0件。外部LLM API呼び出しとLLMパターン再生成は0件。準備・採点の再現は[オフライン採点手順](../operations/offline_scoring_guard.md#評価59の非llm-baseline準備)を参照。

## Opus評価5・6・8・10の保存済み成果物の再照合

正式releaseに加え、モデル別の `results/`・`output/`、過去の結果snapshot、ローカルworktreeを検索した。評価5の準備済み7 releaseと評価7の選定条件K=15、h=0の9 releaseには、保存済み応答・時間帯別チェックポイント・統合runがなかった。下表の応答数はLLMの別々の要求セル数。

| 評価・手法 | 正常応答数 | 統合run | 統合JSONのパターン数（run 1–5） | 判定 |
|---|---:|---:|---|---|
| 5 提案（評価8から共用） | 20/20 | 5/5 | 13、15、12、16、17 | 正式採点済み |
| 6 Full 提案 | 0/20 | 0/5 | — | 元応答が見つからず復元不可 |
| 6 Full LLM-only | 20/20 | 5/5 | 33、32、36、39、34 | 既存の元応答・統合runを検証済み。比較は提案手法待ち |
| 6 Strict 提案 | 20/20 | 5/5 | 19、20、29、22、24 | 既存正式結果を採用 |
| 6 Strict LLM-only | 20/20 | 5/5 | 36、36、36、33、28 | 既存正式結果を採用 |
| 8 154日提案 | 20/20 | 5/5 | 13、15、12、16、17 | 三分位と固定帯の既存正式結果を採用 |
| 10 LLM | 20/20 | 5/5 | 6、7、6、6、7 | 既存正式結果を採用 |

評価5は `99f5f04f78ea…` の凍結計画と `0e8f5b3d2e58…` の評価8生成を照合した。凍結ソース全体、依存環境、実行設定は一致。元ログ・センサー写像・選定manifest・状態表・状態系列・4 STNのSHA-256、20要求のハッシュと本文も一致した。差は評価ごとのnamespace、release ID、準備ファイルの保存パスとそれを含む準備記録ハッシュに限られる。20件の元応答を既存処理で正規化・統合し、保存済みチェックポイントと5 runに一致した。新しい統合ファイルの作成は不要だった。

評価5の正式比較は `results/claude-opus-5.5/evaluation5_opus55_v1/99f5f04f78ea9fe35f9e4c329f3177411f6767794ffdde3f382feefcf52d3e78/evaluation5_154days_offline/`。全5 run・共用baseline 7種が完了。提案手法の有用非冗長率は0.810418、断片化率は0（有効1/5 run）、文脈なし無用率は0.155626。統合JSONの73系列は時間帯別に分けると採点対象の出力142件になる。baselineの指標は上記Sol比較と一致。

評価6 Fullは `45fddab39fd2…` の `aruba_14_direct_15_0` にLLM-onlyの元応答20件と統合5 runがある。提案手法として確認したStrictの応答は、正式Fullの14日STNプロンプトと全4帯で本文ハッシュが違い、正規化・統合規則もStrict用である。154日版の評価8もFullの入力期間と異なる。適合する保存済み元応答が別途見つからない場合、必要なのはOpus、14日、K=15、h=0のFull提案手法だけで、run 1–5のMorning・Daytime・Night・Midnight各1件、計20要求。

既存結果の照合記録は `results/offline_scoring_20261201_opus_reconciliation/existing_results_verification.json`。Strictは実観測終端の入出力ハッシュと元応答を再照合し、平均F1は提案0.888696、LLM-only 0.796822。評価8は154日、9カテゴリ、5 runの入力台帳と三分位・固定帯の出力ハッシュを検証した。三分位のend-to-end F1は低0.823704、中0.827778、高0.628157。評価10は同一14日SwitchBot snapshotの学習9日・テスト5日、K=15、h=0と、元応答・統合済み5 run、保存済み集計の分子・分母を検証した。将来再出現率はLLM平均0.185714、Frequency 49/75（0.653333）。いずれも再採点は行っていない。

### Opus評価7の優先条件の生成準備

凍結済みreleaseは `artifacts/evaluation7_opus55/f288f3bae8f6cb00fb4dbca83ababfe4415d0994389bf537c1ceac1b2847b70d/`。学習14日、K=15、h=0、5 run、4時間帯の20セルを560要求の正式計画から選択する。新旧の対象10 releaseを調べ、該当する保存済み応答・チェックポイント・pending・統合runはいずれも0。凍結CLIとStreamlitのオフライン検証では20件未実行、試行0件だった。

評価6 Fullは評価7の同一モデル・同じ条件の契約を提案手法として直接参照する。今回の準備でSol正式選定manifest、4時間帯のSTNプロンプト、Aruba元ログ・状態表・照合系列のハッシュを照合し、Opus Full LLM-onlyの既存5 runも検証した。20件の正常完了後、評価6 Fullは既定の観測終端で採点できる。評価7の全条件を同じreleaseで再開する際は、検証済みの正常完了条件を除いた27条件・540件だけを処理する。今回のAPI送信と採点は0件。証跡は `results/offline_scoring_20261201_opus_reconciliation/evaluation7_opus_priority_preflight.json`、操作は[ダッシュボード手順](../operations/dashboard.md#opusのk15h0を優先生成する)を参照。

## 評価6の観測と正解

| 項目 | 照合結果 |
|---|---|
| Aruba元ログの記録範囲 | 2010-11-04 00:03:50.209589 ～ 2011-06-11 23:58:10.004834 |
| 状態系列が表す日単位の範囲 | 2010-11-04 00:00 ～ 2011-06-12 00:00（終端を含まない） |
| 固定テスト期間（Day 155–220） | 2011-04-07 00:00 ～ 2011-06-12 00:00（終端を含まない） |
| 最終正解ADL終了 | 2011-06-11 23:58:10.004834 |
| 末尾の差 | 109.995166秒。状態系列は翌日0時までsample-and-holdで延長される。この範囲を観測した独立の終了記録は確認できない。 |

[CASAS提供元](https://casas.wsu.edu/datasets/)のArubaは活動注釈付きセンサーイベントログ。活動区間の境界はラベルの範囲を表し、記録内にラベルのない時間があり得る。末尾の無発報が観測中だったか、収録が終了したかは最終レコードから区別できない。保存済みCLIとWebの事前確認では元ログの記録境界を検証し、採点CLIは区間内の正解ラベルとの重なりを確認する。日付境界は維持する。

### CASAS配布版と前処理の末尾の再照合

前段の「元ログ」は、凍結済み14日入力の `input_preparation_14.json` の `source` が指す `new_labeled_data/aruba.txt`。生成後の状態系列や日数切り出し後のファイルではない。[WSU CASASの注釈付き配布版](https://zenodo.org/records/17180309)の `new_labeled_data.zip:aruba.txt` とバイト一致した（SHA-256 `32518ee833381ac9ba56b24695852bf5f547dc3ab08b19e1a480478b8f8903c4`）。[WSU CASASのセンサーCSV配布版](https://zenodo.org/records/15708568)の `data.zip:data/aruba.csv` もローカルの `data/aruba.csv` とバイト一致した（SHA-256 `0c32673673143ccb4cf44f093a1f75d6f17be7e5b0851ec5c042765431e35d6b`）。どちらのArubaメンバーにも2011-06-12 00:00以降の行は0件。注釈付き配布版の6月11日23:58:00以降は1行で、そのT002の温度イベントに `Sleeping end` が付く。

| 実測・変換段階 | 最後の行または状態境界（2011-06-11） | 台帳の終端 |
|---|---|---|
| 配布元の注釈付きTXT／評価入力 | 23:58:10.004834（温度、1,719,558行） | その行でEOF |
| 上記をDay 155–220に絞ったイベント | 同じ23:58:10.004834（515,590行） | 日付切り出しで最後のイベントは変化しない |
| 配布元のセンサーCSV | 23:20:35.722380（1,602,821行） | その行でEOF |
| 正式の二値イベント化・センサー写像 | 23:20:35.722380（全1,602,821行、テスト492,128行） | 温度などはこの段階で除外 |
| 1秒境界への丸め、遅延OFFなし | 23:20:36 | 状態を翌日00:00まで保持する |
| 遅延OFF 5秒後、代表状態への変換前 | 23:20:40（最後のOFFを丸め後4秒延長） | 翌日00:00 |
| 固定K=15、h=0の代表状態への変換後、連続同一状態を統合する前 | 23:20:40に状態1が開始 | 翌日00:00 |
| 連続同一状態を統合した後 | 最終区間は同じ23:20:40に状態1が開始 | 翌日00:00（排他的な区間端） |

現行の二値化、1秒サンプリング、遅延OFF、固定状態表の関数を読み取り専用で通し、統合後の546,911行が凍結済み `state_series.csv` の全区間と一致した。最終ADLの `Sleeping` は配布TXTの6月11日22:10:29.729309のbeginと、23:58:10.004834のendから復元される。注釈者がその時刻にendを置いた理由は配布データでは判明しない。23:58:10.004834は配布TXTの時点で末尾であり、日数切り出し・状態写像・状態統合の産物ではない。最終状態の開始時刻、最終センサー記録、状態系列の排他的終端はそれぞれ異なる量。この照合時点では、テスト終端の0時までの実観測を裏付ける独立の記録がなく、正式採点は保留した。現在は、下記の観測終端方針を採用している。

Fullは現行の正式経路では両手法の全5 runを要求する。run単位は平均と標準偏差、ラベル別・時間帯別は詳細行をpoolして集計する。旧互換経路の手法別欠損除外では異なるrun集合を比較するため、欠損を伴う正式比較の分母は [KI-09](known_issues.md#ki-09) のまま。今回の成立条件である全5 runでは欠損除外による差は生じない。列・指標・欠損処理は維持し、観測終端方針の採用により、全5 runが揃うFullは正式採点とする。

## 評価6の観測終端の採用

設定はDay 155–220、正式採点区間は `[2011-04-07 00:00:00, 2011-06-11 23:58:10.004834)` とする。配布版の最終記録以降には実観測の根拠がなく、凍結状態系列の00:00までの延長は状態保持である。配布版の記録時刻で期間を閉じ、テスト開始の観測、状態系列の範囲、観測内のADL区間を共通に検証する。終端で記録されたADL終了は実効終端として採用し、最後のADL区間の終端直前までの重なりを評価する。終端に時点イベントを追加したり、秒やマイクロ秒を足したりしない。K=15、h=0、学習日数、run集合、指標、集計分母は維持する。

末尾を含む日付境界の結果は `--end-policy calendar-reference` で明示して別に保存する。参考採点のreceiptは `reference` で、正式な `evaluation6_completion.json` は発行しない。

### 正式採点と参考採点の比較

各手法5 runの多ラベル平均F1。差は正式採点から参考採点を引いた値。

| モデル・条件 | 手法 | 正式 | 参考 | 差 |
|---|---|---:|---:|---:|
| Sol Full | 提案 | 0.911170 | 0.911170 | 0 |
| Sol Full | LLM-only | 0.677363 | 0.677363 | 0 |
| Sol Strict | 提案 | 0.527977 | 0.527977 | 0 |
| Sol Strict | LLM-only | 0.614952 | 0.614952 | 0 |
| Opus Strict | 提案 | 0.888696 | 0.888696 | 0 |
| Opus Strict | LLM-only | 0.796822 | 0.796822 | 0 |

109.995166秒の除外で、各runの主要指標とパターン出現数は一致した。採点終了時刻の列を除いたCSV比較では、起床イベント候補が参考115件から正式114件になり、各手法・runの判定不能件数が1件減った。参考側のみで計上された候補は、実効終端に記録された最終Sleeping終了で、`incomplete_sleep_day` により判定不能だった。Fullの提案手法は保存済み使用量CSVの参照名を実際の生成時の名前に合わせ、両手法の使用量を5/5 runで確認した。

再現には[オフライン採点手順](../operations/offline_scoring_guard.md)を用い、新しい出力先を指定して正式は `--end-policy observed`、参考は `--end-policy calendar-reference` を渡す。結果ルート `results/offline_scoring_20261201_eval6_observed/` に差分の `window_sensitivity_by_method.csv` と `window_sensitivity_audit.json` を保存した。Solは `sol/downstream_gpt62_sol_v1/` 内の `evaluation6_full_observed_usage_verified`、`evaluation6_full_calendar-reference_usage_verified`、`evaluation6_strict_observed`、`evaluation6_strict_calendar-reference`、Opusは `opus/evaluation6_opus55_v1/` 内の `evaluation6_strict_observed` と `evaluation6_strict_calendar-reference` が照合対象。

関連テスト35件が通過。Streamlitの実入力を使う画面テストで、採点済み3条件の正式・参考それぞれの終端表示と採点操作の有効状態を確認した。6回の採点receiptで入力変更0件を確認し、各正式完了記録の入力・出力SHA-256も再照合した。外部LLM API呼び出し、パターン再生成、baseline再生成はいずれも0件。

## 評価7・8・9・10の証跡

- 評価7は既存正式結果と再採点を比較。解決先が同じ入力パスを正規化すると、条件集計28行、run集計140行、詳細3,253行が一致した。再採点2回の当該CSVはバイト一致。選定指標は従来の `mean_multilabel_f1`、9カテゴリ・exact・Day 15–154。正式manifestは元のrelease内に保持。
- 評価8は手法×run内で出現回数を順序付けし、同数を安定ID順で割り当てる。三分位の閾値はモデル共通ではない。実際の境界は `evaluation8_by_frequency_band_by_run.csv` の帯別 `min_occurrences/max_occurrences` で確認する。run平均の対象数とP/R/F1、標本標準偏差は `evaluation8_by_frequency_band.csv` に保存。具体例としてrun 1の低・中・高の回数範囲はSolで0–89、90–199、306–3,859、Opusで5–245、306–1,457、1,666–22,023。観測されたmin/maxの間の値にパターンが存在するとは限らない。
- 評価9 Opusの凍結release `540a66ea7547…` は3日89完了・1失敗、7日54完了・4 pending・32未着手、14日・28日は各90未着手。要求単位では1,440件中581成功・1失敗・4 pending・854未着手。frequencyの比較には各`inputs/windows/train_*/runs/<condition>/<seed>/predictions/` に `frequency.json` と `frequency_completion.json` が必要。準備入力と出力のSHA-256を確認するため、72組（144ファイル）の保存済み一式が要る。
- 評価10の観測は2026-08-19～09-02、学習は08-19～08-28、テストは08-28～09-02。各日付範囲は終端を含まない。正本snapshotのevents/manifestのSHA-256が両モデルで一致。run別の分子は `supported_pattern_count`、分母は `pattern_count`。集計値はrunごとの率を等重みで平均する。内訳（分子/分母）はSolが1/4、2/6、1/4、1/5、1/4、Opusが1/6、1/7、0/6、2/6、2/7、frequencyが49/75。 `evaluation10_summary_by_run.csv` と `evaluation10_summary.json` に保存済み。

旧Hestia統合テストは、モックworkerが必須の `prepared.json` を入口へ渡していなかった。fixtureの引数を修正して通過を確認した。現在の正式な保存済み採点は生成workerを通らず、保存済み契約とrun完了記録を直接検証する。

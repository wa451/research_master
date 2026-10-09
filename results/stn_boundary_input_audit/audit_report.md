# STN境界修正前後のLLM入力監査

## 結論と証拠の範囲

日・時間帯境界の問題は現在の共通visualizerに存在する。保存STNと監査用境界修正STNを比較した。ただし対象の生成runに対応する実request bytes / request hash / 完全な成功時promptは保存されていない。**全LLM入力判定は INDETERMINATE**。保存STNの一致と歴史的requestの完全一致を区別する。修正後入力に対応したと既存パターンを確定する根拠は得られなかった。

対象STN比較 816 行、LLM入力 2872 行。意味的な保存JSON差 808 行。評価間で同じ入力を共有する場合も評価別の行を残す。STN JSONのキー順だけを正規化し、nodes / edges配列順は維持した。成功応答checkpointの `state_transition_*.json` はLLM出力であり、入力STNとして扱わない。

監査元commit `134c793`。歴史的commitは未確定であり、Hestiaのprepared記録にはファイルSHA-256を保存している。現在のコードを当時のコードと無条件に同一視しない。全比較の原ファイル、状態表、条件、run、時間帯、コード版、再構築方法、SHA-256はCSV / manifest / detailsに保存した。歴史的request hashがない欄は空欄であり、推定値で埋めていない。`reconstructed_before_*` は再構築候補、`corrected_*` は監査用候補のハッシュである。

## A. 原因と処理追跡

1. CASASテキストの二値イベントだけをセンサー写像でCSVへ変換する (`scripts/run_build_network_from_labeled_casas.py:103`)。個別センサー表現は既存の `configs/aruba_sensor_map_individual.json` に固定した。
2. `StateTransitionVisualizer.create_state_vectors` (`src/behavior_pattern_mining/visualization/state_transition_visualizer.py:320`) が初日00:00から指定日数の1秒格子を作る。Sample-and-Holdはイベント時刻以上の最初のサンプルへ反映し、同一センサー同一秒では最後の更新を採用する。イベント前は0、列順はセンサー順を維持する。
3. `data/state_vectors.py` のtrailing rolling maxで遅延OFFを適用する。監査は既存ADLモジュールの変化点による等価計算を利用し、dense格子とのfixture一致もテストした。Hestiaの同時刻ON/OFFは現行visualizerのpandas timestamp quicksort順まで再現し、元CSVの行順へ変更しない。最初のstable-sort候補は保存Aを再現しなかったため確定比較に使用せず、この違いを解消してから再監査した。K/h、平滑化、特徴定義は変更しない。
4. 生ベクトルの連続圧縮後、現行コードは変化点頻度の上位Kを代表とする。今回は再選択せず保存状態表を固定し、完全一致、最近傍Hamming、表の順での同距離tie-break、その他への写像を維持する。
5. `_filter_by_time_mode:428` は圧縮済み変化点の時刻だけを時間帯で抽出し、境界で継続中の状態を挿入しない。`compute_transition_matrix_by_modes:626` は全日の抽出点を結合したまま再圧縮して隣接pairを数える。`network/transitions.py:35` のprobabilityは各sourceの出辺回数で正規化する。日・時間帯の連続性チェックはない。
6. 同ファイルの `compute_state_durations:65` は抽出後timestamp差を滞在時間とし、最後だけ1秒とする。除外時間帯・翌日までの時間を同じ時間帯のdwellに含める。分母も変化点がある日だけになるため、無変化日の継続状態を表せない。
7. `_build_transition_export_payload:753` は状態表順のnodesと遷移辞書の初出順のedgesを3桁丸めで出力する。edge occurrence count / 日付 / time_bandはJSON本体に保存しない。時間帯はファイル名とpromptに載る。edge countは再構築Aが保存Aと完全/意味的に一致したときだけ比較し、元JSONの保存値とは区別する。
8. `llm/pattern_extractor.py:179` はSTNテキストをJSONコードブロックとしてtemplateへ埋め込み、時間帯の名称と範囲を入れる。代表状態のactive sensors、ADL定義、出力schemaはprompt/JSON内にある。Fullの別状態表は送られない。Strictは共通prompt内に状態表・時間帯・representation説明・STNを埋め込む。
9. `llm/client.py:651,765` の現行Converseは1件のuser message、system messageなし、modelId、maxTokens。Sol/Fableではtemperatureを省略する。schemaはprompt本文で指定され、別top-level schemaはない。監査用request候補はこのapplication kwargsだけであり、SDKの実HTTP bytesではない。

単に圧縮source timestampが前日というだけで人工的edgeとは数えない。修正後の正当な区間内遷移が同じ発生時刻に存在するかを照合する。境界で同一状態が継続する場合はcarry-inとして扱い、self edgeは作らない。観測がないgapを連結しない。境界ちょうどで異なる状態へ変わる場合は物理的な変化として区間には残すが、異なる日・時間帯に属するSTN edgeを新造しない。日・時間帯内の正当な変化は保持する。

Evaluation 10は別実装 (`evaluation/evaluation10_switchbot.py:344,365,376`)。1秒格子を日・時間帯ごとに分け、segment内だけでedgeを数え、dwellはsample countから計算する。今回の共通visualizer問題をそのまま適用しない。保存train segmentsでedge countsを確認し、元の二値イベントから固定代表表へ写像した監査区間でdwellも独立に確認した。

## B. 保存STNと境界修正STN

| Evaluation | Model | STN比較（時間帯入力数） | 差分 |
| --- | --- | --- | --- |
| 10 | claude-fable-5 | Byte-for-byte identical: 4 | 下記参照 |
| 10 | gpt-5.6-sol | Byte-for-byte identical: 4 | 下記参照 |
| 5 | claude-fable-5 | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 5 | gpt-5.6-sol | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 6 Full | claude-fable-5 | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 6 Full | gpt-5.6-sol | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 6 Strict | claude-fable-5 | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 6 Strict | gpt-5.6-sol | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 7 | gpt-5.6-sol | Different values: 112 | dwell / probability / edge / carry-in / ordering |
| 8 | claude-fable-5 | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 8 | gpt-5.6-sol | Different values: 4 | dwell / probability / edge / carry-in / ordering |
| 9 | claude-fable-5 | Different values: 360 | dwell / probability / edge / carry-in / ordering |
| 9 | gpt-5.6-sol | Different values: 304 | dwell / probability / edge / carry-in / ordering |

`Comparison impossible` は現在の再構築legacy Aが保存Aを再現できない場合であり、B候補を境界だけの確定差分と主張しない。修正後STNは `corrected_stn/` に隔離した。代表状態定義の差、追加/削除edge、個別probability、dwell、回数差を `stn_diff_details.json` に保存した。配列順と集合の一致は `serialization_order_diff_summary.csv` で別々に記録し、edge順のSHA-256も保存した。node順変化 29 行、edge順変化 605 行（集合の増減による変化を含む）。配列順だけを並べ替えて差を消していない。

Morning / Sol / K10 h2 14日 の具体例:

```json
{
  "artificial_edge_examples": [
    {
      "from_state": "状態4",
      "to_state": "状態8",
      "left_time": "2010-11-04T09:59:59",
      "right_time": "2010-11-05T06:29:26",
      "cause": "day_boundary_and_excluded_time_bands"
    },
    {
      "from_state": "状態2",
      "to_state": "状態8",
      "left_time": "2010-11-05T09:59:43",
      "right_time": "2010-11-06T07:00:48",
      "cause": "day_boundary_and_excluded_time_bands"
    },
    {
      "from_state": "状態2",
      "to_state": "状態8",
      "left_time": "2010-11-08T09:59:56",
      "right_time": "2010-11-09T06:29:59",
      "cause": "day_boundary_and_excluded_time_bands"
    },
    {
      "from_state": "状態3",
      "to_state": "状態8",
      "left_time": "2010-11-11T09:59:45",
      "right_time": "2010-11-12T06:06:54",
      "cause": "day_boundary_and_excluded_time_bands"
    },
    {
      "from_state": "状態1",
      "to_state": "状態6",
      "left_time": "2010-11-13T09:55:08",
      "right_time": "2010-11-14T06:00:05",
      "cause": "day_boundary_and_excluded_time_bands"
    }
  ],
  "dwell_changes": [
    {
      "state": "状態1",
      "before": 867.239,
      "after": 194.66
    },
    {
      "state": "状態2",
      "before": 183.863,
      "after": 5.95
    },
    {
      "state": "状態3",
      "before": 92.032,
      "after": 5.825
    },
    {
      "state": "状態4",
      "before": 90.685,
      "after": 2.868
    },
    {
      "state": "状態6",
      "before": 7.308,
      "after": 7.314
    },
    {
      "state": "状態8",
      "before": 88.949,
      "after": 2.096
    }
  ],
  "probability_changes": [
    {
      "source": "状態1",
      "target": "状態3",
      "before": 0.036,
      "after": 0.035
    },
    {
      "source": "状態1",
      "target": "状態5",
      "before": 0.118,
      "after": 0.117
    },
    {
      "source": "状態1",
      "target": "状態6",
      "before": 0.115,
      "after": 0.114
    },
    {
      "source": "状態1",
      "target": "状態8",
      "before": 0.065,
      "after": 0.068
    },
    {
      "source": "状態2",
      "target": "状態1",
      "before": 0.826,
      "after": 0.829
    },
    {
      "source": "状態3",
      "target": "状態7",
      "before": 0.52,
      "after": 0.521
    },
    {
      "source": "状態4",
      "target": "状態1",
      "before": 0.567,
      "after": 0.569
    },
    {
      "source": "状態4",
      "target": "状態5",
      "before": 0.127,
      "after": 0.128
    },
    {
      "source": "状態4",
      "target": "状態7",
      "before": 0.065,
      "after": 0.066
    }
  ]
}
```

人工的edgeの回数が減っても、同じsource/targetに正当なedgeが残る場合はedge数が減らない。逆にcarry-inの正当なedgeが増える場合がある。edge数だけで一致や影響なしを判定しない。

## C. LLM入力とrequest保存状況

| Evaluation | Model | Method | Prompt（当時） | Request（当時） | 判定 / 入力数 |
| --- | --- | --- | --- | --- | --- |
| 10 | claude-fable-5 | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 10 | gpt-5.6-sol | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 5 | claude-fable-5 | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 5 | gpt-5.6-sol | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Full | claude-fable-5 | llm_only | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Full | claude-fable-5 | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Full | gpt-5.6-sol | llm_only | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Full | gpt-5.6-sol | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Strict | claude-fable-5 | llm_only | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Strict | claude-fable-5 | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Strict | gpt-5.6-sol | llm_only | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 6 Strict | gpt-5.6-sol | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 7 | gpt-5.6-sol | proposed | 復元不能 | 復元不能 | INDETERMINATE: 560 |
| 8 | claude-fable-5 | llm_only | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 8 | claude-fable-5 | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 8 | gpt-5.6-sol | llm_only | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 8 | gpt-5.6-sol | proposed | 復元不能 | 復元不能 | INDETERMINATE: 20 |
| 9 | claude-fable-5 | proposed | 復元不能 | 復元不能 | INDETERMINATE: 1080 |
| 9 | gpt-5.6-sol | proposed | 復元不能 | 復元不能 | INDETERMINATE: 912 |

研究対象の実request payloadは発見できなかった。request.jsonの分類とSHA-256は `request_evidence_inventory.json`。API smoke testのprompt hashは別の呼出しであり、正式runへ流用しない。Hestiaのrequest.jsonは `prepared_sha256` とmodelIdだけのfingerprintである。preparedからSTN・prompt・コードへ至るhash chainの照合結果と現行コードとの差をdetailsに保存した。prepared配下の全保存成果物も `prepared_artifact_verification.json` で照合し、一致 166 / 166 条件。これにより保存STNへの由来が強くなるが、完全request bytesは復元できない。

Full/Eval7/Eval5はcheckpoint metadataにmodel、温度、maxTokens、成功attempt等があるが、prompt/STNの送信時hashがない。Strict manifestはsource / state table / promptをhashで記録するがSTN/完成prompt/request hashはない。StrictとEval10のmanifest hashを現ファイルと照合した結果は `other_manifest_hash_verification.json`。成功済みcheckpoint再利用時にmetadataが再出力され得るため、manifest日時だけを生成時点の証明にしない。Evaluation 10のpreparation fingerprint、source/state/prompt hashも実request保存とは異なる。Evaluation5のpattern入力とEvaluation8の継承元details/occurrencesは `evaluation_pattern_provenance.json` に保存した。

first-attempt候補promptの一致/差はCSVの `candidate_prompt_equal`、候補payloadの一致は `candidate_payload_comparison` で分離した。parse retryでは前回parse error文を追加するが、そのエラーと全attempt promptは保存されない (`pattern_extractor.py:389`)。成功attemptが2以上なら現行templateとSTNが分かっても成功promptの完全復元はできない。generation paramsがmetadataに不足する場合の候補maxTokensは現行8192であり、歴史的値の確定ではない。system messageも現行コード上の記述である。

差があることからLLM出力が必ず変わるとは結論しない。小さい差や正規化後一致から同じLLM出力を保証することもない。EXACT_MATCH / SEMANTIC_MATCH_ONLYの歴史的request判定は今回は0件。

## D–F. 再利用、再生成を回避できる範囲、次の作業

詳細は `affected_evaluations.md`。共通visualizer由来で保存STNが変わった条件では、既存LLMパターンを「境界修正後入力から得た結果」として利用する根拠がない。修正後STN対応を主張するなら原則として該当時間帯/runの新入力で再生成し、集約・評価を更新する。歴史的request証跡を発見できた場合は先に再判定する。今回再生成や正式再採点は行っていない。

LLM-onlyはSTNを入力しないため、今回の境界修正による入力変更の対象外。固定状態表・代表系列・direct promptを変えない範囲では既存パターンを維持できる。ただし歴史的完全request一致判定はINDETERMINATEのまま。共通STN修正がdirect系列作成や別の境界規則まで変更する場合は別監査が必要。

Evaluation 10で保存STN内容が一致した条件は境界修正だけを理由にLLM再生成する根拠がなく、既存patterns/resultsを維持できる可能性が高い。これはhistorical request EXACT_MATCHの証明ではない。共通visualizerの修正をEval10へ統合する場合にはこの一致を再確認する。

本番修正候補はtime-band抽出前の区間化とcarry-in、日・帯ごとの遷移、dwell clipping/分母、区間終端の保持である。純粋なtransition関数単体だけの修正では、失われた境界状態や観測終端を復元できない。全期間STNも別途同じ境界仕様を確認する。今回all.jsonはLLMへ送る4帯入力ではないため比較対象外とし、本番修正していない。

## G. 安全性・再現・限界

- API calls = 0。ネットワーク試行 0、子プロセス試行 0。runtime audit hookで通信・外部process・指定audit root外のファイルwriteを拒否した。SDK/API clientはimportしない。
- 既存artifact 33874 件のSHA-256を監査前後で比較し一致。全results/output/picture/stateを保護し、追加のaudit rootだけを除外した。既存pattern、STN、状態表、評価5–10結果は変更なし。
- データは読取のみ。K/h、代表選択、平滑化、特徴、評価指標、seed、split変更なし。
- 再現: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/audit_stn_boundary_inputs.py --source-commit 134c793`。既存audit directoryへの上書きを拒否するため、再実行時は今回audit一式を保存・退避してから実施する。report生成は `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m scripts.audit_support.report_stn_boundary`。
- テスト: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -p test_stn_boundary_input_audit.py -v`。区間内遷移、日/gap/band境界、clip、carry-in、JSON配列順、prompt差、元入力不足、dense等価前処理、保存結果不変性を検証する。
- 未確認/不足のcheckpoint等はmanifest unavailableに 14 件。Claudeの正式Evaluation7全条件は存在せず、実施済み扱いにしていない。HestiaのLLM未生成prepared runも利用可能パターンとは扱わない。
- 今回の監査は入力の差と証跡の調査であり、性能変化を測る実験ではない。現稿のSTN検証待ち事項を解決済みにしていない。論文/既存評価の差替えは別タスクで行う。
